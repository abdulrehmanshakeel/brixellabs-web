"""
Unified Multichannel Timeline & Provider Adapter service.
Channels: Email, LinkedIn, WhatsApp, SMS, Calls.
- LinkedIn: manual reminders, validated https:// links, and notes ONLY (no scraping,
  auto-connect, or auto-message without explicitly approved official API).
- WhatsApp: official WhatsApp Business Platform required; enforces opt-in consent + template.
- SMS: approved provider required; enforces opt-in consent + opt-out/suppression.
- Calls: manual call logging enabled; telephony API disabled until provider connected.
- Honest not-configured status for every unconfigured provider.
- Mocks are injected ONLY in automated tests via `provider_adapter`.
"""

import os
from urllib.parse import urlparse

from django.utils import timezone

from .emails import get_email_integration_status
from .models import (
    CRMTask,
    OutreachChannelActivity,
    OutreachConsentRecord,
    OutreachEmailMessage,
)
from .outreach_utils import is_email_suppressed, record_outreach_audit
from .serializers import sanitize_text

VALID_CHANNELS = ('email', 'linkedin', 'whatsapp', 'sms', 'call')


class ChannelError(Exception):
    http_status = 400


class ChannelPolicyError(ChannelError):
    http_status = 403


class ChannelConflictError(ChannelError):
    http_status = 409


def get_channel_provider_status():
    """Truthfully reports live API vs manual readiness for all 5 channels (zero secrets)."""
    email_st = get_email_integration_status()
    sending_on = os.environ.get('OUTREACH_SENDING_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
    linkedin_api = bool(
        (os.environ.get('LINKEDIN_OFFICIAL_API_TOKEN') or '').strip()
        and os.environ.get('LINKEDIN_API_APPROVED', 'false').strip().lower() in ('true', '1', 'yes')
    )
    wa_api = bool(
        (os.environ.get('WHATSAPP_BUSINESS_API_TOKEN') or '').strip()
        and (os.environ.get('WHATSAPP_PHONE_NUMBER_ID') or '').strip()
    )
    sms_api = bool(
        (os.environ.get('SMS_PROVIDER_API_KEY') or '').strip()
        and (os.environ.get('SMS_SENDER_ID') or '').strip()
    )
    telephony_api = bool((os.environ.get('TELEPHONY_API_KEY') or '').strip())

    return {
        'email': {
            'channel': 'email',
            'label': 'Email',
            'manual_logging': True,
            'api_configured': bool(email_st.get('configured') and sending_on),
            'status': 'configured' if (email_st.get('configured') and sending_on) else 'not_configured',
            'policy': 'SMTP outgoing-only detected; Outreach live sending paused until approved.',
        },
        'linkedin': {
            'channel': 'linkedin',
            'label': 'LinkedIn',
            'manual_logging': True,
            'api_configured': linkedin_api,
            'status': 'configured' if linkedin_api else 'manual_only',
            'policy': 'Manual reminders, https:// links, and notes only. Scraping, auto-connect, and auto-message strictly forbidden without approved official API.',
        },
        'whatsapp': {
            'channel': 'whatsapp',
            'label': 'WhatsApp',
            'manual_logging': True,
            'api_configured': wa_api,
            'status': 'configured' if wa_api else 'not_configured',
            'policy': 'Official WhatsApp Business Platform required with explicit opt-in consent and approved message template.',
        },
        'sms': {
            'channel': 'sms',
            'label': 'SMS',
            'manual_logging': True,
            'api_configured': sms_api,
            'status': 'configured' if sms_api else 'not_configured',
            'policy': 'Approved SMS provider required with explicit opt-in and opt-out/suppression enforcement.',
        },
        'call': {
            'channel': 'call',
            'label': 'Calls',
            'manual_logging': True,
            'api_configured': telephony_api,
            'status': 'configured' if telephony_api else 'manual_only',
            'policy': 'Manual call logging enabled; automated telephony requires connected supported provider.',
        },
    }


def _validate_external_url(raw_url):
    val = str(raw_url or '').strip()
    if not val:
        return ''
    parsed = urlparse(val)
    if parsed.scheme.lower() not in ('https', 'http') or not parsed.netloc:
        raise ChannelError('External link must be a valid https:// or http:// URL.')
    return val[:255]


def _check_channel_consent(prospect, channel):
    """Returns (allowed, reason) honoring global suppression and OutreachConsentRecord."""
    if not prospect:
        return True, ''
    if is_email_suppressed(prospect.email_normalized):
        return False, 'opt_out'
    if prospect.stage == 'Unsubscribed':
        return False, 'opt_out'
    if channel in ('whatsapp', 'sms'):
        revoked = OutreachConsentRecord.objects.filter(
            prospect=prospect, consent_status__in=('withdrawn', 'denied'),
        ).exists()
        if revoked:
            return False, 'opt_out'
        # Require explicit granted consent record when sending via official API
        granted = OutreachConsentRecord.objects.filter(
            prospect=prospect, consent_status='granted',
        ).exists()
        if not granted:
            return False, 'no_consent'
    return True, ''


def log_channel_activity(data, actor='System', owner=None, prospect=None, provider_adapter=None):
    """
    Record manual multichannel activity or execute an official provider adapter send.
    Enforces LinkedIn anti-automation policy, WhatsApp opt-in + template rules,
    SMS opt-in/opt-out rules, and honest `not_configured` states.
    """
    channel = str(data.get('channel') or '').strip().lower()
    if channel not in VALID_CHANNELS:
        raise ChannelError(f"Unsupported channel '{channel}'.")
    mode = str(data.get('mode') or 'manual').strip().lower()
    if mode not in ('manual', 'api'):
        raise ChannelError("mode must be 'manual' or 'api'.")
    direction = str(data.get('direction') or 'outbound').strip().lower()
    if direction not in ('outbound', 'inbound', 'internal'):
        direction = 'outbound'
    summary = sanitize_text(data.get('summary') or '', 255)
    if not summary:
        raise ChannelError('Activity summary is required.')
    notes = sanitize_text(data.get('notes') or '', 2000)
    external_url = _validate_external_url(data.get('external_url') or '')
    template_name = sanitize_text(data.get('template_name') or '', 128)
    now = timezone.now()

    statuses = get_channel_provider_status()
    ch_status = statuses[channel]

    # Strict LinkedIn anti-scraping / anti-automation rule
    if channel == 'linkedin' and mode == 'api' and not ch_status['api_configured'] and provider_adapter is None:
        raise ChannelPolicyError(
            'LinkedIn automation (scraping, auto-connect, auto-message) is forbidden without an explicitly approved official LinkedIn API. Use manual reminders/links/notes.'
        )

    final_status = 'logged' if direction != 'internal' else 'reminder'
    provider_name = 'manual'
    provider_ref = ''

    if mode == 'api':
        allowed, reason = _check_channel_consent(prospect, channel)
        if not allowed:
            act = OutreachChannelActivity.objects.create(
                prospect=prospect, channel=channel, mode='api', direction=direction,
                status='blocked_opt_out' if reason == 'opt_out' else 'blocked_consent',
                owner=owner, summary=summary, notes=f"Blocked ({reason}). {notes}".strip(),
                external_url=external_url, template_name=template_name,
                provider='none', occurred_at=now, created_by=actor,
            )
            raise ChannelConflictError(f"Blocked by consent/opt-out policy ({reason}).")

        if channel == 'whatsapp' and not template_name:
            raise ChannelError('Official WhatsApp Business API sends require an approved template_name.')

        if provider_adapter is None and not ch_status['api_configured']:
            final_status = 'not_configured'
            provider_name = 'none'
            notes = f"[{ch_status['label']} official API not configured yet.] {notes}".strip()
        elif provider_adapter is not None:
            res = provider_adapter({
                'channel': channel, 'summary': summary, 'notes': notes,
                'template_name': template_name, 'prospect_id': prospect.id if prospect else None,
            })
            if res.get('ok'):
                final_status = 'sent'
                provider_name = str(res.get('provider') or f'{channel}_adapter')[:32]
                provider_ref = str(res.get('ref') or '')[:180]
            else:
                final_status = 'failed'
                provider_name = str(res.get('provider') or f'{channel}_adapter')[:32]

    act = OutreachChannelActivity.objects.create(
        prospect=prospect,
        channel=channel,
        mode=mode,
        direction=direction,
        status=final_status,
        owner=owner,
        summary=summary,
        notes=notes,
        external_url=external_url,
        template_name=template_name,
        provider=provider_name,
        provider_ref=provider_ref,
        occurred_at=now,
        created_by=actor,
    )
    record_outreach_audit(
        action='channel_activity_logged',
        summary=f"[{channel}/{final_status}] {summary[:80]} by {actor}.",
        actor=actor,
        prospect=prospect,
        metadata={'channel': channel, 'mode': mode, 'status': final_status, 'activity_id': act.id},
    )
    return act


def get_unified_timeline(prospect_id=None, channel_filter=None, limit=100):
    """Merge Email, LinkedIn, WhatsApp, SMS, Calls, and Outreach Tasks chronologically."""
    items = []
    ch = (channel_filter or '').strip().lower()
    if ch == 'all':
        ch = ''

    # 1. OutreachChannelActivity (LinkedIn, WhatsApp, SMS, Calls, manual email logs)
    act_qs = OutreachChannelActivity.objects.select_related('owner', 'prospect')
    if prospect_id:
        act_qs = act_qs.filter(prospect_id=prospect_id)
    if ch:
        act_qs = act_qs.filter(channel=ch)
    for a in act_qs.order_by('-occurred_at')[:limit]:
        items.append({
            'id': a.id,
            'source_model': 'channel_activity',
            'channel': a.channel,
            'mode': a.mode,
            'direction': a.direction,
            'status': a.status,
            'owner': a.owner.username if a.owner_id and a.owner else a.created_by,
            'prospect_name': a.prospect.full_name if a.prospect_id and a.prospect else None,
            'summary': a.summary,
            'notes': a.notes,
            'external_url': a.external_url,
            'template_name': a.template_name,
            'timestamp': a.occurred_at.isoformat(),
        })

    # 2. Email messages (OutreachEmailMessage)
    if not ch or ch == 'email':
        msg_qs = OutreachEmailMessage.objects.select_related('prospect')
        if prospect_id:
            msg_qs = msg_qs.filter(prospect_id=prospect_id)
        for m in msg_qs.order_by('-created_at')[:limit]:
            ts = m.received_at or m.sent_at or m.created_at
            items.append({
                'id': m.id,
                'source_model': 'email_message',
                'channel': 'email',
                'mode': 'api' if m.provider not in ('none', 'manual') else 'manual',
                'direction': m.direction,
                'status': m.delivery_status,
                'owner': m.created_by,
                'prospect_name': m.prospect.full_name if m.prospect_id and m.prospect else m.recipient_email_normalized,
                'summary': m.subject,
                'notes': (m.body_text or '')[:200],
                'external_url': '',
                'template_name': '',
                'timestamp': ts.isoformat(),
            })

    # 3. Manual reminder tasks linked to Outreach
    if not ch:
        task_qs = CRMTask.objects.filter(outreach_prospect__isnull=False).select_related('assignee', 'outreach_prospect')
        if prospect_id:
            task_qs = task_qs.filter(outreach_prospect_id=prospect_id)
        for t in task_qs.order_by('-created_at')[:limit]:
            items.append({
                'id': t.id,
                'source_model': 'crm_task',
                'channel': 'linkedin' if 'linkedin' in t.title.lower() else ('call' if 'call' in t.title.lower() else 'email'),
                'mode': 'manual',
                'direction': 'internal',
                'status': t.status.lower(),
                'owner': t.assignee.username if t.assignee_id and t.assignee else (t.created_by.username if t.created_by_id else 'System'),
                'prospect_name': t.outreach_prospect.full_name if t.outreach_prospect_id else None,
                'summary': t.title,
                'notes': t.description[:200],
                'external_url': '',
                'template_name': '',
                'timestamp': (t.due_at or t.created_at).isoformat(),
            })

    items.sort(key=lambda x: x['timestamp'], reverse=True)
    return items[:limit]
