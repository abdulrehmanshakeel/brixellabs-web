"""
Outreach Inbox API Views (server-side RBAC enforced via HasOutreachSectionAccess).
- NO live email provider is integrated or polled here yet (deferred by user request).
- When no inbound mailbox provider is connected, returns an honest setup state with
  zero fake inbox records.
- Safe idempotent ingestion endpoint supports provider IDs and webhook event IDs.
- Safe resolution for ambiguous/unmatched sender records (never auto-merges).
- Reviewable reply classification (Interested, Not Interested, Question, Out of Office,
  Unsubscribe, Bounce/Delivery Notice, Other).
- Reply & Forward honestly record `not_configured` when live sending is paused/unconfigured
  (or `suppressed` when recipient is on global DNC list) — never fakes delivery.
"""

import os
import uuid
from collections import defaultdict

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, get_user_crm_profile
from .models import (
    CRMClient,
    CRMLead,
    OutreachAuditEvent,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequenceEnrollment,
    OutreachSuppression,
)
from .outreach_inbox_utils import (
    VALID_CLASSIFICATIONS,
    build_snippet,
    get_inbound_provider_status,
    ingest_inbound_message,
    pause_matching_sequences,
    sanitize_attachment_metadata,
    sanitize_email_text,
)
from .outreach_utils import is_email_suppressed, normalize_email, record_outreach_audit


def _serialize_thread_summary(t):
    return {
        'id': t.id,
        'provider': t.provider,
        'provider_thread_id': t.provider_thread_id,
        'subject': t.subject,
        'snippet': t.snippet,
        'sender_email': t.primary_sender_email,
        'sender_name': t.primary_sender_name,
        'received_time': (t.last_message_at or t.created_at).isoformat(),
        'is_unread': t.is_unread,
        'is_archived': t.is_archived,
        'resolution_status': t.resolution_status,
        'suggested_matches': t.suggested_matches or [],
        'linked_prospect': {
            'id': t.prospect.id,
            'full_name': t.prospect.full_name,
            'email': t.prospect.email,
            'company_name': t.prospect.company_name,
            'stage': t.prospect.stage,
        } if t.prospect_id and t.prospect else None,
        'linked_lead': {
            'id': t.lead.id,
            'name': t.lead.name,
            'email': t.lead.email,
            'stage': t.lead.stage,
        } if t.lead_id and t.lead else None,
        'linked_client': {
            'id': t.client.id,
            'contact_name': t.client.contact_name,
            'company_name': t.client.company_name,
            'email': t.client.email,
        } if t.client_id and t.client else None,
        'assigned_to': {
            'id': t.assigned_to.id,
            'username': t.assigned_to.username,
            'email': t.assigned_to.email,
        } if t.assigned_to_id and t.assigned_to else None,
        'classification': t.classification,
        'classification_source': t.classification_source,
        'classification_confidence': t.classification_confidence,
        'classification_needs_review': t.classification_needs_review,
        'classification_reviewed_by': t.classification_reviewed_by,
        'classification_reviewed_at': t.classification_reviewed_at.isoformat() if t.classification_reviewed_at else None,
        'message_count': t.message_count,
        'has_reply': t.has_reply,
        'has_attachments': t.has_attachments,
        'created_at': t.created_at.isoformat(),
        'updated_at': t.updated_at.isoformat(),
    }


def _serialize_message(m):
    return {
        'id': m.id,
        'direction': m.direction,
        'message_kind': m.message_kind,
        'sender_email': m.sender_email,
        'sender_name': m.sender_name,
        'recipient_email': m.recipient_email,
        'subject': m.subject,
        'body_text': m.body_text,
        'attachments_metadata': m.attachments_metadata or [],
        'classification': m.classification,
        'classification_source': m.classification_source,
        'is_read': m.is_read,
        'provider': m.provider,
        'provider_message_id': m.provider_message_id,
        'in_reply_to_message_id': m.in_reply_to_message_id,
        'delivery_status': m.delivery_status,
        'status_evidence': m.status_evidence,
        'error_message': m.error_message,
        'sync_error': m.sync_error,
        'timestamp': (m.received_at or m.sent_at or m.created_at).isoformat(),
        'created_by': m.created_by,
    }


def _outbound_sending_allowed():
    return os.environ.get('OUTREACH_SENDING_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')


def _safe_int(raw, default, minimum, maximum):
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(val, maximum))


class OutreachInboxListView(APIView):
    """
    Paginated, searchable, filterable Inbox thread list.
    Returns truthful `provider_status` with zero fake records when disconnected.
    """

    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        params = request.query_params
        qs = OutreachEmailThread.objects.select_related(
            'prospect', 'lead', 'client', 'assigned_to',
        )

        # Archive filter (default: active inbox only unless archived=true or all)
        archived_param = (params.get('archived') or 'false').strip().lower()
        if archived_param == 'true':
            qs = qs.filter(is_archived=True)
        elif archived_param == 'all':
            pass
        else:
            qs = qs.filter(is_archived=False)

        # Search
        q = (params.get('q') or '').strip()
        if q:
            qs = qs.filter(
                Q(subject__icontains=q)
                | Q(snippet__icontains=q)
                | Q(primary_sender_email__icontains=q)
                | Q(primary_sender_name__icontains=q)
                | Q(prospect__full_name__icontains=q)
                | Q(prospect__email__icontains=q)
                | Q(prospect__company_name__icontains=q)
                | Q(lead__name__icontains=q)
                | Q(client__company_name__icontains=q)
            )

        # Quick tab / structured filters
        unread_param = (params.get('unread') or '').strip().lower()
        if unread_param == 'true':
            qs = qs.filter(is_unread=True)
        elif unread_param == 'false':
            qs = qs.filter(is_unread=False)

        clf = (params.get('classification') or '').strip()
        if clf and clf.lower() != 'all':
            qs = qs.filter(classification=clf)

        needs_review = (params.get('needs_review') or '').strip().lower()
        if needs_review == 'true':
            qs = qs.filter(classification_needs_review=True)

        resolution = (params.get('resolution') or '').strip().lower()
        if resolution and resolution != 'all':
            if resolution == 'unresolved':
                qs = qs.filter(resolution_status__in=('ambiguous', 'unmatched', 'suggested'))
            else:
                qs = qs.filter(resolution_status=resolution)

        assigned = (params.get('assigned') or '').strip()
        if assigned and assigned.lower() != 'all':
            if assigned.lower() == 'unassigned':
                qs = qs.filter(assigned_to__isnull=True)
            elif assigned.lower() == 'me':
                qs = qs.filter(assigned_to=request.user)
            elif assigned.isdigit():
                qs = qs.filter(assigned_to_id=int(assigned))

        has_att = (params.get('has_attachments') or '').strip().lower()
        if has_att == 'true':
            qs = qs.filter(has_attachments=True)

        linked = (params.get('linked') or '').strip().lower()
        if linked == 'true':
            qs = qs.filter(prospect__isnull=False)
        elif linked == 'false':
            qs = qs.filter(prospect__isnull=True)

        # Sorting
        sort_key = (params.get('sort') or 'recent').strip().lower()
        if sort_key == 'oldest':
            qs = qs.order_by('last_message_at', 'created_at')
        elif sort_key == 'unread_first':
            qs = qs.order_by('-is_unread', '-last_message_at', '-created_at')
        else:
            qs = qs.order_by('-last_message_at', '-created_at')

        page = _safe_int(params.get('page'), 1, 1, 10000)
        page_size = _safe_int(params.get('page_size'), 20, 1, 100)
        total = qs.count()
        offset = (page - 1) * page_size
        threads = list(qs[offset:offset + page_size])

        # Aggregate live sidebar/header counts cleanly in one query
        active_qs = OutreachEmailThread.objects.filter(is_archived=False)
        agg = active_qs.aggregate(
            total_active=Count('id'),
            unread=Count('id', filter=Q(is_unread=True)),
            needs_review=Count('id', filter=Q(classification_needs_review=True)),
            ambiguous=Count('id', filter=Q(resolution_status__in=('ambiguous', 'suggested', 'unmatched'))),
            interested=Count('id', filter=Q(classification='Interested')),
        )
        archived_count = OutreachEmailThread.objects.filter(is_archived=True).count()

        return Response({
            'results': [_serialize_thread_summary(t) for t in threads],
            'pagination': {
                'page': page,
                'page_size': page_size,
                'total': total,
                'total_pages': max(1, (total + page_size - 1) // page_size),
            },
            'counts': {
                'active': agg['total_active'] or 0,
                'unread': agg['unread'] or 0,
                'needs_review': agg['needs_review'] or 0,
                'unresolved': agg['ambiguous'] or 0,
                'interested': agg['interested'] or 0,
                'archived': archived_count,
            },
            'provider_status': get_inbound_provider_status(),
            'classifications': list(VALID_CLASSIFICATIONS),
            'can_write': bool(get_user_crm_profile(request.user)['outreach_can_write']),
        })


class OutreachInboxAssigneesView(APIView):
    """Returns active staff users eligible to be assigned a thread for review."""

    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        users = User.objects.filter(is_active=True, is_staff=True).order_by('username')
        return Response({
            'results': [
                {'id': u.id, 'username': u.username, 'email': u.email}
                for u in users
            ]
        })


class OutreachInboxSyncView(APIView):
    """
    Provider sync adapter endpoint.
    Because live email provider integration is deferred by user request, this NEVER
    fakes mailbox sync when no inbound provider is connected — it returns an honest
    setup state (`provider_connected: false`).
    When authorized payload batches are explicitly supplied in sandbox/tests, it
    ingests them idempotently by (provider, provider_message_id).
    """

    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]
    throttle_scope = 'outreach_inbox_sync'

    def post(self, request):
        provider_status = get_inbound_provider_status()
        payload = request.data if isinstance(request.data, dict) else {}
        messages = payload.get('messages')

        # No explicit batch -> truthful live sync status check
        if messages is None:
            return Response(
                {
                    'synced': False,
                    'provider_connected': provider_status['configured'],
                    'provider_status': provider_status,
                    'detail': provider_status['reason'],
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE if not provider_status['configured'] else status.HTTP_200_OK,
            )

        if not isinstance(messages, list):
            return Response({'detail': 'messages must be a list of inbound message objects.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(messages) > 50:
            return Response({'detail': 'Sync batch limit is 50 messages per request.'}, status=status.HTTP_400_BAD_REQUEST)

        provider = str(payload.get('provider') or 'sandbox_sync').strip().lower()[:32]
        ingested = 0
        duplicates = 0
        errors = []
        paused_total = 0

        for idx, item in enumerate(messages):
            try:
                res = ingest_inbound_message(
                    item,
                    provider=provider,
                    actor=request.user.username,
                    event_id=str(item.get('event_id') or '') if isinstance(item, dict) else '',
                    pause_sequences=True,
                )
                if res['duplicate']:
                    duplicates += 1
                else:
                    ingested += 1
                    paused_total += res['paused_enrollments']
            except (DjangoValidationError, ValueError) as exc:
                errors.append({'index': idx, 'error': str(exc)})

        return Response({
            'synced': True,
            'provider_connected': provider_status['configured'],
            'provider': provider,
            'ingested': ingested,
            'duplicates': duplicates,
            'paused_enrollments': paused_total,
            'errors': errors,
        })


class OutreachInboxManualLogView(APIView):
    """
    Safely log an external inbound reply into Inbox (e.g., before provider sync is approved).
    Uses idempotent ingestion and pauses matching sequences by default.
    """

    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]
    throttle_scope = 'outreach_inbox_sync'

    def post(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        try:
            res = ingest_inbound_message(
                payload,
                provider='manual',
                actor=request.user.username,
                pause_sequences=bool(payload.get('pause_sequences', True)),
            )
        except (DjangoValidationError, ValueError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                'duplicate': res['duplicate'],
                'thread': _serialize_thread_summary(res['thread']),
                'message': _serialize_message(res['message']),
                'paused_enrollments': res['paused_enrollments'],
            },
            status=status.HTTP_200_OK if res['duplicate'] else status.HTTP_201_CREATED,
        )


class OutreachInboxThreadDetailView(APIView):
    """Full thread view with chronological messages, safe attachments, candidates, and audit."""

    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, thread_id):
        thread = OutreachEmailThread.objects.select_related(
            'prospect', 'lead', 'client', 'assigned_to',
        ).filter(pk=thread_id).first()
        if not thread:
            return Response({'detail': 'Thread not found.'}, status=status.HTTP_404_NOT_FOUND)

        messages = list(thread.messages.order_by('created_at', 'id'))
        enrollments = []
        if thread.prospect_id:
            enrollments = [
                {
                    'id': e.id,
                    'sequence_name': e.sequence.name if e.sequence_id else '',
                    'status': e.status,
                    'stopped_reason': e.stopped_reason,
                    'updated_at': e.updated_at.isoformat(),
                }
                for e in OutreachSequenceEnrollment.objects.select_related('sequence')
                .filter(prospect_id=thread.prospect_id)
                .order_by('-updated_at')[:10]
            ]

        audits = [
            {
                'id': a.id,
                'action': a.action,
                'summary': a.summary,
                'actor': a.actor,
                'created_at': a.created_at.isoformat(),
            }
            for a in OutreachAuditEvent.objects.filter(metadata__thread_id=thread.id).order_by('-created_at')[:20]
        ]

        return Response({
            'thread': _serialize_thread_summary(thread),
            'messages': [_serialize_message(m) for m in messages],
            'enrollments': enrollments,
            'audit_events': audits,
            'provider_status': get_inbound_provider_status(),
            'outbound_sending_allowed': _outbound_sending_allowed(),
        })


class OutreachInboxThreadReadView(APIView):
    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, thread_id):
        thread = OutreachEmailThread.objects.filter(pk=thread_id).first()
        if not thread:
            return Response({'detail': 'Thread not found.'}, status=status.HTTP_404_NOT_FOUND)
        is_read = bool((request.data or {}).get('is_read', True))
        thread.is_unread = not is_read
        thread.save(update_fields=['is_unread', 'updated_at'])
        thread.messages.update(is_read=is_read)
        return Response({'id': thread.id, 'is_unread': thread.is_unread})


class OutreachInboxThreadArchiveView(APIView):
    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, thread_id):
        thread = OutreachEmailThread.objects.filter(pk=thread_id).first()
        if not thread:
            return Response({'detail': 'Thread not found.'}, status=status.HTTP_404_NOT_FOUND)
        is_archived = bool((request.data or {}).get('is_archived', True))
        thread.is_archived = is_archived
        thread.save(update_fields=['is_archived', 'updated_at'])
        record_outreach_audit(
            action='inbox_thread_archived' if is_archived else 'inbox_thread_restored',
            summary=f"Thread '{thread.subject[:60]}' {'archived' if is_archived else 'restored'} by {request.user.username}.",
            actor=request.user.username,
            prospect=thread.prospect,
            lead=thread.lead,
            client=thread.client,
            metadata={'thread_id': thread.id},
        )
        return Response({'id': thread.id, 'is_archived': thread.is_archived})


class OutreachInboxThreadAssignView(APIView):
    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, thread_id):
        thread = OutreachEmailThread.objects.filter(pk=thread_id).first()
        if not thread:
            return Response({'detail': 'Thread not found.'}, status=status.HTTP_404_NOT_FOUND)
        raw_user_id = (request.data or {}).get('assigned_to_id')
        if raw_user_id in (None, '', 'unassigned'):
            thread.assigned_to = None
            assigned_label = 'Unassigned'
        else:
            user = User.objects.filter(pk=raw_user_id, is_active=True, is_staff=True).first()
            if not user:
                return Response({'detail': 'Valid active staff user not found.'}, status=status.HTTP_400_BAD_REQUEST)
            thread.assigned_to = user
            assigned_label = user.username
        thread.save(update_fields=['assigned_to', 'updated_at'])
        record_outreach_audit(
            action='inbox_thread_assigned',
            summary=f"Thread '{thread.subject[:60]}' assigned to {assigned_label} by {request.user.username}.",
            actor=request.user.username,
            prospect=thread.prospect,
            metadata={'thread_id': thread.id, 'assigned_to': assigned_label},
        )
        return Response({
            'id': thread.id,
            'assigned_to': {
                'id': thread.assigned_to.id,
                'username': thread.assigned_to.username,
                'email': thread.assigned_to.email,
            } if thread.assigned_to else None,
        })


class OutreachInboxThreadClassifyView(APIView):
    """Human review/override of rule or AI reply classification."""

    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, thread_id):
        thread = OutreachEmailThread.objects.select_related('prospect').filter(pk=thread_id).first()
        if not thread:
            return Response({'detail': 'Thread not found.'}, status=status.HTTP_404_NOT_FOUND)
        new_clf = str((request.data or {}).get('classification') or '').strip()
        if new_clf not in VALID_CLASSIFICATIONS:
            return Response(
                {'detail': f"Invalid classification. Choose one of: {', '.join(VALID_CLASSIFICATIONS)}."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        prev_clf = thread.classification
        thread.classification = new_clf
        thread.classification_source = 'human'
        thread.classification_confidence = 1.0
        thread.classification_needs_review = False
        thread.classification_reviewed_by = request.user.username
        thread.classification_reviewed_at = timezone.now()
        thread.save(update_fields=[
            'classification', 'classification_source', 'classification_confidence',
            'classification_needs_review', 'classification_reviewed_by', 'classification_reviewed_at',
            'updated_at',
        ])

        paused_count = 0
        if new_clf in ('Unsubscribe', 'Bounce/Delivery Notice') and thread.prospect:
            from .outreach_stages import transition_prospect_stage
            st_res = transition_prospect_stage(
                prospect_id=thread.prospect.id,
                to_stage='Unsubscribed' if new_clf == 'Unsubscribe' else 'Bounced',
                actor=request.user.username,
                reason=f'Human classification review set {new_clf} on thread {thread.id}.',
                source='inbox:human_review',
                metadata={'thread_id': thread.id},
                allow_same_stage=True,
            )
            paused_count = st_res['paused_enrollments']
            thread.prospect.refresh_from_db()
        elif new_clf == 'Unsubscribe' and thread.primary_sender_email:
            OutreachSuppression.objects.update_or_create(
                email_normalized=thread.primary_sender_email.strip().lower(),
                defaults={
                    'reason': 'unsubscribed',
                    'source': 'inbox:human_review',
                    'is_active': True,
                    'notes': f'Suppressed via human classification review on thread {thread.id}.',
                    'created_by': request.user.username,
                },
            )
            paused_count = pause_matching_sequences(thread.prospect, 'Bounce/Delivery Notice', actor=request.user.username)

        record_outreach_audit(
            action='inbox_classification_reviewed',
            summary=f"Classification reviewed: {prev_clf} -> {new_clf} by {request.user.username}.",
            actor=request.user.username,
            prospect=thread.prospect,
            lead=thread.lead,
            client=thread.client,
            metadata={'thread_id': thread.id, 'from': prev_clf, 'to': new_clf, 'paused_enrollments': paused_count},
        )
        return Response({
            'thread': _serialize_thread_summary(thread),
            'paused_enrollments': paused_count,
        })


class OutreachInboxThreadResolveView(APIView):
    """Safely resolve an ambiguous/unmatched thread to an explicit Prospect, Lead, or Client."""

    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, thread_id):
        thread = OutreachEmailThread.objects.filter(pk=thread_id).first()
        if not thread:
            return Response({'detail': 'Thread not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        prospect_id = str(data.get('prospect_id') or '').strip()
        lead_id = str(data.get('lead_id') or '').strip()
        client_id = str(data.get('client_id') or '').strip()

        if not (prospect_id or lead_id or client_id):
            return Response(
                {'detail': 'Select a prospect_id, lead_id, or client_id to resolve this thread.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            if prospect_id:
                prospect = OutreachProspect.objects.filter(pk=prospect_id).first()
                if not prospect:
                    return Response({'detail': 'Prospect not found.'}, status=status.HTTP_404_NOT_FOUND)
                thread.prospect = prospect
                if prospect.linked_lead_id and not lead_id:
                    thread.lead_id = prospect.linked_lead_id
                if prospect.linked_client_id and not client_id:
                    thread.client_id = prospect.linked_client_id
            if lead_id:
                lead = CRMLead.objects.filter(pk=lead_id).first()
                if not lead:
                    return Response({'detail': 'CRM Lead not found.'}, status=status.HTTP_404_NOT_FOUND)
                thread.lead = lead
            if client_id:
                client = CRMClient.objects.filter(pk=client_id).first()
                if not client:
                    return Response({'detail': 'CRM Client not found.'}, status=status.HTTP_404_NOT_FOUND)
                thread.client = client

            thread.resolution_status = 'linked'
            thread.suggested_matches = []
            thread.save(update_fields=['prospect', 'lead', 'client', 'resolution_status', 'suggested_matches', 'updated_at'])

            paused_count = 0
            if thread.prospect:
                thread.messages.filter(prospect__isnull=True).update(prospect=thread.prospect)
                if thread.has_reply:
                    paused_count = pause_matching_sequences(thread.prospect, thread.classification, actor=request.user.username)

        record_outreach_audit(
            action='inbox_thread_resolved',
            summary=f"Thread '{thread.subject[:60]}' manually resolved by {request.user.username}.",
            actor=request.user.username,
            prospect=thread.prospect,
            lead=thread.lead,
            client=thread.client,
            metadata={'thread_id': thread.id, 'paused_enrollments': paused_count},
        )
        thread.refresh_from_db()
        return Response({'thread': _serialize_thread_summary(thread), 'paused_enrollments': paused_count})


class OutreachInboxThreadReplyView(APIView):
    """
    Reply composer. Never sends real mail while OUTREACH_SENDING_ENABLED is OFF or
    no provider is connected — truthfully logs status='not_configured' (or 'suppressed').
    """

    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, thread_id):
        return _create_outbound_thread_message(request, thread_id, kind='reply')


class OutreachInboxThreadForwardView(APIView):
    """Forward composer with recipient validation, suppression guard, and truthful send state."""

    outreach_section = 'inbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, thread_id):
        return _create_outbound_thread_message(request, thread_id, kind='forward')


def _create_outbound_thread_message(request, thread_id, kind='reply'):
    thread = OutreachEmailThread.objects.select_related('prospect').filter(pk=thread_id).first()
    if not thread:
        return Response({'detail': 'Thread not found.'}, status=status.HTTP_404_NOT_FOUND)

    data = request.data if isinstance(request.data, dict) else {}
    body_text = sanitize_email_text(data.get('body_text') or '')
    if not body_text:
        return Response({'detail': 'Message body cannot be empty.'}, status=status.HTTP_400_BAD_REQUEST)

    raw_to = data.get('recipient_email') if kind == 'forward' else (data.get('recipient_email') or thread.primary_sender_email)
    if '\r' in str(raw_to or '') or '\n' in str(raw_to or ''):
        return Response({'detail': 'Invalid recipient email header characters.'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        recipient_email = normalize_email(raw_to)
    except DjangoValidationError as exc:
        return Response({'detail': str(exc.messages[0] if hasattr(exc, 'messages') else exc)}, status=status.HTTP_400_BAD_REQUEST)

    prefix = 'Re: ' if kind == 'reply' else 'Fwd: '
    default_subject = thread.subject if thread.subject.lower().startswith(prefix.lower()) else f"{prefix}{thread.subject}"
    subject = sanitize_email_text(data.get('subject') or default_subject, max_chars=255).replace('\n', ' ')
    attachments = sanitize_attachment_metadata(data.get('attachments_metadata') or [])

    if is_email_suppressed(recipient_email):
        delivery_status = 'suppressed'
        evidence = 'Blocked by global Outreach suppression / Do-Not-Contact list.'
    elif not _outbound_sending_allowed():
        delivery_status = 'not_configured'
        evidence = 'Saved as draft/ledger entry only — live Outreach sending is paused (OUTREACH_SENDING_ENABLED=false) and no provider is approved.'
    else:
        delivery_status = 'not_configured'
        evidence = 'Provider dispatch is deferred until email provider integration is approved.'

    now = timezone.now()
    msg = OutreachEmailMessage.objects.create(
        thread=thread,
        prospect=thread.prospect,
        direction='outbound',
        message_kind=kind,
        sender_email=request.user.email or 'brixellabs@gmail.com',
        sender_name=request.user.username,
        recipient_email=recipient_email,
        subject=subject,
        body_text=body_text,
        attachments_metadata=attachments,
        is_read=True,
        provider='none',
        provider_message_id='',
        delivery_status=delivery_status,
        status_evidence=evidence,
        sent_at=None,
        created_by=request.user.username,
    )
    thread.snippet = build_snippet(body_text)
    thread.last_message_at = now
    thread.message_count = thread.messages.count()
    thread.is_unread = False
    if attachments:
        thread.has_attachments = True
    thread.save(update_fields=['snippet', 'last_message_at', 'message_count', 'is_unread', 'has_attachments', 'updated_at'])

    record_outreach_audit(
        action=f'inbox_{kind}_recorded',
        summary=f"{kind.title()} to {recipient_email} recorded with status={delivery_status} by {request.user.username}.",
        actor=request.user.username,
        prospect=thread.prospect,
        lead=thread.lead,
        client=thread.client,
        metadata={'thread_id': thread.id, 'message_id': msg.id, 'delivery_status': delivery_status},
    )

    return Response(
        {
            'sent_live': False,
            'delivery_status': delivery_status,
            'detail': evidence,
            'message': _serialize_message(msg),
        },
        status=status.HTTP_201_CREATED,
    )
