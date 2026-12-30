"""
CRM Activity Logs (append-only, filterable, masked) & CRM Settings API.
- Strictly CRM Admin only ('activity' and 'settings' sections in ROLE_ACCESS_MATRIX).
- Zero database migration required: reuses existing append-only AuditLog and SiteSetting ('crm_config').
- Preserves all existing public SiteSetting keys.
- Never stores secrets, passwords, API keys, tokens, or webhook secrets in the database.
- Shows live masked connection status read from environment variables only.
"""

import os
import re
from datetime import datetime, time as dt_time

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasCRMSectionAccess, ROLE_ACCESS_MATRIX
from .crm_views import _get_client_ip
from .emails import get_email_integration_status
from .logging_filters import REDACTION_PATTERNS
from .models import AuditLog, SiteSetting
from .serializers import EMAIL_REGEX, sanitize_text

CRM_SETTINGS_KEY = 'crm_config'

CATEGORY_KEYWORDS = {
    'inquiries': ['Inquiry', 'Spam Inquiry'],
    'leads': ['Lead'],
    'clients': ['Client'],
    'notes': ['Note'],
    'proposals': ['Proposal', 'Deal'],
    'emails': ['Email'],
    'consultations': ['Consultation'],
    'projects': ['Project'],
    'invoices': ['Invoice', 'Payment'],
    'tasks': ['Task'],
    'automations': ['Automation'],
    'reports': ['Report'],
    'settings': ['Setting', 'Permission', 'Role'],
    'auth': ['Login', 'Logout', '2FA', 'Password', 'Auth'],
}

HEX_COLOR_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
FORBIDDEN_SECRET_KEYS = {
    'password', 'passwd', 'secret', 'api_key', 'apikey', 'token',
    'access_token', 'refresh_token', 'webhook_secret', 'smtp_password',
    'resend_api_key', 'brevo_api_key', 'private_key', 'calcom_api_key',
    'database_url', 'secret_key', 'cvv', 'card_number',
}

DEFAULT_CRM_CONFIG = {
    'company': {
        'name': 'BrixelLabs',
        'tagline': 'Design · Build · Automate',
        'website': 'https://www.brixellabs.com/',
        'email': 'brixellabs@gmail.com',
        'phone': '+92 344 9254864',
        'address': 'Faisalabad, Punjab, Pakistan',
        'timezone': 'Asia/Karachi',
    },
    'branding': {
        'primary_color': '#0A1E2B',
        'accent_color': '#2DD8C9',
        'logo_url': '/logo.webp',
    },
    'email_signature': {
        'reply_to_email': 'brixellabs@gmail.com',
        'signature_text': 'BrixelLabs Engineering & AI Studio\nhttps://www.brixellabs.com/',
    },
    'calcom': {
        'booking_url': 'https://cal.com/brixellabs-mqdv2z',
        'default_event_slug': '',
    },
    'notifications': {
        'new_inquiry': True,
        'proposal_sent': True,
        'payment_received': True,
        'overdue_invoice': True,
        'task_deadline': True,
        'automation_failure': True,
    },
}


def redact_sensitive_text(text):
    """Masks any accidental secret, bearer token, DB URL, or card number before output."""
    val = str(text or '')
    for pattern, replacement in REDACTION_PATTERNS:
        val = pattern.sub(replacement, val)
    return val


def _has_forbidden_secret_key(obj):
    substrings = ('password', 'secret', 'api_key', 'apikey', 'private_key', 'webhook_secret', 'card_number', 'access_token', 'refresh_token', 'auth_token')
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower().strip()
            if kl in FORBIDDEN_SECRET_KEYS or any(sub in kl for sub in substrings):
                return str(k)
            found = _has_forbidden_secret_key(v)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _has_forbidden_secret_key(item)
            if found:
                return found
    return None


def _get_merged_crm_config():
    row = SiteSetting.objects.filter(pk=CRM_SETTINGS_KEY).first()
    stored = row.value if (row and isinstance(row.value, dict)) else {}
    merged = {}
    for section, defaults in DEFAULT_CRM_CONFIG.items():
        sec_val = stored.get(section) if isinstance(stored.get(section), dict) else {}
        merged[section] = {**defaults, **sec_val}
    return merged, (row.updated_at.isoformat() if row and row.updated_at else None)


def _get_masked_integration_status():
    """Returns truthful connection status from env vars without ever revealing secret values."""
    email_st = get_email_integration_status()
    cal_key = bool((os.environ.get('CALCOM_API_KEY') or '').strip())
    cal_wh = bool((os.environ.get('CALCOM_WEBHOOK_SECRET') or '').strip())
    turnstile = bool((os.environ.get('CLOUDFLARE_TURNSTILE_SECRET_KEY') or '').strip())
    db_engine = settings.DATABASES.get('default', {}).get('ENGINE', '').split('.')[-1] or 'unknown'
    return {
        'email_provider': {
            'configured': email_st['configured'],
            'provider': email_st.get('provider', 'none'),
            'sender': email_st.get('sender', ''),
            'reason': email_st.get('reason', ''),
            'credentials_masked': True,
            'storage': 'Environment variables only (not stored in database)',
        },
        'calcom_integration': {
            'api_key_configured': cal_key,
            'webhook_secret_configured': cal_wh,
            'configured': cal_key and cal_wh,
            'credentials_masked': True,
            'storage': 'Environment variables only (CALCOM_API_KEY, CALCOM_WEBHOOK_SECRET)',
        },
        'turnstile_bot_protection': {
            'configured': turnstile,
            'credentials_masked': True,
            'storage': 'Environment variable only (CLOUDFLARE_TURNSTILE_SECRET_KEY)',
        },
        'database': {
            'engine': db_engine,
            'credentials_masked': True,
        },
    }


def _validate_safe_url(raw_url, allow_relative=False, require_host_suffix=None):
    val = str(raw_url or '').strip()
    if not val:
        return ''
    if re.search(r'[\x00-\x1F\x7F]', val):
        raise ValueError("URL cannot contain control characters.")
    if allow_relative and val.startswith('/') and not val.startswith('//'):
        return val[:255]
    low = val.lower()
    if not (low.startswith('https://') or low.startswith('http://')):
        raise ValueError("URL must start with https:// or http://")
    if require_host_suffix:
        from urllib.parse import urlparse
        host = (urlparse(val).hostname or '').lower()
        if not (host == require_host_suffix or host.endswith('.' + require_host_suffix)):
            raise ValueError(f"URL host must belong to {require_host_suffix}.")
    return val[:500]


def _validate_and_merge_crm_config(existing, incoming):
    if not isinstance(incoming, dict):
        raise ValueError("Settings payload must be a JSON object.")

    forbidden_hit = _has_forbidden_secret_key(incoming)
    if forbidden_hit:
        raise ValueError(
            f"Secret/credential field '{forbidden_hit}' cannot be stored in the database. "
            "Configure secrets via environment variables instead."
        )

    updated = {k: dict(v) for k, v in existing.items()}
    changed_sections = []

    if 'company' in incoming:
        if not isinstance(incoming['company'], dict):
            raise ValueError("company must be an object.")
        c = incoming['company']
        if 'name' in c:
            name = sanitize_text(c['name'], 128)
            if len(name) < 2:
                raise ValueError("Company name must be at least 2 characters.")
            updated['company']['name'] = name
        if 'tagline' in c:
            updated['company']['tagline'] = sanitize_text(c['tagline'], 160)
        if 'website' in c:
            updated['company']['website'] = _validate_safe_url(c['website'])
        if 'email' in c:
            em = str(c['email'] or '').strip().lower()
            if em and (not EMAIL_REGEX.match(em) or len(em) > 254):
                raise ValueError("Invalid company email address.")
            updated['company']['email'] = em
        if 'phone' in c:
            updated['company']['phone'] = sanitize_text(c['phone'], 64)
        if 'address' in c:
            updated['company']['address'] = sanitize_text(c['address'], 255)
        if 'timezone' in c:
            tz_val = sanitize_text(c['timezone'], 64)
            import zoneinfo
            try:
                zoneinfo.ZoneInfo(tz_val)
            except Exception:
                raise ValueError(f"Invalid timezone '{tz_val}'.")
            updated['company']['timezone'] = tz_val
        changed_sections.append('company')

    if 'branding' in incoming:
        if not isinstance(incoming['branding'], dict):
            raise ValueError("branding must be an object.")
        b = incoming['branding']
        for key in ('primary_color', 'accent_color'):
            if key in b:
                col = str(b[key] or '').strip()
                if not HEX_COLOR_RE.match(col):
                    raise ValueError(f"{key} must be a valid hex color (#RRGGBB).")
                updated['branding'][key] = col.upper()
        if 'logo_url' in b:
            updated['branding']['logo_url'] = _validate_safe_url(b['logo_url'], allow_relative=True)
        changed_sections.append('branding')

    if 'email_signature' in incoming:
        if not isinstance(incoming['email_signature'], dict):
            raise ValueError("email_signature must be an object.")
        es = incoming['email_signature']
        if 'reply_to_email' in es:
            em = str(es['reply_to_email'] or '').strip().lower()
            if em and (not EMAIL_REGEX.match(em) or len(em) > 254):
                raise ValueError("Invalid reply_to_email address.")
            updated['email_signature']['reply_to_email'] = em
        if 'signature_text' in es:
            updated['email_signature']['signature_text'] = sanitize_text(es['signature_text'], 1000)
        changed_sections.append('email_signature')

    if 'calcom' in incoming:
        if not isinstance(incoming['calcom'], dict):
            raise ValueError("calcom must be an object.")
        cal = incoming['calcom']
        if 'booking_url' in cal:
            updated['calcom']['booking_url'] = _validate_safe_url(cal['booking_url'], require_host_suffix='cal.com')
        if 'default_event_slug' in cal:
            slug = re.sub(r'[^a-zA-Z0-9_-]', '', str(cal['default_event_slug'] or '').strip())[:64]
            updated['calcom']['default_event_slug'] = slug
        changed_sections.append('calcom')

    if 'notifications' in incoming:
        if not isinstance(incoming['notifications'], dict):
            raise ValueError("notifications must be an object.")
        n = incoming['notifications']
        for key in DEFAULT_CRM_CONFIG['notifications'].keys():
            if key in n:
                if not isinstance(n[key], bool):
                    raise ValueError(f"Notification preference '{key}' must be a boolean.")
                updated['notifications'][key] = n[key]
        changed_sections.append('notifications')

    return updated, changed_sections


class CRMAuditLogListView(APIView):
    """
    Append-only, filterable, secret-redacted CRM Activity Logs.
    Strictly CRM Admin only. Write methods are disabled (405 Method Not Allowed).
    """

    crm_section = 'activity'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        qs = AuditLog.objects.all().order_by('-timestamp', '-id')
        params = request.query_params
        tz = timezone.get_current_timezone()

        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(action__icontains=search)
                | Q(details__icontains=search)
                | Q(user__icontains=search)
            )

        category = (params.get('category') or '').strip().lower()
        if category and category != 'all' and category in CATEGORY_KEYWORDS:
            cat_q = Q()
            for kw in CATEGORY_KEYWORDS[category]:
                cat_q |= Q(action__icontains=kw)
            qs = qs.filter(cat_q)

        actor = (params.get('actor') or params.get('user') or '').strip()
        if actor:
            qs = qs.filter(user__iexact=actor)

        raw_from = (params.get('date_from') or '').strip()
        raw_to = (params.get('date_to') or '').strip()
        d_from = None
        d_to = None
        if raw_from:
            d_from = parse_date(raw_from)
            if not d_from:
                return Response({'detail': 'Invalid date_from format. Use YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)
        if raw_to:
            d_to = parse_date(raw_to)
            if not d_to:
                return Response({'detail': 'Invalid date_to format. Use YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)
        if d_from and d_to and d_to < d_from:
            return Response({'detail': 'date_to cannot be earlier than date_from.'}, status=status.HTTP_400_BAD_REQUEST)
        if d_from:
            qs = qs.filter(timestamp__gte=timezone.make_aware(datetime.combine(d_from, dt_time.min), tz))
        if d_to:
            qs = qs.filter(timestamp__lte=timezone.make_aware(datetime.combine(d_to, dt_time.max), tz))

        try:
            page = max(1, int(params.get('page') or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(params.get('page_size') or 25)))
        except (TypeError, ValueError):
            page_size = 25

        total_count = qs.count()
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * page_size
        items = qs[offset:offset + page_size]

        actors = sorted({
            a for a in AuditLog.objects.values_list('user', flat=True).distinct() if a
        })[:50]

        results = [
            {
                'id': log.id,
                'action': log.action,
                'details': redact_sensitive_text(log.details),
                'user': log.user,
                'ip_address': log.ip_address,
                'timestamp': log.timestamp.isoformat() if log.timestamp else None,
            }
            for log in items
        ]
        return Response({
            'append_only': True,
            'count': total_count,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'categories': list(CATEGORY_KEYWORDS.keys()),
            'actors': actors,
            'results': results,
        })


class CRMSettingsView(APIView):
    """
    Non-secret CRM Settings stored inside existing SiteSetting ('crm_config').
    Secrets remain exclusively in environment variables and are returned as masked status only.
    Strictly CRM Admin only.
    """

    crm_section = 'settings'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        config, updated_at = _get_merged_crm_config()
        return Response({
            'config': config,
            'updated_at': updated_at,
            'integrations': _get_masked_integration_status(),
            'permissions_matrix': ROLE_ACCESS_MATRIX,
            'security_posture': {
                'debug_mode': bool(settings.DEBUG),
                'session_cookie_httponly': bool(settings.SESSION_COOKIE_HTTPONLY),
                'csrf_cookie_httponly': bool(settings.CSRF_COOKIE_HTTPONLY),
                'x_frame_options': settings.X_FRAME_OPTIONS,
                'cors_allow_all_origins': bool(settings.CORS_ALLOW_ALL_ORIGINS),
                'jwt_rotate_refresh_tokens': bool(settings.SIMPLE_JWT.get('ROTATE_REFRESH_TOKENS')),
                'sensitive_log_filter_enabled': 'mask_sensitive_data' in settings.LOGGING.get('filters', {}),
            },
        })

    def patch(self, request):
        existing, _ = _get_merged_crm_config()
        try:
            updated, changed_sections = _validate_and_merge_crm_config(existing, request.data)
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        row, _ = SiteSetting.objects.update_or_create(
            key=CRM_SETTINGS_KEY,
            defaults={
                'value': updated,
                'description': 'CRM configuration (non-secret fields only; preserves legacy settings keys).',
            },
        )
        AuditLog.objects.create(
            action='CRM Settings Updated',
            details=f"Updated CRM settings sections: {', '.join(changed_sections) or 'none'}.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({
            'config': updated,
            'updated_at': row.updated_at.isoformat() if row.updated_at else None,
            'integrations': _get_masked_integration_status(),
            'changed_sections': changed_sections,
        })
