"""
Read-only Outreach Foundation API views.
- Strictly enforces server-side RBAC via HasOutreachSectionAccess.
- Never exposes API keys, passwords, or secrets.
- Safely handles environments where migration 0014 has not yet been applied
  (e.g., staging/prod preview) without crashing existing CRM endpoints.
"""

import os

from django.conf import settings
from django.db import OperationalError, ProgrammingError
from django.utils import timezone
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
    """Read-only Outreach overview backed strictly by real database records."""

    outreach_section = 'overview'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        profile = get_user_crm_profile(request.user)
        schema_ready, outreach_counts = _safe_outreach_counts()
        linked = _linked_crm_counts(profile)
        readiness = _get_outreach_readiness()

        return Response({
            'role': profile['role'],
            'role_label': profile['role_label'],
            'can_write': profile['outreach_can_write'],
            'allowed_sections': profile['allowed_outreach_sections'],
            'schema_ready': schema_ready,
            'metrics': outreach_counts,
            'linked_crm': linked,
            'readiness': readiness,
            'server_time': timezone.now().isoformat(),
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
