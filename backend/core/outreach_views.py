"""
Read-only Outreach Foundation API views.
- Strictly enforces server-side RBAC via HasOutreachSectionAccess.
- Never exposes API keys, passwords, or secrets.
- Safely handles environments where migration 0014 has not yet been applied
  (e.g., staging/prod preview) without crashing existing CRM endpoints.
"""

import os
from datetime import datetime, time as dt_time

from django.conf import settings
from django.contrib.auth.models import User
from django.db import OperationalError, ProgrammingError
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import (
    HasOutreachSectionAccess,
    OUTREACH_SECTIONS,
    get_user_crm_profile,
)
from .emails import get_email_integration_status
from .models import (
    AuditLog,
    CRMClient,
    CRMDeal,
    CRMLead,
    CRMProject,
    CRMTask,
    OutreachAuditEvent,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachCompany,
    OutreachConsentRecord,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequence,
    OutreachSuppression,
    OutreachWebhookEvent,
    SiteSetting,
)

SENT_STATUSES = ('accepted', 'delivered', 'opened', 'replied')
DELIVERY_ISSUE_STATUSES = ('bounced', 'complained', 'failed', 'suppressed', 'not_configured')
TERMINAL_STAGES = ('Converted', 'Unqualified', 'Unsubscribed', 'Bounced', 'Not Interested', 'Invalid Address', 'Archived')

METRIC_DEFINITIONS = {
    'total_prospects': 'Distinct OutreachProspect records matching the active date, campaign, and owner filters (archived excluded unless include_archived=true).',
    'new_prospects': 'Distinct matching prospects currently in stage New or New Prospect.',
    'first_outreach_sent': 'Distinct matching prospects with at least 1 live (non-test-mode) outbound email (accepted/delivered/opened/replied). Queued drafts and multiple follow-ups never double-count.',
    'replies_received': 'Distinct matching prospects with an inbound message, a replied thread, or stage Replied / Reply Received (deduplicated per prospect).',
    'waiting_for_response': 'Distinct matching prospects sent at least 1 live outbound email with no reply yet and not in a terminal stage (Converted, Unqualified, Unsubscribed, Bounced, Not Interested, Invalid Address, Archived).',
    'needs_attention': 'Distinct matching prospects requiring review: stage Needs Attention/Replied, overdue next_action_at, or live outbound delivery issue.',
    'qualified_prospects': 'Distinct matching prospects currently in stage Qualified or Converted.',
    'delivery_issues': 'Count of live (non-test-mode) outbound OutreachEmailMessage rows with status bounced, complained, failed, suppressed, or not_configured (message-level count).',
}


def _get_outreach_readiness():
    """Returns truthful masked integration readiness flags (zero secret values)."""
    email_st = get_email_integration_status()
    sending_enabled = os.environ.get('OUTREACH_SENDING_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
    cal_row = SiteSetting.objects.filter(pk='crm_config').first()
    cal_url = ''
    if cal_row and isinstance(cal_row.value, dict):
        cal_url = str((cal_row.value.get('calcom') or {}).get('booking_url') or '').strip()
    if not cal_url:
        cal_url = 'https://cal.com/brixellabs-mqdv2z'

    ai_configured = bool(
        (os.environ.get('OPENAI_API_KEY') or '').strip()
        or (os.environ.get('GEMINI_API_KEY') or '').strip()
        or (os.environ.get('ANTHROPIC_API_KEY') or '').strip()
    )
    cron_configured = bool((os.environ.get('OUTREACH_CRON_SECRET') or '').strip())
    cal_webhook_configured = bool(
        (os.environ.get('CALCOM_API_KEY') or '').strip()
        and (os.environ.get('CALCOM_WEBHOOK_SECRET') or '').strip()
    )

    return {
        'sending_enabled': sending_enabled,
        'email_provider': {
            'configured': email_st['configured'],
            'provider': email_st.get('provider') or 'none',
            'sender': email_st.get('sender') or '',
            'reason': email_st.get('reason') or '',
            'custom_domain_recommended': (email_st.get('provider') == 'smtp'),
        },
        'inbound_mailbox': {
            'configured': False,
            'reason': 'Inbound reply sync/webhook is not configured yet. Manual reply logging will be used.',
        },
        'ai_provider': {
            'configured': ai_configured,
            'credentials_masked': True,
            'requires_human_approval': True,
            'reason': (
                'AI drafting key detected in environment (disabled until explicitly enabled).'
                if ai_configured
                else 'No AI drafting provider key configured in environment variables.'
            ),
        },
        'scheduler': {
            'configured': cron_configured,
            'reason': (
                'Cron secret detected in environment.'
                if cron_configured
                else 'No automated scheduler/cron configured on Vercel serverless yet.'
            ),
        },
        'consultations': {
            'booking_url': cal_url,
            'webhook_configured': cal_webhook_configured,
        },
        'timezone': getattr(settings, 'TIME_ZONE', 'Asia/Karachi'),
        'credentials_masked': True,
    }


def _safe_outreach_counts():
    """Returns real DB counts from Outreach tables, or None if migration 0014 is pending."""
    try:
        return True, {
            'companies': OutreachCompany.objects.count(),
            'prospects': OutreachProspect.objects.count(),
            'campaigns': OutreachCampaign.objects.count(),
            'active_campaigns': OutreachCampaign.objects.filter(status='Active').count(),
            'sequences': OutreachSequence.objects.count(),
            'inbound_threads': OutreachEmailThread.objects.filter(has_reply=True).count(),
            'outbound_messages': OutreachEmailMessage.objects.filter(direction='outbound').count(),
            'bounced_messages': OutreachEmailMessage.objects.filter(delivery_status='bounced').count(),
            'suppressions': OutreachSuppression.objects.filter(is_active=True).count(),
            'consent_records': OutreachConsentRecord.objects.count(),
            'webhook_events': OutreachWebhookEvent.objects.count(),
            'audit_events': OutreachAuditEvent.objects.count(),
            'outreach_tasks': CRMTask.objects.filter(outreach_prospect__isnull=False).count(),
        }
    except (OperationalError, ProgrammingError):
        return False, {
            'companies': 0,
            'prospects': 0,
            'campaigns': 0,
            'active_campaigns': 0,
            'sequences': 0,
            'inbound_threads': 0,
            'outbound_messages': 0,
            'bounced_messages': 0,
            'suppressions': 0,
            'consent_records': 0,
            'webhook_events': 0,
            'audit_events': 0,
            'outreach_tasks': 0,
        }


def _linked_crm_counts(profile):
    allowed = set(profile['allowed_sections'])
    return {
        'leads': CRMLead.objects.count() if 'leads' in allowed else None,
        'clients': CRMClient.objects.count() if 'clients' in allowed else None,
        'deals': CRMDeal.objects.count() if 'pipeline' in allowed else None,
        'projects': CRMProject.objects.count() if 'projects' in allowed else None,
        'activity_logs': AuditLog.objects.count() if profile['role'] == 'admin' else None,
    }


class OutreachOverviewView(APIView):
    """
    Real calculated Outreach Overview backed strictly by live database queries.
    Supports timezone-aware date_from / date_to, campaign, and owner filters.
    Zero hardcoded demo values and zero double-counting across follow-ups or replies.
    """

    outreach_section = 'overview'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        profile = get_user_crm_profile(request.user)
        params = request.query_params
        tz = timezone.get_current_timezone()

        raw_from = (params.get('date_from') or '').strip()
        raw_to = (params.get('date_to') or '').strip()
        date_from = parse_date(raw_from) if raw_from else None
        date_to = parse_date(raw_to) if raw_to else None
        if raw_from and not date_from:
            return Response({'detail': 'Invalid date_from format. Use YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)
        if raw_to and not date_to:
            return Response({'detail': 'Invalid date_to format. Use YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)
        if date_from and date_to and date_to < date_from:
            return Response({'detail': 'date_to cannot be earlier than date_from.'}, status=status.HTTP_400_BAD_REQUEST)

        dt_start = timezone.make_aware(datetime.combine(date_from, dt_time.min), tz) if date_from else None
        dt_end = timezone.make_aware(datetime.combine(date_to, dt_time.max), tz) if date_to else None

        campaign_id = (params.get('campaign') or '').strip()
        if campaign_id.lower() == 'all':
            campaign_id = ''
        owner_param = (params.get('owner') or '').strip()
        if owner_param.lower() == 'all':
            owner_param = ''
        include_archived = str(params.get('include_archived') or '').strip().lower() in ('1', 'true', 'yes', 'on')

        readiness = _get_outreach_readiness()
        linked = _linked_crm_counts(profile)

        # Safe fallback if migration 0014 is absent
        try:
            _ = OutreachProspect.objects.exists()
            schema_ready = True
        except (OperationalError, ProgrammingError):
            schema_ready = False

        if not schema_ready:
            return Response({
                'role': profile['role'],
                'role_label': profile['role_label'],
                'can_write': profile['outreach_can_write'],
                'allowed_sections': profile['allowed_outreach_sections'],
                'schema_ready': False,
                'filters': {
                    'date_from': raw_from or None,
                    'date_to': raw_to or None,
                    'campaign': campaign_id or 'all',
                    'owner': owner_param or 'all',
                },
                'filter_options': {'campaigns': [], 'owners': []},
                'metrics': {
                    'total_prospects': 0,
                    'new_prospects': 0,
                    'first_outreach_sent': 0,
                    'replies_received': 0,
                    'waiting_for_response': 0,
                    'needs_attention': 0,
                    'qualified_prospects': 0,
                    'delivery_issues': 0,
                    'suppressions': 0,
                    'campaigns': 0,
                    'sequences': 0,
                    'outbound_messages': 0,
                    'inbound_threads': 0,
                    'outreach_tasks': 0,
                    'bounced_messages': 0,
                    'prospects': 0,
                },
                'definitions': METRIC_DEFINITIONS,
                'recent_activity': [],
                'upcoming_follow_ups': [],
                'campaign_snapshot': [],
                'records_needing_review': [],
                'linked_crm': linked,
                'readiness': readiness,
                'server_time': timezone.now().isoformat(),
            })

        now = timezone.now()

        # Filter prospects (distinct IDs prevent double-counting on joins)
        prospect_qs = OutreachProspect.objects.all()
        if not include_archived:
            prospect_qs = prospect_qs.filter(is_archived=False).exclude(stage='Archived')
        if dt_start:
            prospect_qs = prospect_qs.filter(created_at__gte=dt_start)
        if dt_end:
            prospect_qs = prospect_qs.filter(created_at__lte=dt_end)
        if campaign_id:
            prospect_qs = prospect_qs.filter(campaign_memberships__campaign_id=campaign_id)
        if owner_param == 'unassigned':
            prospect_qs = prospect_qs.filter(owner__isnull=True)
        elif owner_param.isdigit():
            prospect_qs = prospect_qs.filter(owner_id=int(owner_param))
        prospect_qs = prospect_qs.distinct()

        prospect_id_subq = prospect_qs.values_list('id', flat=True)

        # Message queryset scoped cleanly to active filters (live sends only; exclude test_mode)
        msg_qs = OutreachEmailMessage.objects.filter(direction='outbound', test_mode=False)
        if not include_archived:
            msg_qs = msg_qs.filter(
                Q(prospect__isnull=True) | (Q(prospect__is_archived=False) & ~Q(prospect__stage='Archived'))
            )
        if dt_start:
            msg_qs = msg_qs.filter(created_at__gte=dt_start)
        if dt_end:
            msg_qs = msg_qs.filter(created_at__lte=dt_end)
        if campaign_id:
            msg_qs = msg_qs.filter(campaign_id=campaign_id)
        if owner_param == 'unassigned':
            msg_qs = msg_qs.filter(prospect__owner__isnull=True)
        elif owner_param.isdigit():
            msg_qs = msg_qs.filter(prospect__owner_id=int(owner_param))

        sent_prospect_ids = set(
            OutreachEmailMessage.objects.filter(
                direction='outbound',
                test_mode=False,
                delivery_status__in=SENT_STATUSES,
                prospect_id__in=prospect_id_subq,
            )
            .filter(Q(campaign_id=campaign_id) if campaign_id else Q())
            .values_list('prospect_id', flat=True)
            .distinct()
        )

        inbound_msg_prospect_ids = set(
            OutreachEmailMessage.objects.filter(
                direction='inbound',
                prospect_id__in=prospect_id_subq,
            )
            .values_list('prospect_id', flat=True)
            .distinct()
        )
        replied_thread_prospect_ids = set(
            OutreachEmailThread.objects.filter(
                has_reply=True,
                prospect_id__in=prospect_id_subq,
            )
            .values_list('prospect_id', flat=True)
            .distinct()
        )
        issue_prospect_ids = set(
            OutreachEmailMessage.objects.filter(
                direction='outbound',
                test_mode=False,
                delivery_status__in=DELIVERY_ISSUE_STATUSES,
                prospect_id__in=prospect_id_subq,
            )
            .filter(Q(campaign_id=campaign_id) if campaign_id else Q())
            .values_list('prospect_id', flat=True)
            .distinct()
        )

        # Single flat projection of matching prospects (zero N+1!)
        prospect_rows = list(
            prospect_qs.select_related('owner').values(
                'id', 'full_name', 'email_normalized', 'company_name',
                'stage', 'priority', 'next_action', 'next_action_at', 'owner__username',
            )
        )
        total_prospects = len(prospect_rows)
        new_prospects = 0
        qualified_prospects = 0
        replied_ids = set(inbound_msg_prospect_ids) | set(replied_thread_prospect_ids)
        waiting_ids = set()
        attention_map = {}

        for row in prospect_rows:
            pid = row['id']
            st = row['stage']
            if st in ('New', 'New Prospect'):
                new_prospects += 1
            if st in ('Qualified', 'Converted'):
                qualified_prospects += 1
            if st in ('Replied', 'Reply Received'):
                replied_ids.add(pid)

            has_reply = pid in replied_ids
            if (pid in sent_prospect_ids or st in ('First Outreach', 'Waiting')) and not has_reply and st not in TERMINAL_STAGES:
                waiting_ids.add(pid)

            reasons = []
            if st == 'Needs Attention':
                reasons.append('Flagged Needs Attention')
            if st in ('Replied', 'Reply Received'):
                reasons.append('Replied — needs triage')
            if row['next_action_at'] and row['next_action_at'] < now and st not in TERMINAL_STAGES:
                reasons.append('Overdue follow-up')
            if pid in issue_prospect_ids or st in ('Bounced', 'Invalid Address'):
                reasons.append('Delivery issue')
            if reasons:
                attention_map[pid] = {
                    'id': pid,
                    'full_name': row['full_name'],
                    'email': row['email_normalized'],
                    'company_name': row['company_name'],
                    'stage': st,
                    'priority': row['priority'],
                    'owner': row['owner__username'] or 'Unassigned',
                    'reasons': reasons,
                }

        delivery_issues_count = msg_qs.filter(delivery_status__in=DELIVERY_ISSUE_STATUSES).count()
        bounced_count = msg_qs.filter(delivery_status='bounced').count()
        outbound_total = msg_qs.count()
        suppressions_count = OutreachSuppression.objects.filter(is_active=True).count()
        sequences_count = OutreachSequence.objects.count()

        # Campaign snapshot — single annotated query (no N+1, live sends only!)
        camp_qs = OutreachCampaign.objects.annotate(
            member_count=Count('members', distinct=True),
            sent_count=Count(
                'email_messages',
                filter=Q(email_messages__direction='outbound', email_messages__test_mode=False, email_messages__delivery_status__in=SENT_STATUSES),
                distinct=True,
            ),
            issue_count=Count(
                'email_messages',
                filter=Q(email_messages__direction='outbound', email_messages__test_mode=False, email_messages__delivery_status__in=DELIVERY_ISSUE_STATUSES),
                distinct=True,
            ),
        ).order_by('-created_at')
        if campaign_id:
            camp_qs = camp_qs.filter(pk=campaign_id)
        campaign_snapshot = [
            {
                'id': c.id,
                'name': c.name,
                'status': c.status,
                'daily_send_cap': c.daily_send_cap,
                'member_count': c.member_count,
                'sent_count': c.sent_count,
                'issue_count': c.issue_count,
            }
            for c in camp_qs[:6]
        ]

        # Recent outreach activity
        aud_qs = OutreachAuditEvent.objects.all()
        if campaign_id:
            aud_qs = aud_qs.filter(campaign_id=campaign_id)
        if dt_start:
            aud_qs = aud_qs.filter(created_at__gte=dt_start)
        if dt_end:
            aud_qs = aud_qs.filter(created_at__lte=dt_end)
        recent_activity = [
            {
                'id': a.id,
                'action': a.action,
                'summary': a.summary,
                'actor': a.actor,
                'prospect_id': a.prospect_id,
                'campaign_id': a.campaign_id,
                'created_at': a.created_at.isoformat(),
            }
            for a in aud_qs.order_by('-created_at')[:10]
        ]

        # Upcoming follow-ups (CRMTask linked to Outreach + prospects with next_action_at)
        task_qs = CRMTask.objects.select_related('outreach_prospect', 'assignee').filter(
            outreach_prospect__isnull=False,
        ).exclude(status='Completed')
        if campaign_id:
            task_qs = task_qs.filter(outreach_campaign_id=campaign_id)
        if owner_param == 'unassigned':
            task_qs = task_qs.filter(assignee__isnull=True)
        elif owner_param.isdigit():
            task_qs = task_qs.filter(assignee_id=int(owner_param))
        upcoming_follow_ups = [
            {
                'id': t.id,
                'title': t.title,
                'prospect_name': t.outreach_prospect.full_name if t.outreach_prospect_id else '',
                'assignee': t.assignee.username if t.assignee_id else 'Unassigned',
                'priority': t.priority,
                'status': t.status,
                'due_at': t.due_at.isoformat() if t.due_at else None,
                'is_overdue': t.is_overdue,
            }
            for t in task_qs.order_by('due_at', '-created_at')[:8]
        ]

        filter_campaigns = [
            {'id': c['id'], 'name': c['name']}
            for c in OutreachCampaign.objects.order_by('name').values('id', 'name')[:100]
        ]
        filter_owners = [
            {'id': u['id'], 'username': u['username']}
            for u in User.objects.filter(is_active=True, is_staff=True).order_by('username').values('id', 'username')[:100]
        ]

        return Response({
            'role': profile['role'],
            'role_label': profile['role_label'],
            'can_write': profile['outreach_can_write'],
            'allowed_sections': profile['allowed_outreach_sections'],
            'schema_ready': True,
            'filters': {
                'date_from': raw_from or None,
                'date_to': raw_to or None,
                'campaign': campaign_id or 'all',
                'owner': owner_param or 'all',
            },
            'filter_options': {
                'campaigns': filter_campaigns,
                'owners': filter_owners,
            },
            'metrics': {
                'total_prospects': total_prospects,
                'new_prospects': new_prospects,
                'first_outreach_sent': len(sent_prospect_ids),
                'replies_received': len(replied_ids),
                'waiting_for_response': len(waiting_ids),
                'needs_attention': len(attention_map),
                'qualified_prospects': qualified_prospects,
                'delivery_issues': delivery_issues_count,
                # Backward-compat summary keys
                'prospects': total_prospects,
                'campaigns': len(filter_campaigns),
                'sequences': sequences_count,
                'outbound_messages': outbound_total,
                'inbound_threads': len(replied_thread_prospect_ids),
                'bounced_messages': bounced_count,
                'outreach_tasks': len(upcoming_follow_ups),
                'suppressions': suppressions_count,
            },
            'definitions': METRIC_DEFINITIONS,
            'recent_activity': recent_activity,
            'upcoming_follow_ups': upcoming_follow_ups,
            'campaign_snapshot': campaign_snapshot,
            'records_needing_review': list(attention_map.values())[:10],
            'linked_crm': linked,
            'readiness': readiness,
            'server_time': now.isoformat(),
        })


class OutreachSectionView(APIView):
    """
    Permission-enforced foundation endpoint for each Outreach destination.
    Returns real record counts, empty/populated status, and masked readiness metadata.
    """

    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, section):
        clean_section = str(section or '').strip().lower()
        meta = OUTREACH_SECTIONS.get(clean_section)
        if not meta:
            return Response(
                {'detail': f"Unknown Outreach section '{clean_section}'."},
                status=status.HTTP_404_NOT_FOUND,
            )

        profile = get_user_crm_profile(request.user)
        schema_ready, counts = _safe_outreach_counts()
        linked = _linked_crm_counts(profile)
        readiness = _get_outreach_readiness()

        section_count_map = {
            'overview': counts['prospects'] + counts['campaigns'],
            'prospects': counts['prospects'],
            'campaigns': counts['campaigns'],
            'sequences': counts['sequences'],
            'inbox': counts['inbound_threads'],
            'outbox': counts['outbound_messages'],
            'tasks': counts['outreach_tasks'],
            'reports': counts['prospects'] + counts['outbound_messages'] + counts['suppressions'],
            'ai': 1 if readiness['ai_provider']['configured'] else 0,
            'settings': counts['suppressions'],
        }

        items = []
        if schema_ready:
            if clean_section == 'prospects':
                items = [
                    {
                        'id': p.id,
                        'title': p.full_name,
                        'subtitle': p.company_name or p.email_normalized,
                        'status': p.stage,
                        'meta': p.source,
                        'linked_lead_id': p.linked_lead_id,
                        'linked_client_id': p.linked_client_id,
                    }
                    for p in OutreachProspect.objects.order_by('-created_at')[:15]
                ]
            elif clean_section == 'campaigns':
                items = [
                    {
                        'id': c.id,
                        'title': c.name,
                        'subtitle': f"Cap: {c.daily_send_cap}/day · {c.timezone}",
                        'status': c.status,
                        'meta': 'Manual approval' if c.require_manual_approval else 'Auto',
                    }
                    for c in OutreachCampaign.objects.order_by('-created_at')[:15]
                ]
            elif clean_section == 'sequences':
                items = [
                    {
                        'id': s.id,
                        'title': s.name,
                        'subtitle': f"Stop on reply: {'Yes' if s.stop_on_reply else 'No'}",
                        'status': 'Active' if s.is_active else 'Inactive',
                        'meta': s.campaign_id or 'Standalone',
                    }
                    for s in OutreachSequence.objects.order_by('-created_at')[:15]
                ]
            elif clean_section == 'outbox':
                items = [
                    {
                        'id': m.id,
                        'title': m.subject,
                        'subtitle': m.recipient_email_normalized,
                        'status': m.delivery_status,
                        'meta': m.provider,
                    }
                    for m in OutreachEmailMessage.objects.filter(direction='outbound').order_by('-created_at')[:15]
                ]
            elif clean_section == 'inbox':
                items = [
                    {
                        'id': t.id,
                        'title': t.subject or '(No subject)',
                        'subtitle': f"{t.message_count} message(s)",
                        'status': 'Replied' if t.has_reply else 'Open',
                        'meta': t.provider,
                    }
                    for t in OutreachEmailThread.objects.filter(has_reply=True).order_by('-last_message_at')[:15]
                ]
            elif clean_section == 'tasks':
                items = [
                    {
                        'id': t.id,
                        'title': t.title,
                        'subtitle': t.priority,
                        'status': t.status,
                        'meta': t.due_at.isoformat() if t.due_at else 'No due date',
                    }
                    for t in CRMTask.objects.filter(outreach_prospect__isnull=False).order_by('-created_at')[:15]
                ]

        return Response({
            'section': clean_section,
            **meta,
            'role': profile['role'],
            'role_label': profile['role_label'],
            'can_write': profile['outreach_can_write'],
            'schema_ready': schema_ready,
            'record_count': section_count_map.get(clean_section, 0),
            'metrics': counts,
            'items': items,
            'linked_crm': linked,
            'readiness': readiness,
            'server_time': timezone.now().isoformat(),
        })

