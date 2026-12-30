import json
import logging
import socket
import threading
import urllib.request
import urllib.error
from django.conf import settings
from django.core.mail import send_mail
from django.utils.html import strip_tags

# Ensure IPv4 resolution in background threads on Render cloud
try:
    _orig_getaddrinfo = socket.getaddrinfo
    def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        if family == 0 or family == getattr(socket, 'AF_INET6', 23):
            family = socket.AF_INET
        try:
            return _orig_getaddrinfo(host, port, family, type, proto, flags)
        except Exception:
            return _orig_getaddrinfo(host, port, 0, type, proto, flags)
    socket.getaddrinfo = _ipv4_getaddrinfo
except Exception:
    pass

logger = logging.getLogger(__name__)


def mask_recipients(recipient_list):
    """Mask email addresses for safe logging without leaking PII."""
    if isinstance(recipient_list, str):
        recipient_list = [recipient_list]
    masked = []
    for r in recipient_list:
        parts = str(r).split('@')
        if len(parts) == 2:
            name, domain = parts
            prefix = name[:2] + '***' if len(name) > 2 else '***'
            masked.append(f"{prefix}@{domain}")
        else:
            masked.append("***")
    return ', '.join(masked)


def get_email_integration_status():
    """
    Truthfully reports whether an outbound email delivery integration is configured,
    what delivery evidence it supports, and exact env var names required.
    Never exposes API keys, passwords, or SMTP credentials.
    """
    resend_key = (getattr(settings, 'RESEND_API_KEY', '') or '').strip()
    brevo_key = (getattr(settings, 'BREVO_API_KEY', '') or '').strip()
    backend = (getattr(settings, 'EMAIL_BACKEND', '') or '').strip()
    smtp_host = (getattr(settings, 'EMAIL_HOST', '') or '').strip()
    smtp_port = getattr(settings, 'EMAIL_PORT', 587)
    smtp_user = (getattr(settings, 'EMAIL_HOST_USER', '') or '').strip()
    smtp_password = (getattr(settings, 'EMAIL_HOST_PASSWORD', '') or '').strip()
    default_from = (getattr(settings, 'DEFAULT_FROM_EMAIL', '') or '').strip()

    setup_options = [
        {
            'provider': 'resend',
            'label': 'Resend HTTPS API (recommended for Vercel/Render)',
            'required_env_vars': ['RESEND_API_KEY', 'DEFAULT_FROM_EMAIL'],
            'delivery_events': 'Accepted/queued ID returned; delivered/bounced requires webhook setup.',
        },
        {
            'provider': 'brevo',
            'label': 'Brevo HTTPS API',
            'required_env_vars': ['BREVO_API_KEY', 'DEFAULT_FROM_EMAIL'],
            'delivery_events': 'Accepted/queued ID returned; delivered/bounced requires webhook setup.',
        },
        {
            'provider': 'smtp',
            'label': 'Standard SMTP',
            'required_env_vars': ['EMAIL_BACKEND', 'EMAIL_HOST', 'EMAIL_PORT', 'EMAIL_USE_TLS', 'EMAIL_HOST_USER', 'EMAIL_HOST_PASSWORD'],
            'delivery_events': 'SMTP acceptance only; downstream inbox delivery and bounces cannot be verified.',
        },
    ]

    if resend_key:
        return {
            'configured': True,
            'provider': 'resend',
            'host': 'api.resend.com',
            'sender': default_from or 'onboarding@resend.dev',
            'supports_delivery_events': False,
            'delivery_semantics': 'Returns provider message ID on queue/accept. Final delivery/bounce status requires Resend webhook integration.',
            'setup_options': setup_options,
            'reason': 'Resend HTTPS email API is configured (webhook delivery events not yet connected).',
        }
    if brevo_key:
        return {
            'configured': True,
            'provider': 'brevo',
            'host': 'api.brevo.com',
            'sender': default_from,
            'supports_delivery_events': False,
            'delivery_semantics': 'Returns provider message ID on queue/accept. Final delivery/bounce status requires Brevo webhook integration.',
            'setup_options': setup_options,
            'reason': 'Brevo HTTPS email API is configured (webhook delivery events not yet connected).',
        }
    if 'smtp' in backend.lower() and smtp_host and smtp_user and smtp_password:
        return {
            'configured': True,
            'provider': 'smtp',
            'host': f"{smtp_host}:{smtp_port}",
            'sender': default_from or smtp_user,
            'supports_delivery_events': False,
            'delivery_semantics': 'SMTP only confirms message acceptance by the relay server, not inbox delivery or bounce status.',
            'setup_options': setup_options,
            'reason': f'SMTP email relay ({smtp_host}:{smtp_port}) is configured. Delivery/bounce tracking is not supported over SMTP.',
        }

    return {
        'configured': False,
        'provider': None,
        'host': '',
        'sender': '',
        'supports_delivery_events': False,
        'delivery_semantics': 'No outbound email provider is currently configured.',
        'setup_options': setup_options,
        'reason': (
            'Outbound email is not configured. Set RESEND_API_KEY, BREVO_API_KEY, '
            'or EMAIL_HOST_USER + EMAIL_HOST_PASSWORD in backend environment settings.'
        ),
    }


def _strip_crlf(value):
    return str(value or '').replace('\r', ' ').replace('\n', ' ').strip()


def dispatch_email_detailed(subject, message, recipient_list, from_email=None, html_message=None):
    """
    Dispatches an outbound email and returns truthful delivery evidence without ever
    claiming inbox 'delivered' purely because an API/SMTP request was accepted.
    Never logs or returns API keys or SMTP credentials.
    """
    import html as html_lib

    resend_key = (getattr(settings, 'RESEND_API_KEY', '') or '').strip()
    brevo_key = (getattr(settings, 'BREVO_API_KEY', '') or '').strip()
    backend = (getattr(settings, 'EMAIL_BACKEND', '') or '').strip()
    smtp_host = (getattr(settings, 'EMAIL_HOST', '') or '').strip()
    smtp_user = (getattr(settings, 'EMAIL_HOST_USER', '') or '').strip()
    smtp_password = (getattr(settings, 'EMAIL_HOST_PASSWORD', '') or '').strip()
    default_from = (getattr(settings, 'DEFAULT_FROM_EMAIL', '') or 'brixellabs@gmail.com').strip()

    sender = _strip_crlf(from_email or default_from)
    safe_subject = _strip_crlf(subject)
    recipients = recipient_list if isinstance(recipient_list, list) else [recipient_list]
    recipients = [_strip_crlf(r) for r in recipients if _strip_crlf(r)]

    if not recipients:
        return {
            'accepted': False,
            'status': 'failed',
            'provider': 'none',
            'sender': sender,
            'provider_message_id': '',
            'status_evidence': 'No valid recipient address supplied.',
            'error_message': 'A valid recipient email address is required.',
            'supports_delivery_events': False,
        }

    safe_html = html_message if html_message is not None else f"<pre>{html_lib.escape(str(message or ''))}</pre>"

    # --- Option 1: Resend HTTPS API ---
    if resend_key:
        try:
            logger.info(f"[EMAIL-HTTP] Sending via Resend API to {mask_recipients(recipients)}...")
            url = "https://api.resend.com/emails"
            resend_sender = "BrixelLabs <onboarding@resend.dev>" if "@gmail.com" in sender.lower() else sender
            headers = {
                "Authorization": f"Bearer {resend_key}",
                "Content-Type": "application/json",
                "User-Agent": "BrixelLabs-Platform/1.0"
            }
            payload = {
                "from": resend_sender,
                "to": recipients,
                "subject": safe_subject,
                "html": safe_html,
                "text": message,
            }
            req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=12) as response:
                result = json.loads(response.read().decode('utf-8'))
                msg_id = str(result.get('id') or '')
                logger.info(f"[EMAIL-HTTP ACCEPTED] Resend accepted email ID: {msg_id}")
                return {
                    'accepted': True,
                    'status': 'queued',
                    'provider': 'resend',
                    'sender': resend_sender,
                    'provider_message_id': msg_id,
                    'status_evidence': 'Accepted/queued by Resend API (message ID recorded). Inbox delivery/bounce requires webhook events.',
                    'error_message': '',
                    'supports_delivery_events': False,
                }
        except urllib.error.HTTPError as he:
            logger.error(f"[EMAIL-HTTP ERROR] Resend API HTTP {he.code}")
            return {
                'accepted': False,
                'status': 'failed',
                'provider': 'resend',
                'sender': sender,
                'provider_message_id': '',
                'status_evidence': f'Resend API rejected request (HTTP {he.code}).',
                'error_message': f'Email provider rejected the request (HTTP {he.code}).',
                'supports_delivery_events': False,
            }
        except Exception as e:
            logger.error(f"[EMAIL-HTTP ERROR] Resend Request Exception: {type(e).__name__}")
            return {
                'accepted': False,
                'status': 'failed',
                'provider': 'resend',
                'sender': sender,
                'provider_message_id': '',
                'status_evidence': 'Resend request failed before acceptance.',
                'error_message': 'Could not reach the email provider. Please check server logs.',
                'supports_delivery_events': False,
            }

    # --- Option 2: Brevo HTTPS API ---
    if brevo_key:
        try:
            logger.info(f"[EMAIL-HTTP] Sending via Brevo API to {mask_recipients(recipients)}...")
            url = "https://api.brevo.com/v3/smtp/email"
            headers = {
                "api-key": brevo_key,
                "Content-Type": "application/json",
                "Accept": "application/json"
            }
            payload = {
                "sender": {"name": "BrixelLabs AI", "email": default_from},
                "to": [{"email": r} for r in recipients],
                "subject": safe_subject,
                "htmlContent": safe_html,
                "textContent": message,
            }
            req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=12) as response:
                raw = response.read().decode('utf-8', errors='replace')
                msg_id = ''
                try:
                    msg_id = str(json.loads(raw).get('messageId') or '')
                except Exception:
                    pass
                logger.info(f"[EMAIL-HTTP ACCEPTED] Brevo accepted email ID: {msg_id or 'n/a'}")
                return {
                    'accepted': True,
                    'status': 'queued',
                    'provider': 'brevo',
                    'sender': default_from,
                    'provider_message_id': msg_id,
                    'status_evidence': 'Accepted/queued by Brevo API. Inbox delivery/bounce requires webhook events.',
                    'error_message': '',
                    'supports_delivery_events': False,
                }
        except urllib.error.HTTPError as he:
            logger.error(f"[EMAIL-HTTP ERROR] Brevo API HTTP {he.code}")
            return {
                'accepted': False,
                'status': 'failed',
                'provider': 'brevo',
                'sender': default_from,
                'provider_message_id': '',
                'status_evidence': f'Brevo API rejected request (HTTP {he.code}).',
                'error_message': f'Email provider rejected the request (HTTP {he.code}).',
                'supports_delivery_events': False,
            }
        except Exception as e:
            logger.error(f"[EMAIL-HTTP ERROR] Brevo Request Exception: {type(e).__name__}")
            return {
                'accepted': False,
                'status': 'failed',
                'provider': 'brevo',
                'sender': default_from,
                'provider_message_id': '',
                'status_evidence': 'Brevo request failed before acceptance.',
                'error_message': 'Could not reach the email provider. Please check server logs.',
                'supports_delivery_events': False,
            }

    # --- Option 3: Django SMTP Fallback ---
    is_smtp_configured = 'smtp' in backend.lower() and smtp_host and smtp_user and smtp_password
    if not is_smtp_configured and 'locmem' not in backend.lower():
        status_info = get_email_integration_status()
        return {
            'accepted': False,
            'status': 'not_configured',
            'provider': 'none',
            'sender': sender,
            'provider_message_id': '',
            'status_evidence': status_info['reason'],
            'error_message': status_info['reason'],
            'supports_delivery_events': False,
        }

    try:
        logger.info(f"[EMAIL-SMTP] Attempting SMTP submission to {mask_recipients(recipients)}...")
        sent_count = send_mail(
            subject=safe_subject,
            message=message,
            from_email=sender,
            recipient_list=recipients,
            html_message=safe_html,
            fail_silently=False,
        )
        if sent_count:
            provider_name = 'smtp' if 'smtp' in backend.lower() else 'locmem'
            evidence = (
                f"Accepted by SMTP server ({smtp_host}); downstream inbox delivery/bounces are not verifiable over SMTP."
                if provider_name == 'smtp'
                else 'Accepted by test in-memory email backend (locmem).'
            )
            return {
                'accepted': True,
                'status': 'accepted',
                'provider': provider_name,
                'sender': sender,
                'provider_message_id': '',
                'status_evidence': evidence,
                'error_message': '',
                'supports_delivery_events': False,
            }
        return {
            'accepted': False,
            'status': 'failed',
            'provider': 'smtp',
            'sender': sender,
            'provider_message_id': '',
            'status_evidence': 'SMTP server did not accept the message.',
            'error_message': 'Email server rejected or did not accept the message.',
            'supports_delivery_events': False,
        }
    except Exception as exc:
        logger.error(f"[EMAIL-SMTP ERROR] Submission failed: {type(exc).__name__}")
        return {
            'accepted': False,
            'status': 'failed',
            'provider': 'smtp',
            'sender': sender,
            'provider_message_id': '',
            'status_evidence': f'SMTP submission failed ({type(exc).__name__}).',
            'error_message': 'Email server connection or authentication failed. Check server logs.',
            'supports_delivery_events': False,
        }


def send_mail_universal(subject, message, recipient_list, from_email=None, html_message=None):
    """
    Backward-compatible boolean wrapper around dispatch_email_detailed().
    """
    result = dispatch_email_detailed(
        subject=subject,
        message=message,
        recipient_list=recipient_list,
        from_email=from_email,
        html_message=html_message,
    )
    return bool(result.get('accepted'))


def send_crm_email(recipient_email, recipient_name, subject, body_text, html_body=None):
    """
    Sends a plain-text + escaped HTML outbound CRM email with truthful status metadata.
    Never fakes success when no provider is configured.
    """
    import html as html_lib

    status_info = get_email_integration_status()
    if not status_info['configured']:
        return {
            'accepted': False,
            'status': 'not_configured',
            'provider': 'none',
            'sender': '',
            'provider_message_id': '',
            'status_evidence': status_info['reason'],
            'error_message': status_info['reason'],
            'supports_delivery_events': False,
        }

    safe_subject = _strip_crlf(subject)
    safe_recipient = _strip_crlf(recipient_email)
    clean_body = str(body_text or '').strip()
    if html_body is None:
        esc_body = html_lib.escape(clean_body).replace('\n', '<br>')
        html_body = (
            f"<div style=\"font-family: Arial, sans-serif; color: #0f172a; line-height: 1.6;\">"
            f"{esc_body}"
            f"<hr style=\"border:none;border-top:1px solid #e2e8f0;margin:20px 0;\">"
            f"<p style=\"font-size:12px;color:#64748b;\">BrixelLabs Engineering &amp; AI · https://www.brixellabs.com/</p>"
            f"</div>"
        )

    return dispatch_email_detailed(
        subject=safe_subject,
        message=clean_body,
        recipient_list=[safe_recipient],
        from_email=status_info.get('sender') or None,
        html_message=html_body,
    )


def send_inquiry_reply(inquiry, subject, body):
    """
    Sends a real reply to an inquiry using the configured outbound email integration.
    Returns tuple: (success: bool, provider: str, error_message: str)
    Never fakes success when email is not configured.
    """
    import html as html_lib

    status_info = get_email_integration_status()
    if not status_info['configured']:
        return False, 'none', status_info['reason']

    safe_subject = _strip_crlf(subject)
    clean_body = str(body or '').strip()
    recipient = _strip_crlf(inquiry.email)
    esc_name = html_lib.escape(str(inquiry.name or 'there'))
    esc_body = html_lib.escape(clean_body).replace('\n', '<br>')
    html_msg = (
        f"<div style=\"font-family: Arial, sans-serif; color: #0f172a; line-height: 1.6;\">"
        f"<p>Hi {esc_name},</p>"
        f"<p>{esc_body}</p>"
        f"<hr style=\"border:none;border-top:1px solid #e2e8f0;margin:20px 0;\">"
        f"<p style=\"font-size:12px;color:#64748b;\">BrixelLabs Engineering &amp; AI · https://www.brixellabs.com/</p>"
        f"</div>"
    )
    plain_msg = f"Hi {inquiry.name or 'there'},\n\n{clean_body}\n\n--\nBrixelLabs Engineering & AI\nhttps://www.brixellabs.com/"

    try:
        delivered = send_mail_universal(
            subject=safe_subject,
            message=plain_msg,
            recipient_list=[recipient],
            html_message=html_msg,
        )
        if delivered:
            return True, status_info['provider'], ''
        return False, status_info['provider'], 'Email provider rejected or failed to deliver the message.'
    except Exception as exc:
        logger.error(f"[INQUIRY REPLY ERROR] Failed sending reply for inquiry #{inquiry.id}: {exc}")
        return False, status_info['provider'], 'Email delivery failed. Please check server email configuration logs.'


def build_proposal_html_document(proposal, version_obj=None):
    """
    Renders a clean, standalone, strictly HTML-escaped proposal document suitable
    for safe preview, browser Print-to-PDF, or downloadable HTML export.
    Never embeds private internal notes.
    """
    import html as html_lib

    title = version_obj.title if version_obj else proposal.title
    summary = version_obj.summary if version_obj else proposal.summary
    scope_items = (version_obj.scope_items if version_obj else proposal.scope_items) or []
    terms_note = version_obj.terms_note if version_obj else proposal.terms_note
    currency = version_obj.currency if version_obj else proposal.currency
    total_value = version_obj.total_value if version_obj else proposal.total_value
    valid_until = version_obj.valid_until if version_obj else proposal.valid_until
    ver_num = version_obj.version_number if version_obj else proposal.current_version

    def _esc(val):
        # Storage uses sanitize_text() (which calls html.escape); unescape once
        # before re-escaping so exports never double-escape entities while staying XSS-safe.
        return html_lib.escape(html_lib.unescape(str(val or '')))

    esc_title = _esc(title)
    esc_recipient = _esc(proposal.recipient_name or 'Valued Client')
    esc_summary = _esc(summary).replace('\n', '<br>')
    esc_terms = _esc(terms_note or 'Standard payment schedule: 50% advance, 30% milestone, 20% before handover.').replace('\n', '<br>')
    esc_valid = _esc(valid_until.isoformat() if valid_until else '15 days from issue')
    esc_currency = _esc(currency or 'USD')
    esc_total = html_lib.escape(f"{total_value:,.2f}")
    # Preserve the snapshot's status when exporting historical versions
    status_val = version_obj.status_at_snapshot if version_obj else proposal.status
    esc_status = _esc(status_val or 'Draft')
    esc_id = _esc(proposal.id)
    items_html = ''.join(
        f"<li style=\"margin:6px 0;\">{_esc(item)}</li>"
        for item in scope_items
    ) or "<li>Deliverables defined in project scope above.</li>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{esc_title} (v{ver_num}) — BrixelLabs Proposal</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif; background: #f8fafc; color: #0A1E2B; margin: 0; padding: 32px; line-height: 1.6; }}
  .sheet {{ max-width: 820px; margin: 0 auto; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 12px; overflow: hidden; }}
  .header {{ background: #0A1E2B; color: #ffffff; padding: 28px 36px; display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }}
  .brand {{ font-size: 20px; font-weight: 800; letter-spacing: 0.5px; color: #2DD8C9; }}
  .meta {{ font-size: 12px; color: #cbd5e1; text-align: right; }}
  .body {{ padding: 32px 36px; }}
  h1 {{ font-size: 24px; margin: 0 0 8px 0; color: #0A1E2B; }}
  h2 {{ font-size: 13px; text-transform: uppercase; letter-spacing: 1px; color: #0f766e; margin: 24px 0 8px 0; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; }}
  .summary-box {{ background: #f1f5f9; border-left: 4px solid #2DD8C9; padding: 14px 18px; border-radius: 6px; margin-top: 12px; }}
  .total-bar {{ background: #0A1E2B; color: #ffffff; padding: 18px 24px; border-radius: 8px; margin-top: 24px; display: flex; justify-content: space-between; align-items: center; }}
  .total-amount {{ font-size: 22px; font-weight: 800; color: #2DD8C9; }}
  .footer {{ padding: 18px 36px; border-top: 1px solid #e2e8f0; font-size: 12px; color: #64748b; display: flex; justify-content: space-between; }}
  @media print {{ body {{ background: #ffffff; padding: 0; }} .sheet {{ border: none; }} }}
</style>
</head>
<body>
  <div class="sheet">
    <div class="header">
      <div>
        <div class="brand">BRIXELLABS</div>
        <div style="font-size:12px;color:#e2e8f0;margin-top:4px;">Design &middot; Build &middot; Automate</div>
      </div>
      <div class="meta">
        <div><strong>Proposal ID:</strong> {esc_id}</div>
        <div><strong>Version:</strong> v{ver_num}</div>
        <div><strong>Status:</strong> {esc_status}</div>
        <div><strong>Valid Until:</strong> {esc_valid}</div>
      </div>
    </div>
    <div class="body">
      <h1>{esc_title}</h1>
      <p style="font-size:14px;color:#475569;margin:0;">Prepared for <strong>{esc_recipient}</strong></p>

      <h2>Executive Summary &amp; Scope</h2>
      <div class="summary-box">{esc_summary or 'Custom digital engineering engagement tailored to your requirements.'}</div>

      <h2>Deliverables</h2>
      <ul style="padding-left:20px;margin:8px 0;">{items_html}</ul>

      <div class="total-bar">
        <span style="font-size:14px;font-weight:600;">Estimated Project Investment</span>
        <span class="total-amount">{esc_currency} {esc_total}</span>
      </div>

      <h2>Terms &amp; Payment Milestones</h2>
      <p style="font-size:13px;color:#334155;">{esc_terms}</p>
    </div>
    <div class="footer">
      <span>BrixelLabs &middot; Faisalabad, Punjab, Pakistan</span>
      <span>brixellabs@gmail.com &middot; https://www.brixellabs.com/</span>
    </div>
  </div>
</body>
</html>"""


def send_proposal_email(proposal, version_obj=None):
    """
    Sends a real proposal email through the configured outbound email provider.
    Returns (success: bool, provider: str, error_message: str).
    Never fakes sending.
    """
    status_info = get_email_integration_status()
    if not status_info['configured']:
        return False, 'none', status_info['reason']

    recipient = _strip_crlf(proposal.recipient_email)
    if not recipient or '@' not in recipient:
        return False, status_info['provider'], 'A valid recipient email address is required.'

    import html as html_lib

    ver_num = version_obj.version_number if version_obj else proposal.current_version
    raw_title = html_lib.unescape(str((version_obj.title if version_obj else proposal.title) or ''))
    raw_recipient = html_lib.unescape(str(proposal.recipient_name or 'there'))
    subject = _strip_crlf(f"BrixelLabs Proposal: {raw_title} (v{ver_num})")
    html_doc = build_proposal_html_document(proposal, version_obj=version_obj)
    total_val = version_obj.total_value if version_obj else proposal.total_value
    currency = version_obj.currency if version_obj else proposal.currency
    plain_msg = (
        f"Hi {raw_recipient},\n\n"
        f"Please find your BrixelLabs proposal '{raw_title}' (v{ver_num}).\n"
        f"Estimated Investment: {currency} {total_val:,.2f}\n\n"
        f"Reply directly to this email with any questions or to confirm acceptance.\n\n"
        f"--\nBrixelLabs Engineering & AI\nhttps://www.brixellabs.com/"
    )

    try:
        delivered = send_mail_universal(
            subject=subject,
            message=plain_msg,
            recipient_list=[recipient],
            html_message=html_doc,
        )
        if delivered:
            return True, status_info['provider'], ''
        return False, status_info['provider'], 'Email provider rejected or failed to deliver the proposal.'
    except Exception as exc:
        logger.error(f"[PROPOSAL EMAIL ERROR] Proposal #{proposal.id}: {exc}")
        return False, status_info['provider'], 'Email delivery failed. Please check server email configuration logs.'



def _send_lead_notifications_sync(inquiry):
    """
    Synchronous worker to send both Admin Notification and Client Auto-Responder.
    """
    admin_recipient = getattr(settings, 'ADMIN_NOTIFICATION_EMAIL', 'brixellabs@gmail.com')
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', getattr(settings, 'EMAIL_HOST_USER', 'brixellabs@gmail.com'))

    # Calculate GMT+5 (Asia/Karachi) submission timestamp
    from datetime import datetime, timezone as dt_tz, timedelta
    pkt_tz = dt_tz(timedelta(hours=5))
    if hasattr(inquiry, 'created_at') and inquiry.created_at:
        dt = inquiry.created_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=dt_tz.utc)
        submission_time_str = dt.astimezone(pkt_tz).strftime('%d %b %Y, %I:%M %p (GMT+5)')
    else:
        submission_time_str = datetime.now(pkt_tz).strftime('%d %b %Y, %I:%M %p (GMT+5)')

    # =========================================================================
    # Contextual HTML & URL Escaping for Email Templates
    # =========================================================================
    import html as html_lib
    import urllib.parse
    esc_name = html_lib.escape(str(inquiry.name or ''))
    esc_email = html_lib.escape(str(inquiry.email or ''))
    esc_phone = html_lib.escape(str(inquiry.phone or 'Not Provided'))
    esc_company = html_lib.escape(str(inquiry.company or 'Not Provided'))
    esc_service = html_lib.escape(str(inquiry.service or ''))
    esc_budget = html_lib.escape(str(inquiry.budget or 'Undisclosed'))
    esc_source = html_lib.escape(str(inquiry.source or 'Website'))
    esc_brief = html_lib.escape(str(inquiry.project_brief or 'No additional brief provided.'))
    quoted_email = urllib.parse.quote(str(inquiry.email or ''))

    # =========================================================================
    # 1. ADMIN NOTIFICATION EMAIL
    # =========================================================================
    admin_subject = f"🚀 [New BrixelLabs Lead] {inquiry.name} ({inquiry.service})"
    
    admin_html_message = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; background-color: #0c0f1d; color: #e2e8f0; margin: 0; padding: 20px; }}
            .container {{ max-width: 600px; margin: 0 auto; background: #13172b; border: 1px solid #2a3356; border-radius: 12px; padding: 24px; box-shadow: 0 10px 30px rgba(0,0,0,0.5); }}
            .header {{ border-bottom: 1px solid #2a3356; padding-bottom: 16px; margin-bottom: 20px; }}
            .logo {{ font-size: 20px; font-weight: bold; color: #38bdf8; text-transform: uppercase; letter-spacing: 2px; }}
            .badge {{ display: inline-block; padding: 4px 10px; background: rgba(56, 189, 248, 0.15); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.3); border-radius: 6px; font-size: 12px; font-weight: 600; }}
            .grid {{ width: 100%; border-collapse: collapse; margin-bottom: 20px; }}
            .grid td {{ padding: 10px 12px; border-bottom: 1px solid #1e2642; font-size: 14px; }}
            .label {{ color: #94a3b8; width: 35%; font-weight: 600; }}
            .val {{ color: #f8fafc; }}
            .brief-box {{ background: #0c0f1d; border: 1px solid #2a3356; border-radius: 8px; padding: 14px; color: #e2e8f0; font-size: 14px; line-height: 1.6; white-space: pre-wrap; }}
            .footer {{ margin-top: 24px; padding-top: 16px; border-top: 1px solid #2a3356; font-size: 12px; color: #64748b; text-align: center; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div class="logo">⚡ BrixelLabs AI Platform</div>
                <h2 style="color: #ffffff; margin: 12px 0 6px 0; font-size: 20px;">New Consultation Request Received</h2>
                <span class="badge">{esc_source}</span>
            </div>
            
            <table class="grid">
                <tr>
                    <td class="label">Client Name:</td>
                    <td class="val"><strong>{esc_name}</strong></td>
                </tr>
                <tr>
                    <td class="label">Email Address:</td>
                    <td class="val"><a href="mailto:{esc_email}" style="color: #38bdf8; text-decoration: none;">{esc_email}</a></td>
                </tr>
                <tr>
                    <td class="label">Phone Number:</td>
                    <td class="val">{esc_phone}</td>
                </tr>
                <tr>
                    <td class="label">Company / Org:</td>
                    <td class="val">{esc_company}</td>
                </tr>
                <tr>
                    <td class="label">Requested Service:</td>
                    <td class="val" style="color: #818cf8; font-weight: 600;">{esc_service}</td>
                </tr>
                <tr>
                    <td class="label">Estimated Budget:</td>
                    <td class="val" style="color: #34d399; font-weight: 600;">{esc_budget}</td>
                </tr>
                <tr>
                    <td class="label">Submission Date:</td>
                    <td class="val" style="color: #38bdf8; font-weight: 600;">{submission_time_str}</td>
                </tr>
            </table>

            <div style="margin-top: 16px;">
                <p style="font-size: 13px; font-weight: 600; color: #94a3b8; text-transform: uppercase; margin-bottom: 6px;">Project Brief / Message:</p>
                <div class="brief-box">{esc_brief}</div>
            </div>

            <div class="footer">
                Automated Lead Dispatcher • BrixelLabs Command Center System
            </div>
        </div>
    </body>
    </html>
    """
    admin_plain_message = f"""
New Inquiry Received on BrixelLabs:

Name: {inquiry.name}
Email: {inquiry.email}
Phone: {inquiry.phone or 'N/A'}
Company: {inquiry.company or 'N/A'}
Service: {inquiry.service}
Budget: {inquiry.budget or 'Undisclosed'}
Source: {inquiry.source}
Date: {submission_time_str}

Project Brief:
{inquiry.project_brief or 'None provided'}
    """


    try:
        if admin_recipient:
            print(f"[EMAIL] Dispatching Lead Notification for inquiry #{inquiry.id} to Admin: {admin_recipient}...")
            send_mail_universal(
                subject=admin_subject,
                message=admin_plain_message,
                from_email=from_email,
                recipient_list=[admin_recipient],
                html_message=admin_html_message
            )
            print(f"[EMAIL SUCCESS] Admin notification delivered to {admin_recipient}")
            logger.info(f"Successfully sent admin notification email for inquiry #{inquiry.id}")
    except Exception as e:
        print(f"[EMAIL ERROR] Failed to send Admin email for inquiry #{inquiry.id}: {str(e)}")
        logger.error(f"Failed to send Admin email for inquiry #{inquiry.id}: {str(e)}")

    # =========================================================================
    # 2. CLIENT AUTO-CONFIRMATION EMAIL (If client provided a valid email)
    # =========================================================================
    if inquiry.email and '@' in inquiry.email and inquiry.email.lower() != admin_recipient.lower():
        client_subject = f"Thank you for contacting BrixelLabs - We've received your inquiry"
        client_html_message = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: 'Segoe UI', Arial, sans-serif; background-color: #0c0f1d; color: #e2e8f0; margin: 0; padding: 20px; }}
                .container {{ max-width: 600px; margin: 0 auto; background: #13172b; border: 1px solid #2a3356; border-radius: 12px; padding: 28px; }}
                .logo {{ font-size: 22px; font-weight: bold; color: #38bdf8; letter-spacing: 2px; }}
                .content {{ color: #cbd5e1; font-size: 15px; line-height: 1.7; margin: 20px 0; }}
                .summary {{ background: #0c0f1d; border-radius: 8px; border: 1px solid #2a3356; padding: 16px; margin: 20px 0; }}
                .summary-item {{ font-size: 14px; margin: 6px 0; }}
                .highlight {{ color: #38bdf8; font-weight: 600; }}
                .footer {{ border-top: 1px solid #2a3356; padding-top: 16px; font-size: 13px; color: #64748b; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="logo">⚡ BRIXELLABS</div>
                <div class="content">
                    <p>Hi <strong>{esc_name}</strong>,</p>
                    <p>Thank you for reaching out to <strong>BrixelLabs</strong>. We have received your consultation request regarding <strong>{esc_service}</strong>.</p>
                    <p>Our team of AI architects and full-stack engineers is currently reviewing your project requirements. We will connect with you via email or phone within <strong>24 business hours</strong> to discuss the next steps.</p>
                    
                    <div class="summary">
                        <div class="summary-item"><span style="color: #94a3b8;">Requested Service:</span> <span class="highlight">{esc_service}</span></div>
                        <div class="summary-item"><span style="color: #94a3b8;">Budget Scope:</span> <span class="highlight">{esc_budget}</span></div>
                    </div>

                    <p>If you have any urgent details to add, feel free to reply directly to this email.</p>
                    <p style="margin-top: 24px;">Best regards,<br><strong style="color: #ffffff;">The BrixelLabs Team</strong><br><span style="font-size: 13px; color: #94a3b8;">Autonomous AI Solutions & Full-Stack Engineering</span></p>
                </div>
                <div class="footer">
                    <p style="margin: 0 0 6px 0;"><strong>BrixelLabs</strong> · Tech &amp; AI Solutions</p>
                    <p style="margin: 0 0 6px 0;">You received this transactional confirmation because you submitted a technical consultation request on <a href="https://brixellabs.com" style="color: #38bdf8; text-decoration: none;">brixellabs.com</a>.</p>
                    <p style="margin: 0;"><a href="https://brixellabs.com/privacy-policy" style="color: #94a3b8; text-decoration: underline;">Privacy Policy</a> · <a href="https://brixellabs.com/unsubscribe?email={quoted_email}" style="color: #94a3b8; text-decoration: underline;">Manage Preferences / Unsubscribe</a></p>
                </div>
            </div>
        </body>
        </html>
        """
        client_plain = f"""
Hi {inquiry.name},

Thank you for reaching out to BrixelLabs. We have received your inquiry regarding {inquiry.service}.

Our team of AI architects and engineers is reviewing your requirements and will connect with you within 24 business hours.

Best regards,
The BrixelLabs Team
https://brixellabs.com

BrixelLabs · Tech & AI Solutions
Unsubscribe: https://brixellabs.com/unsubscribe?email={inquiry.email}
        """
        try:
            print(f"[EMAIL] Dispatching Auto-Reply to client: {inquiry.email}...")
            send_mail_universal(
                subject=client_subject,
                message=client_plain,
                from_email=from_email,
                recipient_list=[inquiry.email],
                html_message=client_html_message
            )
            print(f"[EMAIL SUCCESS] Client auto-confirmation sent to {inquiry.email}")
            logger.info(f"Successfully sent confirmation email to client {inquiry.email}")
        except Exception as e:
            print(f"[EMAIL ERROR] Failed to send confirmation to client {inquiry.email}: {str(e)}")
            logger.error(f"Failed to send confirmation email to client {inquiry.email}: {str(e)}")


def send_inquiry_emails_async(inquiry):
    """
    Dispatches email sending to a background thread to prevent blocking the API response.
    """
    thread = threading.Thread(target=_send_lead_notifications_sync, args=(inquiry,))
    thread.daemon = True
    thread.start()


def _send_newsletter_emails_sync(subscriber):
    admin_recipient = getattr(settings, 'ADMIN_NOTIFICATION_EMAIL', 'brixellabs@gmail.com')
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', getattr(settings, 'EMAIL_HOST_USER', 'brixellabs@gmail.com'))

    # 1. Notify Admin
    admin_subject = f"📬 [New Newsletter Subscriber] {subscriber.email}"
    admin_msg = f"New subscriber joined the BrixelLabs newsletter list:\nEmail: {subscriber.email}\nSource: {subscriber.source}"
    try:
        if admin_recipient:
            send_mail_universal(
                subject=admin_subject,
                message=admin_msg,
                from_email=from_email,
                recipient_list=[admin_recipient]
            )
            print(f"[EMAIL] Newsletter notification sent to Admin for {subscriber.email}")
    except Exception as e:
        logger.error(f"Failed to notify admin of newsletter subscriber: {str(e)}")

    # 2. Welcome to Subscriber
    if subscriber.email and '@' in subscriber.email and subscriber.email.lower() != admin_recipient.lower():
        import urllib.parse
        quoted_sub_email = urllib.parse.quote(str(subscriber.email))
        sub_subject = "Welcome to BrixelLabs Engineering Insights ⚡"
        sub_html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: 'Segoe UI', Arial, sans-serif; background-color: #0c0f1d; color: #e2e8f0; margin: 0; padding: 20px; }}
                .container {{ max-width: 600px; margin: 0 auto; background: #13172b; border: 1px solid #2a3356; border-radius: 12px; padding: 28px; }}
                .logo {{ font-size: 22px; font-weight: bold; color: #38bdf8; letter-spacing: 2px; }}
                .content {{ color: #cbd5e1; font-size: 15px; line-height: 1.7; margin: 20px 0; }}
                .footer {{ border-top: 1px solid #2a3356; padding-top: 16px; font-size: 13px; color: #64748b; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="logo">⚡ BRIXELLABS</div>
                <div class="content">
                    <p>Hello,</p>
                    <p>Thank you for subscribing to <strong>BrixelLabs Engineering Insights</strong>!</p>
                    <p>You'll receive our monthly brief covering real-world AI deployments, computer vision architectures, agentic automation, and edge engineering breakdowns.</p>
                    <p>Have an upcoming AI or full-stack project? You can reach us anytime at <a href="mailto:brixellabs@gmail.com" style="color: #38bdf8;">brixellabs@gmail.com</a>.</p>
                </div>
                <div class="footer">
                    <p style="margin: 0 0 6px 0;"><strong>BrixelLabs</strong> · Tech &amp; AI Solutions</p>
                    <p style="margin: 0 0 6px 0;">You are receiving this because you subscribed to BrixelLabs Engineering Insights.</p>
                    <p style="margin: 0;"><a href="https://brixellabs.com/privacy-policy" style="color: #94a3b8; text-decoration: underline;">Privacy Policy</a> · <a href="https://brixellabs.com/unsubscribe?email={quoted_sub_email}" style="color: #38bdf8; text-decoration: underline;">Unsubscribe Instantly</a></p>
                </div>
            </div>
        </body>
        </html>
        """
        sub_plain = f"Welcome to BrixelLabs Engineering Insights!\nThank you for subscribing to our updates on AI, Machine Learning, and Full-Stack Engineering.\n\nBrixelLabs · Tech & AI Solutions\nTo unsubscribe: https://brixellabs.com/unsubscribe?email={quoted_sub_email}"
        try:
            send_mail_universal(
                subject=sub_subject,
                message=sub_plain,
                from_email=from_email,
                recipient_list=[subscriber.email],
                html_message=sub_html
            )
            print(f"[EMAIL] Welcome newsletter email sent to subscriber: {subscriber.email}")
        except Exception as e:
            logger.error(f"Failed to send newsletter welcome email: {str(e)}")


def send_newsletter_welcome_async(subscriber):
    thread = threading.Thread(target=_send_newsletter_emails_sync, args=(subscriber,))
    thread.daemon = True
    thread.start()


