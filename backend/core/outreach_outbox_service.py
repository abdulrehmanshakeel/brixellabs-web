"""
Safe Outreach Outbox service layer.
- Tabs: Drafts, Scheduled, Sending, Sent, Failed, Delivery Issues.
- Timezone-aware scheduling stored strictly in UTC (validated via zoneinfo).
- Atomic row-locking via select_for_update() (NO nullable joins for PostgreSQL).
- Idempotency guards prevent duplicate sends and duplicate scheduled-job execution.
- Cancellation race protection (409 when already sending/sent).
- Safe retry strictly limited to temporary failures under max_retries.
- NEVER retries hard bounces, suppressed recipients, invalid addresses, or spam complaints.
- Test mode routes ONLY to the configured test inbox (`OUTREACH_TEST_INBOX`).
- Real sends require explicit confirmation AND configured provider + kill-switch.
- Monotonic provider status reconciliation (out-of-order stale events ignored).
"""

import os
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import (
    OutreachCampaign,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequenceEnrollment,
    OutreachSequenceStep,
    OutreachSuppression,
)
from .outreach_inbox_utils import build_snippet, sanitize_email_text
from .outreach_stages import (
    DELIVERY_BLOCK_STAGES,
    record_first_approved_outreach,
    transition_prospect_stage,
)
from .outreach_utils import is_email_suppressed, normalize_email, record_outreach_audit

OUTBOX_TABS = {
    'drafts': ('draft',),
    'scheduled': ('scheduled',),
    'sending': ('queued', 'sending'),
    'sent': ('accepted', 'delivered', 'opened', 'replied'),
    'failed': ('failed', 'cancelled'),
    'delivery_issues': ('bounced', 'soft_bounced', 'complained', 'suppressed', 'not_configured'),
}

SENT_STATUSES = frozenset(OUTBOX_TABS['sent'])
IN_FLIGHT_OR_SENT = frozenset(OUTBOX_TABS['sending'] + OUTBOX_TABS['sent'])
NON_RETRYABLE_FAILURE_TYPES = frozenset({'hard_bounce', 'suppressed', 'invalid_address', 'permanent'})

# Monotonic rank so stale out-of-order provider events never downgrade status
STATUS_RANK = {
    'draft': 0,
    'scheduled': 1,
    'cancelled': 2,
    'queued': 3,
    'sending': 4,
    'failed': 5,
    'not_configured': 5,
    'suppressed': 6,
    'accepted': 10,
    'delivered': 20,
    'soft_bounced': 25,
    'opened': 30,
    'replied': 40,
    'bounced': 50,
    'complained': 60,
}


class OutboxError(Exception):
    http_status = 400


class OutboxConflictError(OutboxError):
    http_status = 409


class OutboxUnavailableError(OutboxError):
    http_status = 503


def get_test_inbox_address():
    """Returns configured test inbox email from env var (or '' if unset)."""
    return (os.environ.get('OUTREACH_TEST_INBOX') or '').strip().lower()


def is_live_sending_enabled():
    return os.environ.get('OUTREACH_SENDING_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')


def parse_schedule_datetime(raw_value, tz_name=None):
    """
    Parse an ISO datetime string in the caller's timezone and convert to UTC.
    Raises OutboxError if missing, malformed, unknown timezone, or in the past.
    """
    tz_str = str(tz_name or getattr(settings, 'TIME_ZONE', 'Asia/Karachi')).strip()
    try:
        tz = ZoneInfo(tz_str)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        raise OutboxError(f"Invalid timezone '{tz_str}'. Use a valid IANA timezone (e.g. Asia/Karachi, UTC).")

    if not raw_value:
        raise OutboxError('scheduled_for datetime is required.')
    if isinstance(raw_value, datetime):
        dt = raw_value
    else:
        dt = parse_datetime(str(raw_value).strip())
    if not dt:
        raise OutboxError('Invalid scheduled_for format. Use ISO-8601 datetime.')

    if timezone.is_naive(dt):
        dt = dt.replace(tzinfo=tz)
    dt_utc = dt.astimezone(ZoneInfo('UTC'))
    if dt_utc <= timezone.now():
        raise OutboxError('scheduled_for must be in the future.')
    return dt_utc, tz_str


def _append_attempt(msg, entry):
    attempts = list(msg.send_attempts or [])
    attempts.append({**entry, 'timestamp': timezone.now().isoformat()})
    msg.send_attempts = attempts[-25:]


def create_draft_message(data, actor='System'):
    """Create an outbound OutreachEmailMessage in status='draft' safely."""
    raw_recipient = data.get('recipient_email') or ''
    if '\r' in str(raw_recipient) or '\n' in str(raw_recipient):
        raise OutboxError('Invalid newline characters in recipient email.')
    try:
        recipient_email = normalize_email(raw_recipient)
    except Exception:
        raise OutboxError('A valid recipient_email is required.')

    subject = sanitize_email_text(data.get('subject') or '', max_chars=255).replace('\n', ' ')
    if not subject:
        raise OutboxError('Subject is required.')
    body_text = sanitize_email_text(data.get('body_text') or '')
    if not body_text:
        raise OutboxError('Message body is required.')

    sender_email = str(data.get('sender_email') or os.environ.get('DEFAULT_FROM_EMAIL') or 'brixellabs@gmail.com').strip().lower()
    sender_name = sanitize_email_text(data.get('sender_name') or actor, max_chars=128).replace('\n', ' ')

    prospect = None
    if data.get('prospect_id'):
        prospect = OutreachProspect.objects.filter(pk=data['prospect_id']).first()
        if not prospect:
            raise OutboxError('Prospect not found.')
    else:
        prospect = OutreachProspect.objects.filter(email_normalized=recipient_email).first()

    campaign = OutreachCampaign.objects.filter(pk=data['campaign_id']).first() if data.get('campaign_id') else None
    enrollment = OutreachSequenceEnrollment.objects.filter(pk=data['enrollment_id']).first() if data.get('enrollment_id') else None
    step = OutreachSequenceStep.objects.filter(pk=data['step_id']).first() if data.get('step_id') else None

    idem_key = str(data.get('idempotency_key') or '').strip()[:180] or None
    if idem_key:
        existing = OutreachEmailMessage.objects.filter(idempotency_key=idem_key).first()
        if existing:
            return existing, False

    with transaction.atomic():
        thread = None
        if prospect:
            thread = OutreachEmailThread.objects.filter(prospect=prospect, subject=subject).order_by('-created_at').first()
        if not thread:
            thread = OutreachEmailThread.objects.create(
                provider='none',
                subject=subject,
                snippet=build_snippet(body_text),
                primary_sender_email=recipient_email,
                primary_sender_name=prospect.full_name if prospect else '',
                prospect=prospect,
                is_unread=False,
                resolution_status='linked' if prospect else 'unmatched',
                message_count=0,
                has_reply=False,
            )

        try:
            msg = OutreachEmailMessage.objects.create(
                thread=thread,
                prospect=prospect,
                campaign=campaign,
                enrollment=enrollment,
                step=step,
                direction='outbound',
                message_kind='email',
                sender_email=sender_email,
                sender_name=sender_name,
                recipient_email=recipient_email,
                original_recipient_email=recipient_email,
                subject=subject,
                body_text=body_text,
                provider='none',
                delivery_status='draft',
                failure_type='none',
                test_mode=bool(data.get('test_mode', False)),
                idempotency_key=idem_key,
                created_by=actor,
            )
        except IntegrityError:
            if idem_key:
                existing = OutreachEmailMessage.objects.filter(idempotency_key=idem_key).first()
                if existing:
                    return existing, False
            raise

        thread.message_count = thread.messages.count()
        thread.save(update_fields=['message_count', 'updated_at'])

    record_outreach_audit(
        action='outbox_draft_created',
        summary=f"Draft '{subject[:60]}' created for {recipient_email} by {actor}.",
        actor=actor,
        prospect=prospect,
        campaign=campaign,
        metadata={'message_id': msg.id, 'test_mode': msg.test_mode},
    )
    return msg, True


def update_draft_message(msg_id, data, actor='System'):
    """Edit an outbound message ONLY while in draft or scheduled state."""
    with transaction.atomic():
        msg = OutreachEmailMessage.objects.select_for_update().filter(pk=msg_id, direction='outbound').first()
        if not msg:
            raise OutboxError('Outbox message not found.')
        if msg.delivery_status not in ('draft', 'scheduled'):
            raise OutboxConflictError(f"Cannot edit message in status '{msg.delivery_status}'. Only drafts/scheduled messages can be edited.")

        if 'recipient_email' in data:
            raw_r = data['recipient_email']
            if '\r' in str(raw_r) or '\n' in str(raw_r):
                raise OutboxError('Invalid newline characters in recipient email.')
            try:
                norm_r = normalize_email(raw_r)
            except Exception:
                raise OutboxError('Invalid recipient email address.')
            msg.recipient_email = norm_r
            msg.original_recipient_email = norm_r
        if 'subject' in data:
            subj = sanitize_email_text(data['subject'] or '', max_chars=255).replace('\n', ' ')
            if not subj:
                raise OutboxError('Subject cannot be empty.')
            msg.subject = subj
        if 'body_text' in data:
            body = sanitize_email_text(data['body_text'] or '')
            if not body:
                raise OutboxError('Message body cannot be empty.')
            msg.body_text = body
        if 'sender_email' in data and data['sender_email']:
            msg.sender_email = str(data['sender_email']).strip().lower()[:255]
        if 'sender_name' in data:
            msg.sender_name = sanitize_email_text(data['sender_name'] or '', max_chars=128).replace('\n', ' ')
        if 'test_mode' in data:
            msg.test_mode = bool(data['test_mode'])

        msg.save()
    return msg


def schedule_outbox_message(msg_id, raw_scheduled_for, tz_name=None, actor='System'):
    """Schedule or reschedule a draft/scheduled message safely in UTC."""
    scheduled_utc, tz_str = parse_schedule_datetime(raw_scheduled_for, tz_name=tz_name)
    blocked_err = None
    with transaction.atomic():
        msg = OutreachEmailMessage.objects.select_for_update().filter(pk=msg_id, direction='outbound').first()
        if not msg:
            raise OutboxError('Outbox message not found.')
        if msg.delivery_status in IN_FLIGHT_OR_SENT:
            raise OutboxConflictError(f"Cannot schedule/reschedule message in status '{msg.delivery_status}'.")
        if msg.delivery_status in ('cancelled', 'bounced', 'complained', 'suppressed'):
            raise OutboxConflictError(f"Cannot schedule message in terminal/blocked status '{msg.delivery_status}'.")

        target_email = msg.original_recipient_email or msg.recipient_email_normalized
        if not msg.test_mode and is_email_suppressed(target_email):
            msg.delivery_status = 'suppressed'
            msg.failure_type = 'suppressed'
            msg.status_evidence = 'Blocked by global suppression list during scheduling.'
            msg.save()
            blocked_err = 'Recipient is on the global suppression / Do-Not-Contact list.'
        else:
            prev = msg.delivery_status
            msg.delivery_status = 'scheduled'
            msg.scheduled_for = scheduled_utc
            msg.schedule_timezone = tz_str
            msg.failure_type = 'none'
            msg.error_message = ''
            msg.save()

    if blocked_err:
        raise OutboxConflictError(blocked_err)

    record_outreach_audit(
        action='outbox_message_scheduled',
        summary=f"Message {msg.id} ({prev} -> scheduled) for {scheduled_utc.isoformat()} ({tz_str}) by {actor}.",
        actor=actor,
        prospect=msg.prospect,
        campaign=msg.campaign,
        metadata={'message_id': msg.id, 'scheduled_for': scheduled_utc.isoformat(), 'timezone': tz_str},
    )
    return msg


def cancel_outbox_message(msg_id, actor='System', reason=''):
    """Atomically cancel a draft or scheduled message BEFORE send (409 race protection)."""
    with transaction.atomic():
        msg = OutreachEmailMessage.objects.select_for_update().filter(pk=msg_id, direction='outbound').first()
        if not msg:
            raise OutboxError('Outbox message not found.')
        if msg.delivery_status in IN_FLIGHT_OR_SENT:
            raise OutboxConflictError(
                f"Cannot cancel message — it is already '{msg.delivery_status}' (send started or completed)."
            )
        if msg.delivery_status == 'cancelled':
            return msg, False

        msg.delivery_status = 'cancelled'
        msg.cancelled_by = str(actor or 'System')[:128]
        msg.cancelled_at = timezone.now()
        msg.status_evidence = str(reason or 'Cancelled before send.')[:255]
        _append_attempt(msg, {'outcome': 'cancelled', 'actor': actor, 'reason': msg.status_evidence})
        msg.save()

    record_outreach_audit(
        action='outbox_message_cancelled',
        summary=f"Message {msg.id} cancelled before send by {actor}.",
        actor=actor,
        prospect=msg.prospect,
        campaign=msg.campaign,
        metadata={'message_id': msg.id, 'reason': msg.status_evidence},
    )
    return msg, True


def send_outbox_message(
    msg_id,
    actor='System',
    confirm_real_send=False,
    test_mode=None,
    idempotency_key=None,
    sender_adapter=None,
):
    """
    Execute an approved single send with strict safety, idempotency, test-mode routing,
    suppression checks, and truthful provider error handling.
    `sender_adapter` is an injectable callable `(payload_dict) -> dict` used in tests/sandbox;
    real live sending remains disabled unless OUTREACH_SENDING_ENABLED=true and a provider is connected.
    """
    blocked_err = None
    with transaction.atomic():
        msg = OutreachEmailMessage.objects.select_for_update().filter(pk=msg_id, direction='outbound').first()
        if not msg:
            raise OutboxError('Outbox message not found.')

        # 1. Idempotency: never double-send an already in-flight or accepted/delivered message
        if msg.delivery_status in IN_FLIGHT_OR_SENT:
            return {'message': msg, 'duplicate': True, 'sent_live': False, 'detail': f"Already '{msg.delivery_status}' — duplicate send prevented."}

        if msg.delivery_status == 'cancelled':
            raise OutboxConflictError('Message was cancelled and cannot be sent.')

        if idempotency_key:
            clean_key = str(idempotency_key).strip()[:180]
            dup = OutreachEmailMessage.objects.filter(idempotency_key=clean_key).exclude(pk=msg.id).first()
            if dup and dup.delivery_status in IN_FLIGHT_OR_SENT:
                return {'message': dup, 'duplicate': True, 'sent_live': False, 'detail': 'Duplicate idempotency_key prevented double-send.'}
            if not msg.idempotency_key:
                msg.idempotency_key = clean_key

        use_test_mode = bool(msg.test_mode if test_mode is None else test_mode)
        intended_recipient = msg.original_recipient_email or msg.recipient_email_normalized

        # 2. Check hard-bounce / invalid / suppression blocks (NEVER send to blocked live recipients)
        if not use_test_mode:
            if msg.failure_type in NON_RETRYABLE_FAILURE_TYPES or msg.delivery_status in ('bounced', 'complained', 'suppressed'):
                raise OutboxConflictError(
                    f"Send permanently blocked ({msg.delivery_status}/{msg.failure_type}). Never send to hard-bounced or suppressed addresses."
                )
            if is_email_suppressed(intended_recipient):
                msg.delivery_status = 'suppressed'
                msg.failure_type = 'suppressed'
                msg.status_evidence = 'Blocked by global Outreach suppression list.'
                _append_attempt(msg, {'outcome': 'suppressed', 'mode': 'live', 'actor': actor})
                msg.save()
                blocked_err = 'Recipient is suppressed / Do-Not-Contact. Send blocked.'
            elif msg.prospect_id:
                prospect = OutreachProspect.objects.select_for_update().get(pk=msg.prospect_id)
                if prospect.delivery_blocked or prospect.stage in DELIVERY_BLOCK_STAGES:
                    msg.delivery_status = 'suppressed'
                    msg.failure_type = 'suppressed'
                    msg.status_evidence = f'Blocked by prospect delivery block ({prospect.stage}).'
                    _append_attempt(msg, {'outcome': 'blocked_prospect', 'stage': prospect.stage, 'actor': actor})
                    msg.save()
                    blocked_err = f"Prospect delivery is blocked ({prospect.stage})."

            if not blocked_err and msg.campaign_id:
                from .models import OutreachCampaign
                camp = OutreachCampaign.objects.select_for_update().filter(pk=msg.campaign_id).first()
                if camp and (camp.kill_switch_active or camp.status in ('Paused', 'Stopped', 'Archived')):
                    reason = 'Campaign kill switch is ACTIVE' if camp.kill_switch_active else f"Campaign is '{camp.status}'"
                    msg.delivery_status = 'suppressed'
                    msg.failure_type = 'suppressed'
                    msg.status_evidence = f'Send blocked at dispatch: {reason}.'
                    _append_attempt(msg, {'outcome': 'blocked_campaign', 'reason': reason, 'actor': actor})
                    msg.save()
                    blocked_err = f'{reason}. Live send halted at dispatch time.'

            if not blocked_err:
                # 3. Require explicit confirmation before any real send
                if not confirm_real_send:
                    raise OutboxError('Explicit confirmation (`confirm_real_send=true`) is required before sending to a real recipient.')
                routed_to = intended_recipient
                send_subject = msg.subject
        else:
            # Test mode routes STRICTLY to configured test inbox
            test_inbox = get_test_inbox_address()
            if not test_inbox:
                raise OutboxError('Test mode requires OUTREACH_TEST_INBOX to be configured in environment variables.')
            routed_to = test_inbox
            send_subject = msg.subject if msg.subject.startswith('[TEST]') else f"[TEST] {msg.subject}"

        if not blocked_err:
            # 4. Require approved provider adapter OR enabled live provider
            if sender_adapter is None and not is_live_sending_enabled():
                msg.delivery_status = 'not_configured'
                msg.failure_type = 'not_configured'
                msg.test_mode = use_test_mode
                msg.status_evidence = 'No live email provider connected and OUTREACH_SENDING_ENABLED is OFF. Message was NOT sent.'
                _append_attempt(msg, {'outcome': 'not_configured', 'mode': 'test' if use_test_mode else 'live', 'actor': actor, 'routed_to': routed_to})
                msg.save()
                return {
                    'message': msg,
                    'duplicate': False,
                    'sent_live': False,
                    'detail': msg.status_evidence,
                }

            # Claim row as 'sending' atomically before invoking adapter
            msg.delivery_status = 'sending'
            msg.test_mode = use_test_mode
            msg.original_recipient_email = intended_recipient
            msg.approved_by = str(actor or 'System')[:128]
            msg.approved_at = timezone.now()
            msg.save()

    if blocked_err:
        raise OutboxConflictError(blocked_err)

    # 5. Invoke provider adapter outside DB lock (prevents holding row lock over network!)
    payload = {
        'message_id': msg.id,
        'from_email': msg.sender_email,
        'from_name': msg.sender_name,
        'to_email': routed_to,
        'subject': send_subject,
        'body_text': msg.body_text,
        'test_mode': use_test_mode,
        'idempotency_key': msg.idempotency_key or msg.id,
    }
    try:
        result = sender_adapter(payload) if sender_adapter else {
            'ok': False,
            'error': 'No live email provider integration is active yet.',
            'failure_type': 'not_configured',
        }
    except Exception as exc:
        result = {'ok': False, 'error': str(exc)[:400], 'failure_type': 'temporary'}

    # 6. Persist truthful outcome atomically
    with transaction.atomic():
        msg = OutreachEmailMessage.objects.select_for_update().get(pk=msg.id)
        if result.get('ok'):
            prov = str(result.get('provider') or ('sandbox_test' if use_test_mode else 'provider'))[:32]
            prov_id = str(result.get('provider_message_id') or '').strip()[:255]
            msg.provider = prov
            if prov_id:
                msg.provider_message_id = prov_id
            msg.delivery_status = 'accepted'
            msg.failure_type = 'none'
            msg.error_message = ''
            msg.sent_at = timezone.now()
            msg.provider_status_raw = str(result.get('raw_status') or 'accepted')[:128]
            msg.status_evidence = (
                f"Test email accepted by {prov} and routed to {routed_to} (not sent to real prospect)."
                if use_test_mode
                else f"Accepted by {prov} (ID: {prov_id or 'none'}). Delivery confirmation awaits provider webhook."
            )
            _append_attempt(msg, {'outcome': 'accepted', 'mode': 'test' if use_test_mode else 'live', 'provider': prov, 'routed_to': routed_to, 'actor': actor})
            msg.save()
        else:
            ft = str(result.get('failure_type') or 'temporary')
            err = str(result.get('error') or 'Provider rejected message.')[:500]
            if ft == 'not_configured':
                msg.delivery_status = 'not_configured'
                msg.failure_type = 'not_configured'
            elif ft == 'hard_bounce':
                msg.delivery_status = 'bounced'
                msg.failure_type = 'hard_bounce'
            elif ft == 'invalid_address':
                msg.delivery_status = 'bounced'
                msg.failure_type = 'invalid_address'
            else:
                msg.delivery_status = 'failed'
                msg.failure_type = ft if ft in ('temporary', 'permanent') else 'temporary'
            msg.error_message = err
            msg.provider_status_raw = str(result.get('raw_status') or ft)[:128]
            msg.status_evidence = f"{msg.failure_type}: {err[:180]}"
            _append_attempt(msg, {'outcome': msg.delivery_status, 'failure_type': msg.failure_type, 'error': err[:200], 'actor': actor})
            msg.save()

    # Stage side effects (ONLY for live sends, never test mode!)
    if not use_test_mode and msg.prospect_id:
        if result.get('ok'):
            try:
                record_first_approved_outreach(
                    prospect_id=msg.prospect_id,
                    actor=actor,
                    reason=f'First approved outreach accepted ({msg.id}).',
                    metadata={'message_id': msg.id},
                )
            except Exception:
                pass
        elif msg.failure_type in ('hard_bounce', 'invalid_address'):
            transition_prospect_stage(
                prospect_id=msg.prospect_id,
                to_stage='Bounced' if msg.failure_type == 'hard_bounce' else 'Invalid Address',
                actor=actor,
                reason=msg.error_message[:200] or 'Outbound hard bounce',
                source='outbox_bounce',
                metadata={'message_id': msg.id},
                allow_same_stage=True,
            )

    record_outreach_audit(
        action='outbox_send_result',
        summary=f"Message {msg.id} -> {msg.delivery_status} ({'TEST' if use_test_mode else 'LIVE'}) by {actor}.",
        actor=actor,
        prospect=msg.prospect,
        campaign=msg.campaign,
        metadata={'message_id': msg.id, 'status': msg.delivery_status, 'failure_type': msg.failure_type, 'test_mode': use_test_mode},
    )
    return {
        'message': msg,
        'duplicate': False,
        'sent_live': bool(result.get('ok') and not use_test_mode),
        'detail': msg.status_evidence,
    }


def retry_outbox_message(msg_id, actor='System', sender_adapter=None, test_mode=None):
    """
    Safe retry strictly limited to TEMPORARY failures under max_retries.
    NEVER retries hard bounces, suppressed recipients, invalid addresses, or spam complaints.
    """
    blocked_err = None
    with transaction.atomic():
        msg = OutreachEmailMessage.objects.select_for_update().filter(pk=msg_id, direction='outbound').first()
        if not msg:
            raise OutboxError('Outbox message not found.')

        if msg.delivery_status in ('bounced', 'complained', 'suppressed'):
            raise OutboxConflictError(
                f"Unsafe retry blocked: status is '{msg.delivery_status}'. Never retry hard bounces, complaints, or suppressed recipients."
            )
        if msg.failure_type in NON_RETRYABLE_FAILURE_TYPES:
            raise OutboxConflictError(
                f"Unsafe retry blocked: failure type '{msg.failure_type}' is permanent/non-retryable."
            )
        if msg.delivery_status not in ('failed', 'soft_bounced') or msg.failure_type != 'temporary':
            raise OutboxConflictError(
                f"Retry allowed only for temporary failures (current: {msg.delivery_status} / {msg.failure_type})."
            )
        if msg.retry_count >= msg.max_retries:
            raise OutboxConflictError(f"Retry limit reached ({msg.retry_count}/{msg.max_retries}).")

        intended_recipient = msg.original_recipient_email or msg.recipient_email_normalized
        if not (msg.test_mode if test_mode is None else test_mode) and is_email_suppressed(intended_recipient):
            msg.delivery_status = 'suppressed'
            msg.failure_type = 'suppressed'
            msg.status_evidence = 'Recipient suppressed before retry — blocked.'
            msg.save()
            blocked_err = 'Recipient is now suppressed — retry blocked.'
        else:
            msg.retry_count += 1
            msg.save(update_fields=['retry_count'])

    if blocked_err:
        raise OutboxConflictError(blocked_err)

    return send_outbox_message(
        msg_id=msg_id,
        actor=actor,
        confirm_real_send=True,
        test_mode=test_mode,
        sender_adapter=sender_adapter,
    )


def reconcile_provider_status(msg_id, new_status, raw_status='', provider_message_id='', actor='Webhook'):
    """
    Monotonically reconcile a provider-reported delivery status.
    Out-of-order stale events (e.g. 'accepted' arriving after 'delivered') are ignored safely.
    Hard bounces & spam complaints trigger immediate delivery blocks / suppression.
    """
    allowed = ('accepted', 'delivered', 'opened', 'replied', 'soft_bounced', 'bounced', 'complained')
    clean = str(new_status or '').strip().lower()
    if clean not in allowed:
        raise OutboxError(f"Invalid provider status '{new_status}'. Allowed: {', '.join(allowed)}.")

    with transaction.atomic():
        msg = OutreachEmailMessage.objects.select_for_update().filter(pk=msg_id, direction='outbound').first()
        if not msg:
            raise OutboxError('Outbox message not found.')

        curr_rank = STATUS_RANK.get(msg.delivery_status, 0)
        new_rank = STATUS_RANK.get(clean, 0)
        now = timezone.now()
        msg.last_reconciled_at = now
        if provider_message_id and not msg.provider_message_id:
            msg.provider_message_id = str(provider_message_id).strip()[:255]
        if raw_status:
            msg.provider_status_raw = str(raw_status).strip()[:128]

        if new_rank < curr_rank:
            msg.save(update_fields=['last_reconciled_at', 'provider_message_id', 'provider_status_raw'])
            return {'message': msg, 'updated': False, 'reason': f"Ignored stale event '{clean}' (current is '{msg.delivery_status}')."}

        prev = msg.delivery_status
        msg.delivery_status = clean
        if clean == 'bounced':
            msg.failure_type = 'hard_bounce'
        elif clean == 'soft_bounced':
            msg.failure_type = 'temporary'
        elif clean == 'complained':
            msg.failure_type = 'suppressed'
        msg.status_evidence = f"Provider reported '{raw_status or clean}' at {now.isoformat()}."
        msg.save()

    if clean == 'bounced' and msg.prospect_id and not msg.test_mode:
        transition_prospect_stage(
            prospect_id=msg.prospect_id,
            to_stage='Bounced',
            actor=actor,
            reason=f'Provider hard bounce reconciled ({msg.id}).',
            source='provider_reconcile',
            metadata={'message_id': msg.id},
            allow_same_stage=True,
        )
    elif clean == 'complained' and not msg.test_mode:
        target = msg.original_recipient_email or msg.recipient_email_normalized
        OutreachSuppression.objects.update_or_create(
            email_normalized=target,
            defaults={
                'reason': 'spam_complaint',
                'source': 'provider_reconcile',
                'is_active': True,
                'prospect': msg.prospect,
                'notes': f'Auto-suppressed from spam complaint on {msg.id}.',
                'created_by': actor,
            },
        )
        if msg.prospect_id:
            transition_prospect_stage(
                prospect_id=msg.prospect_id,
                to_stage='Unsubscribed',
                actor=actor,
                reason=f'Spam complaint reconciled ({msg.id}).',
                source='provider_reconcile',
                metadata={'message_id': msg.id},
                allow_same_stage=True,
            )

    record_outreach_audit(
        action='outbox_status_reconciled',
        summary=f"Message {msg.id} reconciled {prev} -> {clean} by {actor}.",
        actor=actor,
        prospect=msg.prospect,
        campaign=msg.campaign,
        metadata={'message_id': msg.id, 'from': prev, 'to': clean, 'raw_status': raw_status},
    )
    return {'message': msg, 'updated': True, 'reason': msg.status_evidence}


def process_due_scheduled_messages(actor='Scheduler', sender_adapter=None, limit=25):
    """
    Idempotent due-job runner. Duplicate concurrent invocations safely claim each
    due message once via select_for_update() status checks.
    """
    now = timezone.now()
    due_ids = list(
        OutreachEmailMessage.objects.filter(
            direction='outbound',
            delivery_status='scheduled',
            scheduled_for__lte=now,
        )
        .order_by('scheduled_for')
        .values_list('id', flat=True)[:limit]
    )
    processed = 0
    skipped = 0
    errors = []
    for mid in due_ids:
        try:
            res = send_outbox_message(
                msg_id=mid,
                actor=actor,
                confirm_real_send=True,
                sender_adapter=sender_adapter,
            )
            if res['duplicate']:
                skipped += 1
            else:
                processed += 1
        except OutboxError as exc:
            errors.append({'message_id': mid, 'error': str(exc)})
            skipped += 1
    return {'due_found': len(due_ids), 'processed': processed, 'skipped': skipped, 'errors': errors}
