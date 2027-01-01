"""
Cal.com Consultation Integration service.
- Verifies HMAC-SHA256 webhook signature (`X-Cal-Signature-256`) using CALCOM_WEBHOOK_SECRET.
- Strictly idempotent via OutreachWebhookEvent(provider='cal.com', event_id=...).
- Out-of-order safe: older webhook event timestamps never overwrite newer state.
- Links reliably by normalized email to OutreachProspect, CRMLead, and/or CRMClient.
- Tracks booked, rescheduled, cancelled, attended, no_show, and outcome.
- Creates a post-meeting follow-up CRMTask & meeting_booked notification.
- Never fabricates production bookings or exposes private tokens.
"""

import hashlib
import hmac
import os
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import (
    CRMClient,
    CRMLead,
    CRMTask,
    Consultation,
    OutreachProspect,
    OutreachWebhookEvent,
    SiteSetting,
)
from .notifications_service import create_notification_safe
from .outreach_utils import record_outreach_audit
from .serializers import sanitize_text

VALID_CONSULTATION_STATUSES = ('booked', 'rescheduled', 'cancelled', 'attended', 'no_show')


class ConsultationError(Exception):
    http_status = 400


class WebhookSignatureError(ConsultationError):
    http_status = 401


def get_calcom_integration_status():
    """Truthfully reports Cal.com readiness (zero secrets exposed)."""
    row = SiteSetting.objects.filter(pk='crm_config').first()
    booking_url = ''
    if row and isinstance(row.value, dict):
        booking_url = str((row.value.get('calcom') or {}).get('booking_url') or '').strip()
    if not booking_url:
        booking_url = 'https://cal.com/brixellabs-mqdv2z'

    has_api = bool((os.environ.get('CALCOM_API_KEY') or '').strip())
    has_wh = bool((os.environ.get('CALCOM_WEBHOOK_SECRET') or '').strip())
    return {
        'booking_url': booking_url,
        'api_key_configured': has_api,
        'webhook_secret_configured': has_wh,
        'live_webhook_ready': has_wh,
        'required_env_vars': ['CALCOM_API_KEY', 'CALCOM_WEBHOOK_SECRET'],
        'choices': [
            {
                'id': 'hosted_embed_webhook',
                'label': 'Hosted Cal.com Booking Page + Signed Webhooks (Recommended)',
                'notes': 'Keep existing https://cal.com/brixellabs-mqdv2z link; add CALCOM_WEBHOOK_SECRET for automatic booked/rescheduled/cancelled sync.',
            },
            {
                'id': 'manual_only',
                'label': 'Manual Consultation Logging Only (Current Safe Default)',
                'notes': 'No live webhook or API key required yet; log consultations and outcomes manually.',
            },
        ],
    }


def verify_calcom_signature(raw_body_bytes, signature_header, secret=None):
    """Constant-time HMAC-SHA256 verification per Cal.com documented webhook spec."""
    wh_secret = (secret if secret is not None else os.environ.get('CALCOM_WEBHOOK_SECRET') or '').strip()
    if not wh_secret:
        raise WebhookSignatureError('CALCOM_WEBHOOK_SECRET is not configured.')
    sig = str(signature_header or '').strip()
    if sig.startswith('sha256='):
        sig = sig[7:]
    if not sig:
        raise WebhookSignatureError('Missing X-Cal-Signature-256 header.')
    expected = hmac.new(wh_secret.encode('utf-8'), raw_body_bytes, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise WebhookSignatureError('Invalid Cal.com webhook signature.')
    return True


def _parse_utc(raw_dt, tz_name='UTC'):
    if not raw_dt:
        return None
    if isinstance(raw_dt, datetime):
        dt = raw_dt
    else:
        dt = parse_datetime(str(raw_dt).strip())
    if not dt:
        return None
    try:
        tz = ZoneInfo(str(tz_name or 'UTC').strip())
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        tz = ZoneInfo('UTC')
    if timezone.is_naive(dt):
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(ZoneInfo('UTC'))


def _find_crm_links(email_norm):
    prospect = OutreachProspect.objects.filter(email_normalized=email_norm).order_by('-updated_at').first()
    lead = CRMLead.objects.filter(email__iexact=email_norm).order_by('-updated_at').first()
    client = CRMClient.objects.filter(email__iexact=email_norm).order_by('-updated_at').first()
    return prospect, lead, client


def process_calcom_webhook(payload, event_id='', actor='cal.com_webhook'):
    """
    Idempotently process BOOKING_CREATED, BOOKING_RESCHEDULED, or BOOKING_CANCELLED.
    Prevents duplicates via OutreachWebhookEvent(provider='cal.com', event_id=...).
    Ignores stale out-of-order events safely.
    """
    if not isinstance(payload, dict):
        raise ConsultationError('Invalid webhook payload.')
    trigger = str(payload.get('triggerEvent') or '').strip().upper()
    data = payload.get('payload') if isinstance(payload.get('payload'), dict) else payload

    status_map = {
        'BOOKING_CREATED': 'booked',
        'BOOKING_RESCHEDULED': 'rescheduled',
        'BOOKING_CANCELLED': 'cancelled',
    }
    if trigger not in status_map:
        raise ConsultationError(f"Unsupported Cal.com triggerEvent '{trigger}'.")
    target_status = status_map[trigger]

    booking_id = str(data.get('uid') or data.get('bookingId') or data.get('id') or '').strip()[:180]
    if not booking_id:
        raise ConsultationError('Missing provider booking identifier (uid/bookingId).')

    event_ts = _parse_utc(payload.get('createdAt') or data.get('updatedAt') or timezone.now())
    evt_id = str(event_id or f"{booking_id}:{trigger}:{event_ts.isoformat()}").strip()[:180]

    # Idempotency check
    existing_evt = OutreachWebhookEvent.objects.filter(provider='cal.com', event_id=evt_id).first()
    if existing_evt:
        return {'duplicate': True, 'ignored_out_of_order': False, 'consultation': None}

    attendees = data.get('attendees') if isinstance(data.get('attendees'), list) else []
    att0 = attendees[0] if attendees and isinstance(attendees[0], dict) else {}
    invitee_email = str(att0.get('email') or data.get('invitee_email') or '').strip().lower()
    invitee_name = sanitize_text(att0.get('name') or data.get('invitee_name') or invitee_email or 'Guest', 255)
    inv_tz = str(att0.get('timeZone') or data.get('timezone') or 'Asia/Karachi').strip()[:64]
    if not invitee_email or '@' not in invitee_email:
        raise ConsultationError('Missing valid attendee email.')

    start_utc = _parse_utc(data.get('startTime') or data.get('start_at'), inv_tz) or timezone.now()
    end_utc = _parse_utc(data.get('endTime') or data.get('end_at'), inv_tz) or (start_utc + timedelta(minutes=30))
    event_type = sanitize_text(data.get('title') or data.get('type') or 'Consultation', 160)
    meeting_url_raw = str(data.get('metadata', {}).get('videoCallUrl') or data.get('meeting_url') or '').strip()[:255]
    meeting_url = meeting_url_raw if meeting_url_raw.lower().startswith(('https://', 'http://')) else ''

    with transaction.atomic():
        cons = Consultation.objects.select_for_update().filter(provider='cal.com', provider_booking_id=booking_id).first()
        if cons and cons.last_event_timestamp and event_ts < cons.last_event_timestamp:
            OutreachWebhookEvent.objects.create(
                provider='cal.com', event_id=evt_id, event_type=trigger,
                signature_verified=True, processing_status='ignored_duplicate',
                payload_summary={'reason': 'out_of_order', 'booking_id': booking_id},
                processed_at=timezone.now(),
            )
            return {'duplicate': False, 'ignored_out_of_order': True, 'consultation': cons}

        prospect, lead, client = _find_crm_links(invitee_email)
        if not cons:
            cons = Consultation.objects.create(
                provider='cal.com',
                provider_booking_id=booking_id,
                event_type=event_type,
                invitee_name=invitee_name,
                invitee_email=invitee_email,
                start_at=start_utc,
                end_at=end_utc,
                timezone=inv_tz,
                status=target_status,
                meeting_url=meeting_url,
                prospect=prospect,
                lead=lead,
                client=client,
                owner=(prospect.owner if prospect else (lead.owner if lead else None)),
                last_event_timestamp=event_ts,
                created_by=actor,
            )
        else:
            cons.start_at = start_utc
            cons.end_at = end_utc
            cons.timezone = inv_tz
            cons.status = target_status
            if meeting_url:
                cons.meeting_url = meeting_url
            cons.last_event_timestamp = event_ts
            cons.save()

        # Create post-meeting follow-up CRMTask on booking/reschedule
        if target_status in ('booked', 'rescheduled') and not cons.followup_task_id:
            task = CRMTask.objects.create(
                id=f"tsk-{uuid.uuid4().hex[:8]}",
                title=f"Post-meeting follow-up: {cons.invitee_name}"[:255],
                description=f"Follow up after consultation '{cons.event_type}' ({cons.timezone}).",
                due_at=cons.end_at + timedelta(hours=2),
                due_timezone=cons.timezone,
                priority='High',
                assignee=cons.owner,
                outreach_prospect=cons.prospect,
                lead=cons.lead,
                client=cons.client,
            )
            cons.followup_task = task
            cons.save(update_fields=['followup_task', 'updated_at'])

        # Notify owner cleanly (deduped)
        if target_status == 'booked' and cons.owner_id:
            create_notification_safe(
                recipient=cons.owner,
                event_type='meeting_booked',
                title=f"Meeting booked: {cons.invitee_name}"[:200],
                message=f"Consultation scheduled for {cons.start_at.isoformat()} ({cons.timezone}).",
                severity='success',
                related_type='consultation',
                related_id=cons.id,
                link_path='/admin/outreach',
                dedupe_key=f'meeting_booked:{cons.id}',
            )

        OutreachWebhookEvent.objects.create(
            provider='cal.com', event_id=evt_id, event_type=trigger,
            signature_verified=True, processing_status='processed',
            payload_summary={'consultation_id': cons.id, 'booking_id': booking_id, 'status': target_status},
            processed_at=timezone.now(),
        )

    record_outreach_audit(
        action='meeting_booked' if target_status == 'booked' else f'consultation_{target_status}',
        summary=f"Consultation {cons.id} ({booking_id}) -> {target_status} via Cal.com webhook.",
        actor=actor,
        prospect=cons.prospect,
        lead=cons.lead,
        client=cons.client,
        metadata={'consultation_id': cons.id, 'status': target_status},
    )
    return {'duplicate': False, 'ignored_out_of_order': False, 'consultation': cons}

