"""
Deals & Proposals CRM API views.
- Deals linked to existing CRMLead and/or CRMClient (zero payment processing).
- Proposals support Draft, Sent, Pending Response, Accepted, Rejected with immutable versions.
- Proposals are NEVER marked Sent unless email dispatch actually succeeds.
- Safe HTML preview/download export (zero heavy PDF binary dependency on Vercel).
"""

import uuid
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasCRMSectionAccess
from .crm_views import _get_client_ip
from .emails import (
    build_proposal_html_document,
    get_email_integration_status,
    send_proposal_email,
)
from .models import (
    AuditLog,
    CRMDeal,
    CRMDealActivity,
    CRMEmailLog,
    CRMProposal,
    CRMProposalVersion,
)
from .serializers import (
    CRMDealDetailSerializer,
    CRMDealOutcomeSerializer,
    CRMDealSerializer,
    CRMProposalDetailSerializer,
    CRMProposalSerializer,
    CRMProposalStatusSerializer,
)

DEAL_STAGE_ORDER = [c[0] for c in CRMDeal.STAGE_CHOICES]
DEAL_ALLOWED_SORTS = {
    'created_at': 'created_at',
    '-created_at': '-created_at',
    'title': 'title',
    '-title': '-title',
    'estimated_value': 'estimated_value',
    '-estimated_value': '-estimated_value',
    'expected_close_date': 'expected_close_date',
    '-expected_close_date': '-expected_close_date',
    'stage': 'stage',
    '-stage': '-stage',
}

DEFAULT_TERMS_NOTE = (
    "Standard payment schedule: 50% advance, 30% development milestone, 20% before final handover. "
    "Quotation valid for 15 calendar days from date of issue. "
    "Domain, hosting, paid APIs, and third-party licences are excluded unless expressly stated."
)


def record_deal_activity(deal, action, summary, actor):
    return CRMDealActivity.objects.create(
        id=f"dact-{uuid.uuid4().hex[:8]}",
        deal=deal,
        action=action,
        summary=summary,
        actor=actor or 'System',
    )


def create_proposal_version(proposal, actor, change_note='', is_sent_snapshot=False, status_override=None):
    return CRMProposalVersion.objects.create(
        id=f"pver-{uuid.uuid4().hex[:8]}",
        proposal=proposal,
        version_number=proposal.current_version,
        status_at_snapshot=status_override or proposal.status,
        title=proposal.title,
        summary=proposal.summary,
        scope_items=list(proposal.scope_items or []),
        terms_note=proposal.terms_note,
        currency=proposal.currency,
        total_value=proposal.total_value,
        valid_until=proposal.valid_until,
        change_note=(change_note or '')[:255],
        is_sent_snapshot=is_sent_snapshot,
        created_by=actor or 'System',
    )


def _build_deal_summary():
    grouped = {
        row['stage']: row['count']
        for row in CRMDeal.objects.values('stage').annotate(count=Count('id'))
    }
    by_currency = [
        {'currency': row['currency'], 'total': str(row['total'] or Decimal('0.00'))}
        for row in CRMDeal.objects.exclude(stage='Lost')
        .values('currency')
        .annotate(total=Sum('estimated_value'))
        .order_by('currency')
    ]
    return {
        'stages': [{'stage': s, 'count': grouped.get(s, 0)} for s in DEAL_STAGE_ORDER],
        'total_deals': sum(grouped.values()),
        'active_value_by_currency': by_currency,
    }


class CRMDealOwnersView(APIView):
    crm_section = 'pipeline'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        users = User.objects.filter(is_active=True).filter(
            Q(is_staff=True) | Q(is_superuser=True)
        ).order_by('username')
        return Response([{'id': u.id, 'username': u.username, 'email': u.email} for u in users])


class CRMDealListView(APIView):
    """List/filter/sort/paginate CRM deals and create deals linked to Lead/Client."""

    crm_section = 'pipeline'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        qs = CRMDeal.objects.select_related('lead', 'client', 'owner').annotate(
            _proposal_count=Count('proposals')
        )
        params = request.query_params

        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(id__icontains=search)
                | Q(title__icontains=search)
                | Q(service__icontains=search)
                | Q(lead__name__icontains=search)
                | Q(client__company_name__icontains=search)
                | Q(client__contact_name__icontains=search)
            )

        stage = (params.get('stage') or '').strip()
        if stage and stage.lower() != 'all':
            qs = qs.filter(stage__iexact=stage)

        currency = (params.get('currency') or '').strip().upper()
        if currency and currency != 'ALL':
            qs = qs.filter(currency=currency)

        owner = (params.get('owner') or '').strip()
        if owner and owner.lower() != 'all':
            if owner.lower() == 'me':
                qs = qs.filter(owner=request.user)
            elif owner.lower() == 'unassigned':
                qs = qs.filter(owner__isnull=True)
            else:
                try:
                    qs = qs.filter(owner_id=int(owner))
                except (TypeError, ValueError):
                    qs = qs.none()

        sort_key = (params.get('sort') or '-created_at').strip()
        qs = qs.order_by(DEAL_ALLOWED_SORTS.get(sort_key, '-created_at'))

        page_param = params.get('page')
        page_size_param = params.get('page_size')
        if page_param is None and page_size_param is None:
            return Response(CRMDealSerializer(qs, many=True).data)

        try:
            page = max(1, int(page_param or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(page_size_param or 12)))
        except (TypeError, ValueError):
            page_size = 12

        total_count = qs.count()
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * page_size
        items = qs[offset:offset + page_size]

        return Response({
            'count': total_count,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'summary': _build_deal_summary(),
            'results': CRMDealSerializer(items, many=True).data,
        })

    def post(self, request):
        serializer = CRMDealSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            initial_stage = serializer.validated_data.get('stage', 'Discovery')
            extra_create = {
                'id': f"deal-{uuid.uuid4().hex[:8]}",
                'owner': serializer.validated_data.get('owner') or request.user,
            }
            if initial_stage in ('Won', 'Lost'):
                extra_create['closed_at'] = timezone.now()
            if initial_stage == 'Won':
                extra_create['lost_reason'] = ''
            deal = serializer.save(**extra_create)
            if deal.lead and not deal.lead.linked_deal_ref:
                deal.lead.linked_deal_ref = deal.id
                deal.lead.save(update_fields=['linked_deal_ref', 'updated_at'])

            record_deal_activity(
                deal, 'Deal Created',
                f"Deal '{deal.title}' created ({deal.currency} {deal.estimated_value}) in stage '{deal.stage}'.",
                request.user.username,
            )
            AuditLog.objects.create(
                action='CRM Deal Created',
                details=f"CRM Deal #{deal.id} created ({deal.currency} {deal.estimated_value}).",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        deal = CRMDeal.objects.select_related('lead', 'client', 'owner').prefetch_related('activities', 'proposals').get(pk=deal.id)
        return Response(CRMDealDetailSerializer(deal).data, status=status.HTTP_201_CREATED)


class CRMDealDetailView(APIView):
    crm_section = 'pipeline'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, deal_id):
        deal = (
            CRMDeal.objects.select_related('lead', 'client', 'owner')
            .prefetch_related('activities', 'proposals')
            .filter(pk=deal_id)
            .first()
        )
        if not deal:
            return Response({'detail': 'Deal not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMDealDetailSerializer(deal).data)

    def patch(self, request, deal_id):
        deal = CRMDeal.objects.select_related('lead', 'client', 'owner').filter(pk=deal_id).first()
        if not deal:
            return Response({'detail': 'Deal not found.'}, status=status.HTTP_404_NOT_FOUND)

        old_stage = deal.stage
        old_val = (deal.currency, str(deal.estimated_value))
        old_title = deal.title
        old_owner_id = deal.owner_id
        old_service = deal.service
        old_scope = deal.scope
        old_close_date = deal.expected_close_date

        serializer = CRMDealSerializer(deal, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            extra = {}
            new_stage = serializer.validated_data.get('stage', old_stage)
            if new_stage in ('Won', 'Lost') and old_stage not in ('Won', 'Lost'):
                extra['closed_at'] = timezone.now()
            elif new_stage not in ('Won', 'Lost') and old_stage in ('Won', 'Lost'):
                extra['closed_at'] = None
                extra['lost_reason'] = ''
            if new_stage == 'Won':
                extra['lost_reason'] = ''
            deal = serializer.save(**extra)

            if deal.stage != old_stage:
                action = 'Deal Won' if deal.stage == 'Won' else ('Deal Lost' if deal.stage == 'Lost' else 'Stage Changed')
                record_deal_activity(deal, action, f"Stage changed from '{old_stage}' to '{deal.stage}'.", request.user.username)
            elif (
                (deal.currency, str(deal.estimated_value)) != old_val
                or deal.title != old_title
                or deal.owner_id != old_owner_id
                or deal.service != old_service
                or deal.scope != old_scope
                or deal.expected_close_date != old_close_date
            ):
                changes = []
                if deal.title != old_title:
                    changes.append('title')
                if (deal.currency, str(deal.estimated_value)) != old_val:
                    changes.append(f"value ({deal.currency} {deal.estimated_value})")
                if deal.owner_id != old_owner_id:
                    changes.append('owner')
                if deal.service != old_service:
                    changes.append('service')
                if deal.scope != old_scope:
                    changes.append('scope')
                if deal.expected_close_date != old_close_date:
                    changes.append('expected close date')
                record_deal_activity(
                    deal, 'Deal Updated',
                    f"Deal updated: {', '.join(changes)}.",
                    request.user.username,
                )

            AuditLog.objects.create(
                action='CRM Deal Updated',
                details=f"CRM Deal #{deal.id} updated (stage: {deal.stage}).",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        deal = CRMDeal.objects.select_related('lead', 'client', 'owner').prefetch_related('activities', 'proposals').get(pk=deal.id)
        return Response(CRMDealDetailSerializer(deal).data)


class CRMDealWonView(APIView):
    crm_section = 'pipeline'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, deal_id):
        deal = CRMDeal.objects.filter(pk=deal_id).first()
        if not deal:
            return Response({'detail': 'Deal not found.'}, status=status.HTTP_404_NOT_FOUND)
        if deal.stage != 'Won':
            old_stage = deal.stage
            with transaction.atomic():
                deal.stage = 'Won'
                deal.lost_reason = ''
                deal.closed_at = timezone.now()
                deal.save(update_fields=['stage', 'lost_reason', 'closed_at', 'updated_at'])
                record_deal_activity(deal, 'Deal Won', f"Deal marked Won (from '{old_stage}').", request.user.username)
                AuditLog.objects.create(
                    action='CRM Deal Won',
                    details=f"CRM Deal #{deal.id} marked Won ({deal.currency} {deal.estimated_value}).",
                    user=request.user.username,
                    ip_address=_get_client_ip(request),
                )
            from .automation_engine import enqueue_automation_event
            enqueue_automation_event(
                'deal_won', 'deal', deal.id,
                payload={
                    'title': deal.title, 'stage': 'Won',
                    'currency': deal.currency, 'estimated_value': str(deal.estimated_value),
                    'has_client': bool(deal.client_id),
                },
                origin='deal_won',
            )
        deal = CRMDeal.objects.select_related('lead', 'client', 'owner').prefetch_related('activities', 'proposals').get(pk=deal.id)
        return Response(CRMDealDetailSerializer(deal).data)


class CRMDealLostView(APIView):
    crm_section = 'pipeline'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, deal_id):
        deal = CRMDeal.objects.filter(pk=deal_id).first()
        if not deal:
            return Response({'detail': 'Deal not found.'}, status=status.HTTP_404_NOT_FOUND)
        ser = CRMDealOutcomeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        reason = ser.validated_data.get('lost_reason', '')

        if deal.stage != 'Lost' or reason != deal.lost_reason:
            old_stage = deal.stage
            with transaction.atomic():
                deal.stage = 'Lost'
                deal.lost_reason = reason
                deal.closed_at = timezone.now()
                deal.save(update_fields=['stage', 'lost_reason', 'closed_at', 'updated_at'])
                msg = f"Deal marked Lost (from '{old_stage}')."
                if reason:
                    msg += f" Reason: {reason}"
                record_deal_activity(deal, 'Deal Lost', msg, request.user.username)
                AuditLog.objects.create(
                    action='CRM Deal Lost',
                    details=f"CRM Deal #{deal.id} marked Lost.",
                    user=request.user.username,
                    ip_address=_get_client_ip(request),
                )
        deal = CRMDeal.objects.select_related('lead', 'client', 'owner').prefetch_related('activities', 'proposals').get(pk=deal.id)
        return Response(CRMDealDetailSerializer(deal).data)


class CRMProposalListView(APIView):
    """Proposals workspace restricted to CRM Admin and Sales roles."""

    crm_section = 'proposals'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        qs = CRMProposal.objects.select_related('deal', 'deal__client', 'deal__lead').annotate(
            _version_count=Count('versions')
        )
        params = request.query_params
        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(id__icontains=search)
                | Q(title__icontains=search)
                | Q(recipient_name__icontains=search)
                | Q(recipient_email__icontains=search)
                | Q(deal__title__icontains=search)
            )
        status_filter = (params.get('status') or '').strip()
        if status_filter and status_filter.lower() != 'all':
            qs = qs.filter(status__iexact=status_filter)
        deal_id = (params.get('deal') or '').strip()
        if deal_id:
            qs = qs.filter(deal_id=deal_id)

        qs = qs.order_by('-created_at')
        grouped = {
            row['status']: row['count']
            for row in CRMProposal.objects.values('status').annotate(count=Count('id'))
        }
        return Response({
            'count': qs.count(),
            'summary': {
                'total': sum(grouped.values()),
                'draft': grouped.get('Draft', 0),
                'sent': grouped.get('Sent', 0),
                'pending': grouped.get('Pending Response', 0),
                'accepted': grouped.get('Accepted', 0),
                'rejected': grouped.get('Rejected', 0),
            },
            'email_status': get_email_integration_status(),
            'results': CRMProposalSerializer(qs, many=True).data,
        })

    def post(self, request):
        serializer = CRMProposalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        deal = serializer.validated_data['deal']
        default_name = ''
        default_email = ''
        if deal.client:
            default_name = deal.client.company_name or deal.client.contact_name
            default_email = deal.client.email
        elif deal.lead:
            default_name = deal.lead.company or deal.lead.name
            default_email = deal.lead.email

        with transaction.atomic():
            proposal = serializer.save(
                id=f"prop-{uuid.uuid4().hex[:8]}",
                status='Draft',
                current_version=1,
                recipient_name=serializer.validated_data.get('recipient_name') or default_name,
                recipient_email=serializer.validated_data.get('recipient_email') or default_email,
                valid_until=serializer.validated_data.get('valid_until') or (timezone.localdate() + timedelta(days=15)),
                terms_note=serializer.validated_data.get('terms_note') or DEFAULT_TERMS_NOTE,
                created_by=request.user.username,
            )
            create_proposal_version(proposal, request.user.username, change_note='Initial draft created')
            if deal.lead and not deal.lead.linked_proposal_ref:
                deal.lead.linked_proposal_ref = proposal.id
                deal.lead.save(update_fields=['linked_proposal_ref', 'updated_at'])

            record_deal_activity(
                deal, 'Proposal Created',
                f"Proposal '{proposal.title}' (v1, {proposal.currency} {proposal.total_value}) drafted.",
                request.user.username,
            )
            AuditLog.objects.create(
                action='CRM Proposal Created',
                details=f"Proposal #{proposal.id} drafted for Deal #{deal.id}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        proposal = CRMProposal.objects.select_related('deal').prefetch_related('versions').get(pk=proposal.id)
        return Response(CRMProposalDetailSerializer(proposal).data, status=status.HTTP_201_CREATED)


class CRMProposalDetailView(APIView):
    crm_section = 'proposals'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, proposal_id):
        proposal = CRMProposal.objects.select_related('deal').prefetch_related('versions').filter(pk=proposal_id).first()
        if not proposal:
            return Response({'detail': 'Proposal not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMProposalDetailSerializer(proposal).data)

    def patch(self, request, proposal_id):
        proposal = CRMProposal.objects.select_related('deal').filter(pk=proposal_id).first()
        if not proposal:
            return Response({'detail': 'Proposal not found.'}, status=status.HTTP_404_NOT_FOUND)

        if proposal.status in ('Accepted', 'Rejected'):
            return Response(
                {'detail': f"Cannot edit a proposal that is already '{proposal.status}'. Create a new proposal revision instead."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Prevent silently re-parenting an existing proposal onto a different deal
        if 'deal' in request.data and str(request.data.get('deal')) != str(proposal.deal_id):
            return Response(
                {'detail': 'Cannot reassign a proposal to a different deal. Create a new proposal instead.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        before_snapshot = (
            proposal.title,
            proposal.recipient_name,
            proposal.recipient_email,
            proposal.valid_until,
            proposal.currency,
            str(proposal.total_value),
            proposal.summary,
            list(proposal.scope_items or []),
            proposal.terms_note,
        )

        serializer = CRMProposalSerializer(proposal, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        import re as _re
        raw_note = _re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(request.data.get('change_note') or '')).strip()[:255]

        was_sent = proposal.status in ('Sent', 'Pending Response')
        with transaction.atomic():
            proposal = serializer.save()
            after_snapshot = (
                proposal.title,
                proposal.recipient_name,
                proposal.recipient_email,
                proposal.valid_until,
                proposal.currency,
                str(proposal.total_value),
                proposal.summary,
                list(proposal.scope_items or []),
                proposal.terms_note,
            )
            if after_snapshot == before_snapshot:
                # No-op edit: do not bump version or demote a Sent proposal back to Draft
                proposal = CRMProposal.objects.select_related('deal').prefetch_related('versions').get(pk=proposal.id)
                return Response(CRMProposalDetailSerializer(proposal).data)

            proposal.current_version += 1
            proposal.last_send_error = ''
            if was_sent:
                # Never silently overwrite what was previously sent — new version returns to Draft
                proposal.status = 'Draft'
            proposal.save(update_fields=['current_version', 'status', 'last_send_error', 'updated_at'])

            note = raw_note or (
                f"Revision v{proposal.current_version} created after prior sent version (previous snapshot preserved)."
                if was_sent
                else f"Draft updated to v{proposal.current_version}."
            )
            create_proposal_version(proposal, request.user.username, change_note=note)
            record_deal_activity(
                proposal.deal, 'Proposal Updated',
                f"Proposal '{proposal.title}' updated to v{proposal.current_version} ({proposal.status}).",
                request.user.username,
            )
            AuditLog.objects.create(
                action='CRM Proposal Revised',
                details=f"Proposal #{proposal.id} revised to v{proposal.current_version}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        proposal = CRMProposal.objects.select_related('deal').prefetch_related('versions').get(pk=proposal.id)
        return Response(CRMProposalDetailSerializer(proposal).data)


class CRMProposalSendView(APIView):
    """
    Sends a proposal via configured email integration.
    STRICTLY refuses to mark Sent if email is unconfigured or delivery fails.
    """

    crm_section = 'proposals'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, proposal_id):
        proposal = CRMProposal.objects.select_related('deal').prefetch_related('versions').filter(pk=proposal_id).first()
        if not proposal:
            return Response({'detail': 'Proposal not found.'}, status=status.HTTP_404_NOT_FOUND)
        if proposal.status in ('Accepted', 'Rejected'):
            return Response(
                {'detail': f"Cannot re-send a proposal in '{proposal.status}' state."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not proposal.recipient_email or '@' not in proposal.recipient_email:
            return Response(
                {'detail': 'A valid recipient email is required before sending this proposal.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email_status = get_email_integration_status()
        current_ver = proposal.versions.filter(version_number=proposal.current_version).first()

        if not email_status['configured']:
            err_msg = email_status['reason']
            proposal.last_send_error = err_msg
            proposal.save(update_fields=['last_send_error', 'updated_at'])
            record_deal_activity(
                proposal.deal, 'Proposal Send Failed',
                f"Proposal '{proposal.title}' (v{proposal.current_version}) NOT marked Sent: email integration not configured.",
                request.user.username,
            )
            return Response(
                {
                    'detail': err_msg,
                    'configured': False,
                    'proposal': CRMProposalDetailSerializer(proposal).data,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        sent_ok, provider, error_msg = send_proposal_email(proposal, version_obj=current_ver)
        CRMEmailLog.objects.create(
            id=f"eml-{uuid.uuid4().hex[:8]}",
            proposal=proposal,
            client=proposal.deal.client if proposal.deal else None,
            lead=proposal.deal.lead if proposal.deal else None,
            recipient_email=proposal.recipient_email,
            recipient_name=proposal.recipient_name or '',
            sender_email=email_status.get('sender', ''),
            sent_by_user=request.user,
            sent_by_username=request.user.username,
            subject=f"BrixelLabs Proposal: {proposal.title} (v{proposal.current_version})"[:255],
            body_text=proposal.summary or f"Proposal v{proposal.current_version} ({proposal.currency} {proposal.total_value})",
            provider=provider or 'none',
            delivery_status=('queued' if provider in ('resend', 'brevo') else 'accepted') if sent_ok else 'failed',
            status_evidence=(
                f"Accepted by {provider}; downstream inbox delivery/bounce requires provider webhooks."
                if sent_ok
                else (error_msg[:255] or 'Provider failed to accept proposal.')
            ),
            error_message=error_msg[:500] if error_msg else '',
        )
        if not sent_ok:
            proposal.last_send_error = error_msg or 'Delivery failed.'
            proposal.save(update_fields=['last_send_error', 'updated_at'])
            record_deal_activity(
                proposal.deal, 'Proposal Send Failed',
                f"Proposal '{proposal.title}' (v{proposal.current_version}) failed delivery via {provider}; status remains '{proposal.status}'.",
                request.user.username,
            )
            AuditLog.objects.create(
                action='CRM Proposal Send Failed',
                details=f"Proposal #{proposal.id} send failed via {provider}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
            return Response(
                {
                    'detail': proposal.last_send_error,
                    'proposal': CRMProposalDetailSerializer(proposal).data,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        with transaction.atomic():
            proposal.status = 'Sent'
            proposal.sent_at = timezone.now()
            proposal.sent_by = request.user.username
            proposal.last_send_error = ''
            proposal.save(update_fields=['status', 'sent_at', 'sent_by', 'last_send_error', 'updated_at'])
            if current_ver:
                current_ver.is_sent_snapshot = True
                current_ver.status_at_snapshot = 'Sent'
                current_ver.save(update_fields=['is_sent_snapshot', 'status_at_snapshot'])
            record_deal_activity(
                proposal.deal, 'Proposal Sent',
                f"Proposal '{proposal.title}' (v{proposal.current_version}) sent to {proposal.recipient_email} via {provider}.",
                request.user.username,
            )
            AuditLog.objects.create(
                action='CRM Proposal Sent',
                details=f"Proposal #{proposal.id} v{proposal.current_version} sent via {provider}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        from .automation_engine import enqueue_automation_event
        enqueue_automation_event(
            'proposal_sent', 'proposal', proposal.id,
            payload={
                'title': proposal.title, 'status': 'Sent',
                'email': proposal.recipient_email,
                'currency': proposal.currency, 'total': str(proposal.total_value),
            },
            dedupe_suffix=f"v{proposal.current_version}",
            origin='proposal_sent',
        )
        proposal = CRMProposal.objects.select_related('deal').prefetch_related('versions').get(pk=proposal.id)
        return Response(CRMProposalDetailSerializer(proposal).data, status=status.HTTP_200_OK)


class CRMProposalStatusView(APIView):
    """Records Pending Response, Accepted, or Rejected states on a sent proposal."""

    crm_section = 'proposals'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, proposal_id):
        proposal = CRMProposal.objects.select_related('deal').filter(pk=proposal_id).first()
        if not proposal:
            return Response({'detail': 'Proposal not found.'}, status=status.HTTP_404_NOT_FOUND)

        ser = CRMProposalStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        new_status = ser.validated_data['status']
        note = ser.validated_data.get('response_note', '')

        if proposal.status == 'Draft':
            return Response(
                {'detail': 'Send the proposal before recording client response status.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if proposal.status in ('Accepted', 'Rejected'):
            return Response(
                {'detail': f"Proposal is already finalized as '{proposal.status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if new_status == 'Pending Response' and proposal.status == 'Pending Response':
            proposal = CRMProposal.objects.select_related('deal').prefetch_related('versions').get(pk=proposal.id)
            return Response(CRMProposalDetailSerializer(proposal).data)

        with transaction.atomic():
            now = timezone.now()
            proposal.status = new_status
            if new_status == 'Pending Response':
                proposal.pending_at = now
                action = 'Proposal Pending Response'
            elif new_status == 'Accepted':
                proposal.responded_at = now
                proposal.decision_by = request.user.username
                proposal.response_note = note
                action = 'Proposal Accepted'
            else:
                proposal.responded_at = now
                proposal.decision_by = request.user.username
                proposal.response_note = note
                action = 'Proposal Rejected'
            proposal.save()

            summary = f"Proposal '{proposal.title}' (v{proposal.current_version}) marked '{new_status}'."
            if note:
                summary += f" Note: {note}"
            record_deal_activity(proposal.deal, action, summary, request.user.username)
            AuditLog.objects.create(
                action=f"CRM {action}",
                details=f"Proposal #{proposal.id} -> {new_status}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
            from .automation_engine import cancel_pending_runs
            cancel_pending_runs(
                'proposal', proposal.id, trigger_event='proposal_sent',
                reason=f"Proposal status changed to '{new_status}'.",
            )

        proposal = CRMProposal.objects.select_related('deal').prefetch_related('versions').get(pk=proposal.id)
        return Response(CRMProposalDetailSerializer(proposal).data)


class CRMProposalExportView(APIView):
    """
    Exports a standalone, strictly HTML-escaped proposal document suitable for
    browser Print-to-PDF without heavy native PDF dependencies.
    """

    crm_section = 'proposals'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, proposal_id):
        proposal = CRMProposal.objects.select_related('deal').prefetch_related('versions').filter(pk=proposal_id).first()
        if not proposal:
            return Response({'detail': 'Proposal not found.'}, status=status.HTTP_404_NOT_FOUND)

        ver_param = request.query_params.get('version')
        version_obj = None
        if ver_param is not None and str(ver_param).strip() != '':
            try:
                ver_num_req = int(ver_param)
            except (TypeError, ValueError):
                return Response({'detail': 'Version parameter must be a positive integer.'}, status=status.HTTP_400_BAD_REQUEST)
            if ver_num_req < 1:
                return Response({'detail': 'Version parameter must be a positive integer.'}, status=status.HTTP_400_BAD_REQUEST)
            version_obj = proposal.versions.filter(version_number=ver_num_req).first()
            if version_obj is None:
                return Response({'detail': f'Proposal version v{ver_num_req} not found.'}, status=status.HTTP_404_NOT_FOUND)
        else:
            version_obj = proposal.versions.filter(version_number=proposal.current_version).first()

        html_doc = build_proposal_html_document(proposal, version_obj=version_obj)
        ver_num = version_obj.version_number if version_obj else proposal.current_version
        resp = HttpResponse(html_doc, content_type='text/html; charset=utf-8')
        resp['Content-Disposition'] = f'attachment; filename="BrixelLabs_{proposal.id}_v{ver_num}.html"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'"
        return resp
