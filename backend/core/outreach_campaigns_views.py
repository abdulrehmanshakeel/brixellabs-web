"""
Outreach Campaigns API views (server-side RBAC via HasOutreachSectionAccess).
- Explicit CRM Admin production approval required before launching any live campaign.
- Never launches automatically in QA; respects campaign kill switch AND global OUTREACH_SENDING_ENABLED.
- Test send routes strictly to OUTREACH_TEST_INBOX.
- All lifecycle actions recorded in append-only OutreachAuditEvent.
"""

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, get_user_crm_profile, resolve_crm_role
from .models import (
    OutreachAuditEvent,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachProspect,
    OutreachSequenceEnrollment,
)
from .outreach_campaigns_service import (
    ALLOWED_TEMPLATE_VARS,
    CampaignError,
    build_campaign_report,
    dispatch_single_campaign_message,
    evaluate_audience_eligibility,
    preview_csv_audience,
    validate_campaign_timezone,
    validate_template_safety,
)
from .outreach_outbox_service import OutboxError, is_live_sending_enabled
from .outreach_utils import record_outreach_audit
from .serializers import sanitize_text


def _serialize_campaign(c, members_count=None):
    return {
        'id': c.id,
        'name': c.name,
        'objective': c.objective,
        'description': c.description,
        'status': c.status,
        'owner_id': c.owner_id,
        'owner_username': c.owner.username if c.owner_id and c.owner else None,
        'audience_filters': c.audience_filters or {},
        'email_template_id': c.email_template_id,
        'subject_template': c.subject_template,
        'body_template': c.body_template,
        'daily_send_cap': c.daily_send_cap,
        'per_account_rate_per_hour': c.per_account_rate_per_hour,
        'min_gap_seconds': c.min_gap_seconds,
        'send_window_start': c.send_window_start,
        'send_window_end': c.send_window_end,
        'timezone': c.timezone,
        'sending_days': c.sending_days or [0, 1, 2, 3, 4],
        'sender_name': c.sender_name,
        'sender_email': c.sender_email,
        'track_opens': c.track_opens,
        'track_clicks': c.track_clicks,
        'stop_on_reply': c.stop_on_reply,
        'stop_on_bounce': c.stop_on_bounce,
        'require_manual_approval': c.require_manual_approval,
        'kill_switch_active': c.kill_switch_active,
        'approved_by': c.approved_by,
        'approved_at': c.approved_at.isoformat() if c.approved_at else None,
        'production_approval_note': c.production_approval_note,
        'paused_at': c.paused_at.isoformat() if c.paused_at else None,
        'stopped_by': c.stopped_by,
        'stopped_at': c.stopped_at.isoformat() if c.stopped_at else None,
        'members_count': members_count if members_count is not None else c.members.count(),
        'created_by': c.created_by,
        'created_at': c.created_at.isoformat(),
        'updated_at': c.updated_at.isoformat(),
    }


def _apply_campaign_fields(c, data):
    if 'name' in data:
        c.name = sanitize_text(data['name'], 160)
    if 'objective' in data:
        c.objective = sanitize_text(data['objective'], 255)
    if 'description' in data:
        c.description = sanitize_text(data['description'], 2000)
    if 'audience_filters' in data and isinstance(data['audience_filters'], dict):
        c.audience_filters = data['audience_filters']
    if 'subject_template' in data:
        c.subject_template = validate_template_safety(data['subject_template'])[:255]
    if 'body_template' in data:
        c.body_template = validate_template_safety(data['body_template'])
    if 'sender_name' in data:
        c.sender_name = sanitize_text(data['sender_name'], 128)
    if 'sender_email' in data:
        c.sender_email = str(data['sender_email'] or '').strip().lower()[:254]
    if 'timezone' in data:
        c.timezone = validate_campaign_timezone(data['timezone'])
    if 'daily_send_cap' in data:
        cap = int(data['daily_send_cap'])
        if cap < 1 or cap > 500:
            raise CampaignError('daily_send_cap must be between 1 and 500.')
        c.daily_send_cap = cap
    if 'per_account_rate_per_hour' in data:
        rate = int(data['per_account_rate_per_hour'])
        if rate < 1 or rate > 200:
            raise CampaignError('per_account_rate_per_hour must be between 1 and 200.')
        c.per_account_rate_per_hour = rate
    if 'min_gap_seconds' in data:
        c.min_gap_seconds = max(10, min(int(data['min_gap_seconds']), 3600))
    if 'send_window_start' in data:
        c.send_window_start = max(0, min(int(data['send_window_start']), 23))
    if 'send_window_end' in data:
        c.send_window_end = max(0, min(int(data['send_window_end']), 23))
    if 'sending_days' in data and isinstance(data['sending_days'], list):
        c.sending_days = [int(d) for d in data['sending_days'] if str(d).isdigit() and 0 <= int(d) <= 6]
    if 'track_opens' in data:
        c.track_opens = bool(data['track_opens'])
    if 'track_clicks' in data:
        c.track_clicks = bool(data['track_clicks'])
    if 'stop_on_reply' in data:
        c.stop_on_reply = bool(data['stop_on_reply'])
    if 'stop_on_bounce' in data:
        c.stop_on_bounce = bool(data['stop_on_bounce'])
    if 'owner_id' in data:
        if not data['owner_id']:
            c.owner = None
        else:
            owner = User.objects.filter(pk=data['owner_id'], is_active=True, is_staff=True).first()
            if not owner:
                raise CampaignError('Valid active staff owner not found.')
            c.owner = owner


class OutreachCampaignListView(APIView):
    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        status_filter = (request.query_params.get('status') or '').strip()
        qs = OutreachCampaign.objects.select_related('owner').annotate(m_count=Count('members'))
        if status_filter and status_filter.lower() != 'all':
            qs = qs.filter(status__iexact=status_filter)
        campaigns = list(qs.order_by('-created_at'))
        return Response({
            'results': [_serialize_campaign(c, members_count=c.m_count) for c in campaigns],
            'allowed_template_vars': list(ALLOWED_TEMPLATE_VARS),
            'global_sending_enabled': is_live_sending_enabled(),
            'can_write': bool(get_user_crm_profile(request.user)['outreach_can_write']),
            'is_admin': resolve_crm_role(request.user) == 'admin',
        })

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        c = OutreachCampaign(owner=request.user, created_by=request.user.username)
        try:
            _apply_campaign_fields(c, data)
            c.save()
        except (CampaignError, ValueError, TypeError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except DjangoValidationError as exc:
            return Response({'detail': '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        record_outreach_audit(
            action='campaign_created',
            summary=f"Campaign '{c.name}' created by {request.user.username} (cap={c.daily_send_cap}/day, rate={c.per_account_rate_per_hour}/hr).",
            actor=request.user.username,
            campaign=c,
            metadata={'campaign_id': c.id, 'daily_send_cap': c.daily_send_cap, 'track_opens': c.track_opens, 'track_clicks': c.track_clicks},
        )
        return Response({'campaign': _serialize_campaign(c, 0)}, status=status.HTTP_201_CREATED)


class OutreachCampaignDetailView(APIView):
    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, campaign_id):
        c = OutreachCampaign.objects.select_related('owner').filter(pk=campaign_id).first()
        if not c:
            return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
        audits = [
            {'id': a.id, 'action': a.action, 'summary': a.summary, 'actor': a.actor, 'created_at': a.created_at.isoformat()}
            for a in OutreachAuditEvent.objects.filter(campaign=c).order_by('-created_at')[:30]
        ]
        return Response({
            'campaign': _serialize_campaign(c),
            'audit_events': audits,
            'global_sending_enabled': is_live_sending_enabled(),
            'allowed_template_vars': list(ALLOWED_TEMPLATE_VARS),
        })

    def patch(self, request, campaign_id):
        c = OutreachCampaign.objects.filter(pk=campaign_id).first()
        if not c:
            return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
        if c.status in ('Stopped', 'Archived'):
            return Response({'detail': f"Cannot edit campaign in '{c.status}' state."}, status=status.HTTP_409_CONFLICT)
        try:
            _apply_campaign_fields(c, request.data if isinstance(request.data, dict) else {})
            c.save()
        except (CampaignError, ValueError, TypeError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except DjangoValidationError as exc:
            return Response({'detail': '; '.join(exc.messages) if hasattr(exc, 'messages') else str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        record_outreach_audit(
            action='campaign_updated',
            summary=f"Campaign '{c.name}' updated by {request.user.username}.",
            actor=request.user.username,
            campaign=c,
        )
        return Response({'campaign': _serialize_campaign(c)})


class OutreachCampaignPreviewView(APIView):
    """Returns eligible count, categorized exclusions, and up to 5 personalized previews."""

    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, campaign_id):
        c = OutreachCampaign.objects.filter(pk=campaign_id).first()
        if not c:
            return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
        res = evaluate_audience_eligibility(c)
        return Response({
            'campaign_id': c.id,
            'total_evaluated': res['total_evaluated'],
            'eligible_count': res['eligible_count'],
            'excluded_total': res['excluded_total'],
            'excluded_counts': res['excluded_counts'],
            'excluded_samples': res['excluded_samples'],
            'sample_previews': res['sample_previews'],
        })


class OutreachCampaignCSVView(APIView):
    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, campaign_id):
        c = OutreachCampaign.objects.filter(pk=campaign_id).first()
        if not c:
            return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
        upload = request.FILES.get('file')
        if not upload:
            return Response({'detail': 'CSV file is required.'}, status=status.HTTP_400_BAD_REQUEST)
        add_flag = str(request.data.get('add_to_campaign') or 'false').lower() in ('true', '1', 'yes')
        try:
            res = preview_csv_audience(c, upload.read(), add_to_campaign=add_flag, actor=request.user.username)
        except CampaignError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        if add_flag:
            record_outreach_audit(
                action='campaign_audience_csv',
                summary=f"CSV added {res['counts']['added_members']} eligible member(s) to '{c.name}' by {request.user.username}.",
                actor=request.user.username,
                campaign=c,
                metadata=res['counts'],
            )
        return Response(res)


class OutreachCampaignMembersSyncView(APIView):
    """Sync eligible prospects matching campaign.audience_filters into OutreachCampaignMember."""

    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, campaign_id):
        c = OutreachCampaign.objects.filter(pk=campaign_id).first()
        if not c:
            return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
        eval_res = evaluate_audience_eligibility(c)
        added = 0
        for p in eval_res['eligible_prospects']:
            _, created = OutreachCampaignMember.objects.get_or_create(
                campaign=c,
                prospect=p,
                defaults={'source': 'Audience Filter', 'added_by': request.user.username, 'status': 'Active'},
            )
            if created:
                added += 1
        record_outreach_audit(
            action='campaign_members_synced',
            summary=f"Synced {added} eligible member(s) to '{c.name}' ({eval_res['excluded_total']} excluded).",
            actor=request.user.username,
            campaign=c,
            metadata={'added': added, 'excluded': eval_res['excluded_counts']},
        )
        return Response({
            'added': added,
            'eligible_count': eval_res['eligible_count'],
            'excluded_counts': eval_res['excluded_counts'],
        })


class OutreachCampaignTestSendView(APIView):
    """Routes a single personalized test message strictly to OUTREACH_TEST_INBOX."""

    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, campaign_id):
        c = OutreachCampaign.objects.filter(pk=campaign_id).first()
        if not c:
            return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
        eval_res = evaluate_audience_eligibility(c)
        if not eval_res['eligible_prospects']:
            return Response({'detail': 'No eligible prospects available to preview/test-send.'}, status=status.HTTP_400_BAD_REQUEST)
        target_prospect = eval_res['eligible_prospects'][0]
        try:
            res = dispatch_single_campaign_message(c, target_prospect, actor=request.user.username, test_mode=True)
        except (CampaignError, OutboxError) as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({
            'sent_live': False,
            'detail': res['detail'],
            'delivery_status': res['message'].delivery_status,
        })


class OutreachCampaignApproveView(APIView):
    """Admin-only explicit production approval gate (never auto-approved in QA)."""

    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, campaign_id):
        if resolve_crm_role(request.user) != 'admin':
            return Response({'detail': 'Only CRM Admin can approve a campaign for production.'}, status=status.HTTP_403_FORBIDDEN)
        c = OutreachCampaign.objects.filter(pk=campaign_id).first()
        if not c:
            return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
        if c.status in ('Stopped', 'Archived'):
            return Response({'detail': f"Cannot approve campaign in '{c.status}' state."}, status=status.HTTP_409_CONFLICT)
        note = sanitize_text((request.data or {}).get('approval_note') or '', 255)
        if not note:
            return Response({'detail': 'Explicit production approval_note is required.'}, status=status.HTTP_400_BAD_REQUEST)
        c.status = 'Approved'
        c.approved_by = request.user.username
        c.approved_at = timezone.now()
        c.production_approval_note = note
        c.save()
        record_outreach_audit(
            action='campaign_approved',
            summary=f"Campaign '{c.name}' approved for production by {request.user.username}: {note}",
            actor=request.user.username,
            campaign=c,
        )
        return Response({'campaign': _serialize_campaign(c)})


class OutreachCampaignLaunchView(APIView):
    """Requires Approved status + kill-switch OFF + global kill-switch ON + explicit confirm."""

    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, campaign_id):
        if resolve_crm_role(request.user) != 'admin':
            return Response({'detail': 'Only CRM Admin can launch a live campaign.'}, status=status.HTTP_403_FORBIDDEN)
        data = request.data if isinstance(request.data, dict) else {}
        if not bool(data.get('confirm_production_launch', False)):
            return Response({'detail': 'Explicit confirm_production_launch=true is required.'}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            c = OutreachCampaign.objects.select_for_update().filter(pk=campaign_id).first()
            if not c:
                return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
            if c.kill_switch_active:
                return Response({'detail': 'Campaign kill switch is ACTIVE. Disable kill switch before launching.'}, status=status.HTTP_409_CONFLICT)
            if c.status != 'Approved':
                return Response({'detail': f"Campaign must be Approved before launch (current: {c.status})."}, status=status.HTTP_409_CONFLICT)
            if not is_live_sending_enabled():
                return Response(
                    {'detail': 'Global kill switch (OUTREACH_SENDING_ENABLED) is OFF. Real campaign launch blocked safely.'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            c.status = 'Active'
            c.save()
        record_outreach_audit(
            action='campaign_launched',
            summary=f"Campaign '{c.name}' launched by {request.user.username}.",
            actor=request.user.username,
            campaign=c,
        )
        return Response({'campaign': _serialize_campaign(c)})


class OutreachCampaignLifecycleView(APIView):
    """Unified pause / resume / stop / archive action handler."""

    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]
    lifecycle_action = ''

    def post(self, request, campaign_id):
        action = self.lifecycle_action
        with transaction.atomic():
            c = OutreachCampaign.objects.select_for_update().filter(pk=campaign_id).first()
            if not c:
                return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
            now = timezone.now()
            if action == 'pause':
                if c.status not in ('Active', 'Approved'):
                    return Response({'detail': f"Cannot pause campaign in '{c.status}' state."}, status=status.HTTP_409_CONFLICT)
                c.status = 'Paused'
                c.paused_at = now
            elif action == 'resume':
                if c.status != 'Paused':
                    return Response({'detail': f"Cannot resume campaign in '{c.status}' state."}, status=status.HTTP_409_CONFLICT)
                if c.kill_switch_active:
                    return Response({'detail': 'Cannot resume while campaign kill switch is ACTIVE.'}, status=status.HTTP_409_CONFLICT)
                if not is_live_sending_enabled():
                    return Response({'detail': 'Global OUTREACH_SENDING_ENABLED is OFF — cannot resume live campaign.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
                c.status = 'Active'
            elif action == 'stop':
                if c.status == 'Archived':
                    return Response({'detail': 'Campaign is already archived.'}, status=status.HTTP_409_CONFLICT)
                c.status = 'Stopped'
                c.stopped_at = now
                c.stopped_by = request.user.username
                OutreachSequenceEnrollment.objects.filter(campaign=c, status__in=('Pending', 'Active')).update(
                    status='Stopped', stopped_reason=f'Campaign stopped by {request.user.username}.', updated_at=now
                )
            elif action == 'archive':
                c.status = 'Archived'
                OutreachSequenceEnrollment.objects.filter(campaign=c, status__in=('Pending', 'Active')).update(
                    status='Paused', stopped_reason='Campaign archived.', updated_at=now
                )
            c.save()
        record_outreach_audit(
            action=f'campaign_{action}',
            summary=f"Campaign '{c.name}' -> {c.status} by {request.user.username}.",
            actor=request.user.username,
            campaign=c,
        )
        return Response({'campaign': _serialize_campaign(c)})


class OutreachCampaignKillSwitchView(APIView):
    """Admin-only emergency campaign kill switch."""

    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, campaign_id):
        if resolve_crm_role(request.user) != 'admin':
            return Response({'detail': 'Only CRM Admin can toggle the campaign kill switch.'}, status=status.HTTP_403_FORBIDDEN)
        active = bool((request.data or {}).get('active', True))
        with transaction.atomic():
            c = OutreachCampaign.objects.select_for_update().filter(pk=campaign_id).first()
            if not c:
                return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
            c.kill_switch_active = active
            if active and c.status == 'Active':
                c.status = 'Paused'
                c.paused_at = timezone.now()
            c.save()
        record_outreach_audit(
            action='campaign_kill_switch',
            summary=f"Campaign '{c.name}' kill switch set to {'ON' if active else 'OFF'} by {request.user.username}.",
            actor=request.user.username,
            campaign=c,
        )
        return Response({'campaign': _serialize_campaign(c)})


class OutreachCampaignReportView(APIView):
    outreach_section = 'campaigns'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, campaign_id):
        c = OutreachCampaign.objects.filter(pk=campaign_id).first()
        if not c:
            return Response({'detail': 'Campaign not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(build_campaign_report(c))
