"""
Outreach Outbox API views (server-side RBAC enforced via HasOutreachSectionAccess).
- Tabs: drafts, scheduled, sending, sent, failed, delivery_issues.
- Zero live email sending while OUTREACH_SENDING_ENABLED is OFF / provider unapproved.
- Test mode strictly routes to configured OUTREACH_TEST_INBOX.
- Explicit confirmation required before real sends.
- Safe retry strictly limited to temporary failures under max_retries.
"""

from django.conf import settings
from django.db.models import Count, Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, get_user_crm_profile, resolve_crm_role
from .models import OutreachEmailMessage
from .outreach_outbox_service import (
    OUTBOX_TABS,
    OutboxError,
    cancel_outbox_message,
    create_draft_message,
    get_test_inbox_address,
    is_live_sending_enabled,
    process_due_scheduled_messages,
    reconcile_provider_status,
    retry_outbox_message,
    schedule_outbox_message,
    send_outbox_message,
    update_draft_message,
)


def _safe_int(raw, default, minimum, maximum):
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(val, maximum))


def _serialize_outbox_message(m, include_body=False):
    can_retry = (
        m.delivery_status in ('failed', 'soft_bounced')
        and m.failure_type == 'temporary'
        and m.retry_count < m.max_retries
    )
    payload = {
        'id': m.id,
        'thread_id': m.thread_id,
        'recipient_email': m.original_recipient_email or m.recipient_email_normalized,
        'routed_recipient_email': m.recipient_email_normalized,
        'sender_email': m.sender_email,
        'sender_name': m.sender_name,
        'subject': m.subject,
        'prospect_id': m.prospect_id,
        'prospect_name': m.prospect.full_name if m.prospect_id and m.prospect else None,
        'campaign_id': m.campaign_id,
        'campaign_name': m.campaign.name if m.campaign_id and m.campaign else None,
        'enrollment_id': m.enrollment_id,
        'sequence_name': (
            m.enrollment.sequence.name
            if m.enrollment_id and m.enrollment and m.enrollment.sequence_id
            else (m.step.sequence.name if m.step_id and m.step and m.step.sequence_id else None)
        ),
        'step_order': m.step.step_order if m.step_id and m.step else None,
        'delivery_status': m.delivery_status,
        'provider': m.provider,
        'provider_message_id': m.provider_message_id,
        'provider_status_raw': m.provider_status_raw,
        'status_evidence': m.status_evidence,
        'failure_type': m.failure_type,
        'error_message': m.error_message,
        'retry_count': m.retry_count,
        'max_retries': m.max_retries,
        'can_retry': can_retry,
        'can_cancel': m.delivery_status in ('draft', 'scheduled'),
        'can_edit': m.delivery_status in ('draft', 'scheduled'),
        'test_mode': m.test_mode,
        'scheduled_for': m.scheduled_for.isoformat() if m.scheduled_for else None,
        'schedule_timezone': m.schedule_timezone or getattr(settings, 'TIME_ZONE', 'Asia/Karachi'),
        'sent_at': m.sent_at.isoformat() if m.sent_at else None,
        'approved_by': m.approved_by,
        'approved_at': m.approved_at.isoformat() if m.approved_at else None,
        'cancelled_by': m.cancelled_by,
        'cancelled_at': m.cancelled_at.isoformat() if m.cancelled_at else None,
        'last_reconciled_at': m.last_reconciled_at.isoformat() if m.last_reconciled_at else None,
        'idempotency_key': m.idempotency_key,
        'created_by': m.created_by,
        'created_at': m.created_at.isoformat(),
    }
    if include_body:
        payload['body_text'] = m.body_text
        payload['send_attempts'] = m.send_attempts or []
    return payload


class OutreachOutboxListView(APIView):
    """List Outbox messages across the 6 tabs or create a new draft."""

    outreach_section = 'outbox'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        params = request.query_params
        tab = (params.get('tab') or 'drafts').strip().lower()
        base_qs = OutreachEmailMessage.objects.filter(direction='outbound').select_related(
            'prospect', 'campaign', 'enrollment__sequence', 'step__sequence',
        )

        # Compute tab counts in one aggregate query
        agg = OutreachEmailMessage.objects.filter(direction='outbound').aggregate(
            drafts=Count('id', filter=Q(delivery_status__in=OUTBOX_TABS['drafts'])),
            scheduled=Count('id', filter=Q(delivery_status__in=OUTBOX_TABS['scheduled'])),
            sending=Count('id', filter=Q(delivery_status__in=OUTBOX_TABS['sending'])),
            sent=Count('id', filter=Q(delivery_status__in=OUTBOX_TABS['sent'])),
            failed=Count('id', filter=Q(delivery_status__in=OUTBOX_TABS['failed'])),
            delivery_issues=Count('id', filter=Q(delivery_status__in=OUTBOX_TABS['delivery_issues'])),
        )

        qs = base_qs
        if tab in OUTBOX_TABS:
            qs = qs.filter(delivery_status__in=OUTBOX_TABS[tab])

        q = (params.get('q') or '').strip()
        if q:
            qs = qs.filter(
                Q(subject__icontains=q)
                | Q(recipient_email_normalized__icontains=q)
                | Q(original_recipient_email__icontains=q)
                | Q(sender_email__icontains=q)
                | Q(campaign__name__icontains=q)
                | Q(prospect__full_name__icontains=q)
            )

        campaign_id = (params.get('campaign') or '').strip()
        if campaign_id and campaign_id.lower() != 'all':
            qs = qs.filter(campaign_id=campaign_id)

        if tab == 'scheduled':
            qs = qs.order_by('scheduled_for', '-created_at')
        elif tab == 'sent':
            qs = qs.order_by('-sent_at', '-created_at')
        else:
            qs = qs.order_by('-created_at')

        page = _safe_int(params.get('page'), 1, 1, 10000)
        page_size = _safe_int(params.get('page_size'), 20, 1, 100)
        total = qs.count()
        offset = (page - 1) * page_size
        rows = list(qs[offset:offset + page_size])

        test_inbox = get_test_inbox_address()
        return Response({
            'tab': tab,
            'results': [_serialize_outbox_message(m) for m in rows],
            'counts': {k: int(v or 0) for k, v in agg.items()},
            'pagination': {
                'page': page,
                'page_size': page_size,
                'total': total,
                'total_pages': max(1, (total + page_size - 1) // page_size),
            },
            'readiness': {
                'live_sending_enabled': is_live_sending_enabled(),
                'test_inbox_configured': bool(test_inbox),
                'test_inbox_email': test_inbox,
                'default_timezone': getattr(settings, 'TIME_ZONE', 'Asia/Karachi'),
            },
            'can_write': bool(get_user_crm_profile(request.user)['outreach_can_write']),
        })

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            msg, created = create_draft_message(data, actor=request.user.username)
        except OutboxError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response(
            {'created': created, 'message': _serialize_outbox_message(msg, include_body=True)},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class OutreachOutboxDetailView(APIView):
    """Message detail view & draft/scheduled editor."""

    outreach_section = 'outbox'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, message_id):
        msg = OutreachEmailMessage.objects.select_related(
            'prospect', 'campaign', 'enrollment__sequence', 'step__sequence',
        ).filter(pk=message_id, direction='outbound').first()
        if not msg:
            return Response({'detail': 'Outbox message not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response({'message': _serialize_outbox_message(msg, include_body=True)})

    def patch(self, request, message_id):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            msg = update_draft_message(message_id, data, actor=request.user.username)
        except OutboxError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({'message': _serialize_outbox_message(msg, include_body=True)})


class OutreachOutboxScheduleView(APIView):
    outreach_section = 'outbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, message_id):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            msg = schedule_outbox_message(
                msg_id=message_id,
                raw_scheduled_for=data.get('scheduled_for'),
                tz_name=data.get('timezone'),
                actor=request.user.username,
            )
        except OutboxError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({'message': _serialize_outbox_message(msg, include_body=True)})


class OutreachOutboxCancelView(APIView):
    outreach_section = 'outbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, message_id):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            msg, changed = cancel_outbox_message(
                msg_id=message_id,
                actor=request.user.username,
                reason=data.get('reason') or '',
            )
        except OutboxError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({'cancelled': changed, 'message': _serialize_outbox_message(msg, include_body=True)})


class OutreachOutboxSendView(APIView):
    outreach_section = 'outbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, message_id):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            res = send_outbox_message(
                msg_id=message_id,
                actor=request.user.username,
                confirm_real_send=bool(data.get('confirm_real_send', False)),
                test_mode=data.get('test_mode'),
                idempotency_key=data.get('idempotency_key'),
            )
        except OutboxError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({
            'duplicate': res['duplicate'],
            'sent_live': res['sent_live'],
            'detail': res['detail'],
            'message': _serialize_outbox_message(res['message'], include_body=True),
        })


class OutreachOutboxRetryView(APIView):
    outreach_section = 'outbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, message_id):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            res = retry_outbox_message(
                msg_id=message_id,
                actor=request.user.username,
                test_mode=data.get('test_mode'),
            )
        except OutboxError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({
            'duplicate': res['duplicate'],
            'sent_live': res['sent_live'],
            'detail': res['detail'],
            'message': _serialize_outbox_message(res['message'], include_body=True),
        })


class OutreachOutboxReconcileView(APIView):
    """Admin-only manual/webhook status reconciliation endpoint."""

    outreach_section = 'outbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, message_id):
        if resolve_crm_role(request.user) != 'admin':
            return Response({'detail': 'Only CRM Admin can manually reconcile provider delivery statuses.'}, status=status.HTTP_403_FORBIDDEN)
        data = request.data if isinstance(request.data, dict) else {}
        try:
            res = reconcile_provider_status(
                msg_id=message_id,
                new_status=data.get('status'),
                raw_status=data.get('raw_status') or '',
                provider_message_id=data.get('provider_message_id') or '',
                actor=request.user.username,
            )
        except OutboxError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({
            'updated': res['updated'],
            'reason': res['reason'],
            'message': _serialize_outbox_message(res['message'], include_body=True),
        })


class OutreachOutboxProcessDueView(APIView):
    """Idempotent runner for due scheduled messages (Admin only)."""

    outreach_section = 'outbox'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request):
        if resolve_crm_role(request.user) != 'admin':
            return Response({'detail': 'Only CRM Admin can trigger scheduled Outbox processing.'}, status=status.HTTP_403_FORBIDDEN)
        res = process_due_scheduled_messages(actor=request.user.username)
        return Response(res)
