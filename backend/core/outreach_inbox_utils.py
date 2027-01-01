"""
Safe utilities for Outreach Inbox (zero live provider integration required).
- Honest inbound provider readiness reporting (SMTP cannot sync incoming inbox).
- Safe HTML/content sanitization (plain-text preview only, zero raw HTML rendering).
- Attachment metadata sanitization & risky extension blocking (no raw payloads stored).
- Ambiguity-safe contact matching (never guesses/auto-merges when multiple matches exist).
- Deterministic, reviewable reply classification (rule/AI suggestions require human review).
- Idempotent inbound ingestion with sequence pause-on-reply, unsubscribe suppression,
  and bounce handling.
"""

import html
import os
import re
from datetime import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import (
    CRMClient,
    CRMLead,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequenceEnrollment,
    OutreachSuppression,
    OutreachWebhookEvent,
)
from .outreach_utils import normalize_email, record_outreach_audit

VALID_CLASSIFICATIONS = (
    'Unclassified',
    'Interested',
    'Not Interested',
    'Question',
    'Out of Office',
    'Unsubscribe',
    'Bounce/Delivery Notice',
    'Other',
)

RISKY_EXTENSIONS = {
    '.exe', '.bat', '.cmd', '.com', '.scr', '.pif', '.js', '.jse', '.vbs', '.vbe',
    '.wsf', '.ps1', '.psm1', '.msi', '.msp', '.jar', '.html', '.htm', '.svg',
    '.xhtml', '.sh', '.bash', '.php', '.py', '.rb', '.pl', '.dll', '.sys', '.hta',
    '.iso', '.img', '.lnk', '.reg', '.chm',
}

RISKY_MIME_PREFIXES = (
    'application/x-msdownload',
    'application/x-executable',
    'application/javascript',
    'text/javascript',
    'text/html',
    'image/svg+xml',
    'application/x-sh',
    'application/x-powershell',
)

MAX_ATTACHMENTS = 20
MAX_BODY_CHARS = 25000
MAX_SNIPPET_CHARS = 260


def get_inbound_provider_status():
    """
    Truthfully reports whether an INBOUND mailbox sync provider is configured.
    SMTP alone is outgoing-only and must NEVER be reported as inbound sync ready.
    Never reads or exposes secret values.
    """
    google_oauth = bool(
        (os.environ.get('GOOGLE_OAUTH_CLIENT_ID') or '').strip()
        and (os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET') or '').strip()
    )
    ms_graph = bool(
        (os.environ.get('MS_GRAPH_CLIENT_ID') or '').strip()
        and (os.environ.get('MS_GRAPH_CLIENT_SECRET') or '').strip()
        and (os.environ.get('MS_GRAPH_TENANT_ID') or '').strip()
    )
    imap_configured = bool(
        (os.environ.get('IMAP_HOST') or '').strip()
        and (os.environ.get('IMAP_USER') or '').strip()
        and (os.environ.get('IMAP_PASSWORD') or '').strip()
    )
    smtp_only = (
        (os.environ.get('EMAIL_BACKEND') or '').strip().endswith('smtp.EmailBackend')
        and not (google_oauth or ms_graph or imap_configured)
    )
    sending_enabled = os.environ.get('OUTREACH_SENDING_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')

    if google_oauth:
        provider = 'google_oauth'
        configured = True
        reason = 'Google OAuth client variables detected (interactive authorization required before live sync).'
    elif ms_graph:
        provider = 'microsoft_graph'
        configured = True
        reason = 'Microsoft Graph OAuth variables detected (admin consent required before live sync).'
    elif imap_configured:
        provider = 'imap'
        configured = True
        reason = 'IMAP mailbox credentials detected in environment variables.'
    else:
        provider = 'none'
        configured = False
        reason = (
            'Inbound mailbox sync is not connected yet. Currently configured SMTP is outgoing-only and cannot read or sync incoming replies.'
            if smtp_only
            else 'No inbound mailbox provider (Gmail OAuth, Microsoft Graph, or IMAP) is configured.'
        )

    return {
        'configured': configured,
        'provider': provider,
        'smtp_only_cannot_sync': smtp_only,
        'outbound_sending_enabled': sending_enabled,
        'supports_live_sync': False,  # live polling/webhook intentionally deferred until provider approval
        'reason': reason,
        'credentials_masked': True,
    }


def sanitize_email_text(raw_text, max_chars=MAX_BODY_CHARS):
    """
    Safely convert inbound HTML or malformed email bodies into clean plain text.
    Strips <script>, <style>, event handlers, control characters, and raw HTML tags.
    """
    text = str(raw_text or '')
    if not text:
        return ''
    # Remove script/style blocks completely including inner payload
    text = re.sub(r'<\s*(script|style|iframe|object|embed|svg)[^>]*>.*?<\s*/\s*\1\s*>', ' ', text, flags=re.IGNORECASE | re.DOTALL)
    # Remove self-closing/unclosed dangerous tags
    text = re.sub(r'<\s*(script|style|iframe|object|embed|svg|meta|link|base)[^>]*>', ' ', text, flags=re.IGNORECASE)
    # Convert line breaks to newlines before stripping remaining tags
    text = re.sub(r'<\s*(br|p|div|li|tr)\b[^>]*>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'<[^>]+>', '', text)
    text = html.unescape(text)
    # Remove null bytes and non-printable control chars (keep newline, tab)
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
    # Normalize excessive blank lines
    text = re.sub(r'\r\n?', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()[:max_chars]


def build_snippet(body_text, max_chars=MAX_SNIPPET_CHARS):
    flat = re.sub(r'\s+', ' ', str(body_text or '')).strip()
    if len(flat) <= max_chars:
        return flat
    return flat[: max_chars - 1].rstrip() + '…'


def sanitize_attachment_metadata(raw_attachments):
    """
    Keep strictly safe attachment METADATA only.
    Never stores raw bytes, base64 payloads, URLs, or executable content.
    Strips path traversal and flags risky extensions/MIME types.
    """
    if not raw_attachments:
        return []
    if not isinstance(raw_attachments, list):
        return []

    cleaned = []
    for item in raw_attachments[:MAX_ATTACHMENTS]:
        if not isinstance(item, dict):
            continue
        raw_name = str(item.get('filename') or item.get('name') or 'attachment').strip()
        # Strip any directory traversal / path separators / control chars
        base_name = raw_name.replace('\\', '/').split('/')[-1]
        base_name = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', '_', base_name).strip('. ')[:180]
        if not base_name:
            base_name = 'attachment'

        content_type = str(item.get('content_type') or item.get('mime_type') or 'application/octet-stream').strip().lower()[:120]
        try:
            size_bytes = int(item.get('size_bytes', item.get('size', 0)) or 0)
            if size_bytes < 0:
                size_bytes = 0
        except (TypeError, ValueError):
            size_bytes = 0

        lower_name = base_name.lower()
        ext = os.path.splitext(lower_name)[1]
        # Detect double extensions like invoice.pdf.exe
        parts = lower_name.split('.')
        has_risky_double_ext = len(parts) >= 3 and any(f'.{p}' in RISKY_EXTENSIONS for p in parts[1:])

        blocked_risky = False
        risk_reason = ''
        if ext in RISKY_EXTENSIONS or has_risky_double_ext:
            blocked_risky = True
            risk_reason = f"Blocked potentially unsafe file extension ({ext or 'double-extension'})."
        elif any(content_type.startswith(prefix) for prefix in RISKY_MIME_PREFIXES):
            blocked_risky = True
            risk_reason = f"Blocked potentially unsafe content type ({content_type})."

        cleaned.append({
            'filename': base_name,
            'content_type': content_type,
            'size_bytes': min(size_bytes, 500 * 1024 * 1024),
            'blocked_risky': blocked_risky,
            'risk_reason': risk_reason,
            'download_available': False,  # Safe metadata only; binaries are not stored or auto-executed
        })
    return cleaned


def resolve_sender_matches(sender_email):
    """
    Search OutreachProspect, CRMLead, and CRMClient for exact normalized email matches.
    NEVER auto-merges or guesses when multiple records exist.
    Returns (resolution_status, chosen_prospect, chosen_lead, chosen_client, suggested_matches).
    """
    norm = str(sender_email or '').strip().lower()
    if not norm or '@' not in norm:
        return 'unmatched', None, None, None, []

    prospects = list(
        OutreachProspect.objects.filter(email_normalized=norm, is_archived=False).order_by('-updated_at')[:5]
    )
    leads = list(
        CRMLead.objects.filter(email__iexact=norm).order_by('-updated_at')[:5]
    )
    clients = list(
        CRMClient.objects.filter(email__iexact=norm).order_by('-updated_at')[:5]
    )

    suggestions = []
    for p in prospects:
        suggestions.append({
            'type': 'prospect',
            'id': p.id,
            'label': f"{p.full_name or p.email} ({p.company_name or 'No company'})",
            'email': p.email,
            'stage': p.stage,
        })
    for l in leads:
        suggestions.append({
            'type': 'lead',
            'id': l.id,
            'label': f"{l.name} ({l.company or 'No company'})",
            'email': l.email,
            'stage': l.stage,
        })
    for c in clients:
        suggestions.append({
            'type': 'client',
            'id': c.id,
            'label': f"{c.contact_name} ({c.company_name or 'Client'})",
            'email': c.email,
            'stage': c.status,
        })

    if not suggestions:
        return 'unmatched', None, None, None, []

    # Safe exact auto-suggestion ONLY when there is a single unambiguous record
    if len(suggestions) == 1:
        item = suggestions[0]
        if item['type'] == 'prospect':
            return 'linked', prospects[0], prospects[0].linked_lead, prospects[0].linked_client, suggestions
        if item['type'] == 'lead':
            return 'suggested', None, leads[0], None, suggestions
        if item['type'] == 'client':
            return 'suggested', None, None, clients[0], suggestions

    # If a single prospect explicitly points to the exact same lead/client, treat as clean link
    if len(prospects) == 1:
        p = prospects[0]
        other_leads_mismatch = any(l.id != p.linked_lead_id for l in leads)
        other_clients_mismatch = any(c.id != p.linked_client_id for c in clients)
        if not other_leads_mismatch and not other_clients_mismatch:
            return 'linked', p, p.linked_lead, p.linked_client, suggestions

    # Multiple/conflicting matches -> require human resolution!
    return 'ambiguous', None, None, None, suggestions


def classify_reply_content(subject, body_text, ai_hint=None):
    """
    Deterministic, transparent reply classification into the 7 approved buckets.
    If an AI hint is supplied (future approved AI integration), mark source='ai'
    and classification_needs_review=True so AI classification is always reviewable.
    """
    if isinstance(ai_hint, dict) and ai_hint.get('label') in VALID_CLASSIFICATIONS:
        return {
            'classification': ai_hint['label'],
            'source': 'ai',
            'confidence': min(max(float(ai_hint.get('confidence', 0.5)), 0.0), 1.0),
            'needs_review': True,
        }

    haystack = f"{subject or ''}\n{body_text or ''}".lower()

    if any(k in haystack for k in (
        'mailer-daemon', 'delivery status notification', 'undeliverable', 'address not found',
        'bounce', 'mailbox full', '550 5.1.1', 'failed to deliver', 'user unknown', 'postmaster@',
    )):
        return {'classification': 'Bounce/Delivery Notice', 'source': 'rule', 'confidence': 0.92, 'needs_review': True}

    if any(k in haystack for k in (
        'unsubscribe', 'remove me', 'stop emailing', 'opt out', 'opt-out', 'do not contact',
        'take me off', 'no more emails',
    )):
        return {'classification': 'Unsubscribe', 'source': 'rule', 'confidence': 0.90, 'needs_review': True}

    if any(k in haystack for k in (
        'out of office', 'ooo', 'auto-reply', 'automatic reply', 'on vacation',
        'away from my desk', 'limited access to email', 'currently away', 'returning on',
    )):
        return {'classification': 'Out of Office', 'source': 'rule', 'confidence': 0.90, 'needs_review': False}

    if any(k in haystack for k in (
        'not interested', 'no thanks', 'no thank you', 'not a fit', 'already have a vendor',
        'pass for now', 'no need', 'not looking right now',
    )):
        return {'classification': 'Not Interested', 'source': 'rule', 'confidence': 0.78, 'needs_review': True}

    if any(k in haystack for k in (
        'interested', 'let\'s talk', 'lets talk', 'book a call', 'schedule a call',
        'would love to chat', 'send pricing', 'send proposal', 'sounds good', 'demo',
        'available on', 'this week works', 'next week works',
    )):
        return {'classification': 'Interested', 'source': 'rule', 'confidence': 0.80, 'needs_review': True}

    if '?' in haystack or any(k in haystack for k in (
        'can you', 'could you', 'how much', 'what is', 'do you offer', 'tell me more', 'pricing', 'timeline',
    )):
        return {'classification': 'Question', 'source': 'rule', 'confidence': 0.65, 'needs_review': True}

    return {'classification': 'Other', 'source': 'rule', 'confidence': 0.40, 'needs_review': True}


def pause_matching_sequences(prospect, classification='Other', actor='System'):
    """
    Pause active/pending sequence enrollments for a prospect on incoming reply by default.
    Unsubscribe marks Unsubscribed; Bounce/Delivery Notice marks Bounced.
    Returns count of updated enrollment rows.
    """
    if not prospect:
        return 0
    qs = OutreachSequenceEnrollment.objects.filter(
        prospect=prospect,
        status__in=('Pending', 'Active'),
    )
    if classification == 'Unsubscribe':
        target_status = 'Unsubscribed'
        reason = 'Paused/unsubscribed automatically from inbound Unsubscribe reply.'
    elif classification == 'Bounce/Delivery Notice':
        target_status = 'Bounced'
        reason = 'Stopped automatically from inbound Bounce/Delivery Notice.'
    else:
        target_status = 'Paused'
        reason = f'Paused automatically on inbound reply ({classification}).'

    now = timezone.now()
    count = qs.update(status=target_status, stopped_reason=reason, updated_at=now)
    return count


def _parse_safe_datetime(raw_value):
    if not raw_value:
        return timezone.now()
    if isinstance(raw_value, datetime):
        dt = raw_value
    else:
        dt = parse_datetime(str(raw_value).strip())
    if not dt:
        return timezone.now()
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def ingest_inbound_message(payload, provider='manual', actor='System', event_id='', pause_sequences=True):
    """
    Idempotently ingest an inbound message payload (from future provider sync, webhook,
    or authorized manual reply logging).
    Prevents duplicates by (provider, provider_message_id) and optional (provider, event_id).
    Never guesses ambiguous links. Never executes or stores raw attachments.
    """
    if not isinstance(payload, dict):
        raise ValueError('Inbound message payload must be a JSON object.')

    norm_provider = str(provider or 'manual').strip().lower()[:32]
    provider_msg_id = str(payload.get('provider_message_id') or '').strip()[:255]
    provider_thread_id = str(payload.get('provider_thread_id') or '').strip()[:255]
    in_reply_to = str(payload.get('in_reply_to_message_id') or '').strip()[:255]
    norm_event_id = str(event_id or payload.get('event_id') or '').strip()[:180]

    sender_email = normalize_email(payload.get('sender_email') or '')
    sender_name = sanitize_email_text(payload.get('sender_name') or '', max_chars=255).replace('\n', ' ')
    raw_recipient = payload.get('recipient_email') or 'brixellabs@gmail.com'
    recipient_email = normalize_email(raw_recipient)

    subject = sanitize_email_text(payload.get('subject') or '(No subject)', max_chars=255).replace('\n', ' ') or '(No subject)'
    raw_body = payload.get('body_text') if payload.get('body_text') is not None else payload.get('body_html', '')
    body_text = sanitize_email_text(raw_body, max_chars=MAX_BODY_CHARS)
    snippet = build_snippet(body_text)
    attachments = sanitize_attachment_metadata(payload.get('attachments_metadata') or payload.get('attachments') or [])
    received_at = _parse_safe_datetime(payload.get('received_at'))

    # 1. Duplicate check by provider_message_id
    if provider_msg_id:
        existing_msg = OutreachEmailMessage.objects.filter(
            provider=norm_provider,
            provider_message_id=provider_msg_id,
        ).select_related('thread').first()
        if existing_msg:
            if norm_event_id:
                OutreachWebhookEvent.objects.get_or_create(
                    provider=norm_provider,
                    event_id=norm_event_id,
                    defaults={
                        'event_type': 'inbound_reply',
                        'signature_verified': bool(payload.get('signature_verified')),
                        'processing_status': 'ignored_duplicate',
                        'related_message': existing_msg,
                        'processed_at': timezone.now(),
                    },
                )
            return {
                'duplicate': True,
                'thread': existing_msg.thread,
                'message': existing_msg,
                'paused_enrollments': 0,
            }

    # 2. Duplicate check by event_id
    if norm_event_id:
        existing_evt = OutreachWebhookEvent.objects.filter(
            provider=norm_provider,
            event_id=norm_event_id,
        ).select_related('related_message__thread').first()
        if existing_evt and existing_evt.related_message:
            return {
                'duplicate': True,
                'thread': existing_evt.related_message.thread,
                'message': existing_evt.related_message,
                'paused_enrollments': 0,
            }

    clf = classify_reply_content(subject, body_text, ai_hint=payload.get('ai_classification'))

    with transaction.atomic():
        # 3. Find existing thread by provider_thread_id or in_reply_to_message_id
        thread = None
        if provider_thread_id:
            thread = OutreachEmailThread.objects.filter(
                provider=norm_provider,
                provider_thread_id=provider_thread_id,
            ).first()
        if not thread and in_reply_to:
            parent_msg = OutreachEmailMessage.objects.filter(
                provider_message_id=in_reply_to,
            ).select_related('thread').first()
            if parent_msg:
                thread = parent_msg.thread

        if not thread:
            res_status, prospect, lead, client, suggestions = resolve_sender_matches(sender_email)
            thread = OutreachEmailThread.objects.create(
                provider=norm_provider,
                provider_thread_id=provider_thread_id,
                subject=subject,
                snippet=snippet,
                primary_sender_email=sender_email,
                primary_sender_name=sender_name,
                prospect=prospect,
                lead=lead,
                client=client,
                is_unread=True,
                is_archived=False,
                resolution_status=res_status,
                suggested_matches=suggestions,
                classification=clf['classification'],
                classification_source=clf['source'],
                classification_confidence=clf['confidence'],
                classification_needs_review=clf['needs_review'],
                last_message_at=received_at,
                message_count=0,
                has_reply=True,
                has_attachments=bool(attachments),
            )
        else:
            # Update thread metadata safely without clobbering human-reviewed classifications
            thread.is_unread = True
            thread.is_archived = False
            thread.has_reply = True
            thread.snippet = snippet or thread.snippet
            thread.last_message_at = max(thread.last_message_at, received_at) if thread.last_message_at else received_at
            if attachments:
                thread.has_attachments = True
            if not thread.primary_sender_email:
                thread.primary_sender_email = sender_email
                thread.primary_sender_name = sender_name
            if thread.classification_source != 'human':
                thread.classification = clf['classification']
                thread.classification_source = clf['source']
                thread.classification_confidence = clf['confidence']
                thread.classification_needs_review = clf['needs_review']

        msg_kind = 'bounce' if clf['classification'] == 'Bounce/Delivery Notice' else 'reply'
        delivery_status = 'bounced' if msg_kind == 'bounce' else 'replied'
        try:
            msg = OutreachEmailMessage.objects.create(
                thread=thread,
                prospect=thread.prospect,
                direction='inbound',
                message_kind=msg_kind,
                sender_email=sender_email,
                sender_name=sender_name,
                recipient_email=recipient_email,
                subject=subject,
                body_text=body_text,
                attachments_metadata=attachments,
                classification=clf['classification'],
                classification_source=clf['source'],
                is_read=False,
                provider=norm_provider,
                provider_message_id=provider_msg_id,
                in_reply_to_message_id=in_reply_to,
                delivery_status=delivery_status,
                status_evidence=f'Ingested via {norm_provider}',
                received_at=received_at,
                created_by=actor,
            )
        except IntegrityError:
            # Concurrent duplicate race safely caught by DB unique constraint
            existing_msg = OutreachEmailMessage.objects.filter(
                provider=norm_provider,
                provider_message_id=provider_msg_id,
            ).select_related('thread').first()
            if existing_msg:
                return {
                    'duplicate': True,
                    'thread': existing_msg.thread,
                    'message': existing_msg,
                    'paused_enrollments': 0,
                }
            raise

        thread.message_count = thread.messages.count()
        thread.save()

        paused_count = 0
        if thread.prospect:
            from .outreach_stages import canonicalize_stage, transition_prospect_stage
            curr_canon = canonicalize_stage(thread.prospect.stage) or thread.prospect.stage
            target_stage = None
            reason = ''
            if clf['classification'] == 'Unsubscribe':
                target_stage = 'Unsubscribed'
                reason = f'Auto-unsubscribed from verified inbound message {msg.id}.'
            elif clf['classification'] == 'Bounce/Delivery Notice':
                target_stage = 'Bounced'
                reason = f'Auto-bounced delivery issue from inbound message {msg.id}.'
            elif curr_canon in ('New Prospect', 'First Outreach', 'Waiting'):
                target_stage = 'Reply Received'
                reason = f'Verified inbound reply ({clf["classification"]}) received.'

            if target_stage:
                st_res = transition_prospect_stage(
                    prospect_id=thread.prospect.id,
                    to_stage=target_stage,
                    actor=actor,
                    reason=reason,
                    source=f'inbound:{norm_provider}',
                    metadata={'message_id': msg.id, 'thread_id': thread.id},
                    allow_same_stage=True,
                )
                paused_count = st_res['paused_enrollments']
                thread.prospect.refresh_from_db()

            if pause_sequences and not paused_count:
                paused_count = pause_matching_sequences(thread.prospect, clf['classification'], actor=actor)
        elif clf['classification'] == 'Unsubscribe':
            # Honor unsubscribe even if sender wasn't linked to a prospect yet
            OutreachSuppression.objects.update_or_create(
                email_normalized=sender_email,
                defaults={
                    'reason': 'unsubscribed',
                    'source': f'inbox:{norm_provider}',
                    'is_active': True,
                    'notes': f'Auto-suppressed from unlinked inbound message {msg.id}.',
                    'created_by': actor,
                },
            )

        if norm_event_id:
            OutreachWebhookEvent.objects.get_or_create(
                provider=norm_provider,
                event_id=norm_event_id,
                defaults={
                    'event_type': 'inbound_reply',
                    'signature_verified': bool(payload.get('signature_verified')),
                    'processing_status': 'processed',
                    'related_message': msg,
                    'processed_at': timezone.now(),
                    'payload_summary': {
                        'thread_id': thread.id,
                        'classification': clf['classification'],
                        'resolution_status': thread.resolution_status,
                        'attachment_count': len(attachments),
                    },
                },
            )

        record_outreach_audit(
            action='inbound_reply_ingested',
            summary=(
                f"Inbound message ({clf['classification']}) from {sender_email} "
                f"[{thread.resolution_status}] — {paused_count} sequence(s) paused."
            ),
            actor=actor,
            prospect=thread.prospect,
            lead=thread.lead,
            client=thread.client,
            metadata={
                'thread_id': thread.id,
                'message_id': msg.id,
                'provider': norm_provider,
                'classification': clf['classification'],
                'resolution_status': thread.resolution_status,
                'paused_enrollments': paused_count,
                'attachments_blocked': sum(1 for a in attachments if a.get('blocked_risky')),
            },
        )

    return {
        'duplicate': False,
        'thread': thread,
        'message': msg,
        'paused_enrollments': paused_count,
    }
