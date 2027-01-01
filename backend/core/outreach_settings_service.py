"""
Outreach Global Settings, Anti-Spam Safeguards, DNS (SPF/DKIM/DMARC) Checker,
Webhook Health, and Retention/Export Controls Service.

Safety & compliance guarantees:
- Zero database migration: stores non-secret policy config in SiteSetting['outreach_settings'].
- Strictly refuses secret keys (passwords, API keys, OAuth tokens, client secrets, private keys).
- Mandatory anti-spam safeguards are LOCKED ON and cannot be disabled:
  auto_suppress_unsubscribe, include_unsubscribe_header, hard_bounce_auto_block,
  complaint_auto_suppress, export_require_audit_log.
- Hard rate-cap ceilings prevent bypassing provider limits:
  daily_send_cap (1..500), per_minute_cap (1..30), min_gap_seconds (10..3600).
- SPF / DKIM / DMARC status is ONLY marked 'verified' when an actual DNS TXT check
  runs and confirms a syntactically valid record (never trusted from manual UI toggle).
- Zero fabricated health or DNS results when DNS lookup is unavailable or fails.
"""

import copy
import os
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db.models import Count, Max, Q
from django.utils import timezone

from .crm_settings_audit_views import _has_forbidden_secret_key
from .models import (
    OutreachAuditEvent,
    OutreachSuppression,
    OutreachWebhookEvent,
    SiteSetting,
)
from .outreach_utils import record_outreach_audit
from .serializers import sanitize_text

OUTREACH_SETTINGS_KEY = 'outreach_settings'

DOMAIN_REGEX = re.compile(r'^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*\.[a-z]{2,63}$')
SELECTOR_REGEX = re.compile(r'^[a-z0-9][a-z0-9._-]{0,62}$')

LOCKED_SAFE_TRUE_FLAGS = (
    ('suppression', 'auto_suppress_unsubscribe'),
    ('suppression', 'include_unsubscribe_header'),
    ('bounce_handling', 'hard_bounce_auto_block'),
    ('bounce_handling', 'complaint_auto_suppress'),
    ('retention_export', 'export_require_audit_log'),
)

DEFAULT_OUTREACH_SETTINGS = {
    'sending_window': {
        'timezone': 'Asia/Karachi',
        'start_hour': 9,
        'end_hour': 18,
        'sending_days': [0, 1, 2, 3, 4],  # Mon-Fri
        'respect_recipient_timezone': True,
    },
    'rate_limits': {
        'daily_send_cap': 25,
        'per_minute_cap': 5,
        'min_gap_seconds': 60,
        'max_retries': 3,
    },
    'campaign_approvals': {
        'require_campaign_approval': True,
        'allow_self_approval': False,
        'require_test_send_before_launch': True,
    },
    'stop_defaults': {
        'stop_on_reply': True,
        'stop_on_out_of_office': False,
        'stop_on_unsubscribe': True,
        'stop_on_hard_bounce': True,
        'stop_on_complaint': True,
    },
    'suppression': {
        'auto_suppress_unsubscribe': True,   # LOCKED
        'include_unsubscribe_header': True,  # LOCKED
        'suppress_existing_clients_from_cold': True,
        'unsubscribe_footer_text': 'Reply "unsubscribe" or use the unsubscribe link to stop receiving emails from BrixelLabs.',
    },
    'bounce_handling': {
        'hard_bounce_auto_block': True,      # LOCKED
        'complaint_auto_suppress': True,     # LOCKED
        'soft_bounce_max_retries': 3,
        'bounce_pause_threshold_pct': 5,
    },
    'tracking': {
        'track_opens': False,   # Safe default OFF
        'track_clicks': False,  # Safe default OFF
        'opens_caveat': (
            'Open tracking is optional and OFF by default. Opens are estimates only — NOT proof of reading '
            '(distorted by Apple Mail Privacy Protection and corporate scanners).'
        ),
    },
    'retention_export': {
        'retention_days_email_metadata': 365,
        'retention_days_webhook_events': 90,
        'retention_days_audit_logs': 730,
        'export_allowed_roles': ['admin', 'sales'],
        'export_include_pii_emails': False,
        'export_require_audit_log': True,    # LOCKED
    },
    'dns_verification': {
        'domain': '',
        'dkim_selector': 'default',
        'spf': {'status': 'not_checked', 'verified': False, 'record': '', 'warnings': [], 'checked_at': None},
        'dkim': {'status': 'not_checked', 'verified': False, 'record': '', 'warnings': [], 'checked_at': None},
        'dmarc': {'status': 'not_checked', 'verified': False, 'record': '', 'warnings': [], 'checked_at': None},
        'last_checked_at': None,
    },
}

VALID_EXPORT_ROLES = ('admin', 'sales')


class SettingsValidationError(Exception):
    pass


def _deep_merge(defaults, stored):
    out = copy.deepcopy(defaults)
    if not isinstance(stored, dict):
        return out
    for k, v in stored.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge(out[k], v)
        elif k in out:
            out[k] = copy.deepcopy(v)
    return out


def _detect_secret_key(obj, prefix=''):
    bad = _has_forbidden_secret_key(obj)
    if bad:
        return bad
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if any(tok in kl for tok in ('client_secret', 'app_password', 'oauth_token', 'imap_password', 'private_key', 'bearer', 'api_key', 'webhook_secret')):
                return f'{prefix}{k}'
            if isinstance(v, dict):
                nested = _detect_secret_key(v, f'{prefix}{k}.')
                if nested:
                    return nested
    return None


def load_outreach_settings():
    row = SiteSetting.objects.filter(pk=OUTREACH_SETTINGS_KEY).first()
    stored = row.value if (row and isinstance(row.value, dict)) else {}
    merged = _deep_merge(DEFAULT_OUTREACH_SETTINGS, stored)
    # Enforce mandatory locked safeguards even if DB was manually edited
    for section, key in LOCKED_SAFE_TRUE_FLAGS:
        merged[section][key] = True
    # Enforce read-only caveat
    merged['tracking']['opens_caveat'] = DEFAULT_OUTREACH_SETTINGS['tracking']['opens_caveat']
    return merged, (row.updated_at.isoformat() if row and row.updated_at else None)


def get_allowed_export_roles():
    """Return server-enforced roles permitted to export Outreach reports CSV."""
    cfg, _ = load_outreach_settings()
    raw = cfg.get('retention_export', {}).get('export_allowed_roles') or ['admin', 'sales']
    roles = [r for r in raw if r in VALID_EXPORT_ROLES]
    if 'admin' not in roles:
        roles.insert(0, 'admin')
    return tuple(roles)


def _as_int(value, field_label, min_val, max_val):
    if isinstance(value, bool):
        raise SettingsValidationError(f'{field_label} must be an integer between {min_val} and {max_val}.')
    try:
        num = int(value)
    except (TypeError, ValueError):
        raise SettingsValidationError(f'{field_label} must be an integer between {min_val} and {max_val}.')
    if num < min_val or num > max_val:
        raise SettingsValidationError(f'{field_label} must be between {min_val} and {max_val} (got {num}).')
    return num


def _as_bool(value, field_label):
    if not isinstance(value, bool):
        raise SettingsValidationError(f'{field_label} must be a boolean (true/false).')
    return value


def validate_and_merge_settings(current, payload):
    """
    Validate incoming settings patch against strict anti-spam & compliance bounds.
    Returns (updated_dict, changed_fields_list).
    """
    if not isinstance(payload, dict):
        raise SettingsValidationError('Settings payload must be a JSON object.')

    bad_secret = _detect_secret_key(payload)
    if bad_secret:
        raise SettingsValidationError(
            f"Refused to store sensitive credential field '{bad_secret}' in database. Configure secrets in environment variables only."
        )

    updated = copy.deepcopy(current)
    changes = []

    def _set(section, key, new_val):
        old_val = updated[section][key]
        if old_val != new_val:
            updated[section][key] = new_val
            changes.append(f'{section}.{key}: {old_val!r} -> {new_val!r}')

    # 1. Sending Window & Timezone
    sw = payload.get('sending_window')
    if sw is not None:
        if not isinstance(sw, dict):
            raise SettingsValidationError('sending_window must be an object.')
        start_h = _as_int(sw.get('start_hour', updated['sending_window']['start_hour']), 'start_hour', 0, 23)
        end_h = _as_int(sw.get('end_hour', updated['sending_window']['end_hour']), 'end_hour', 1, 24)
        if end_h <= start_h:
            raise SettingsValidationError('sending_window.end_hour must be greater than start_hour.')
        _set('sending_window', 'start_hour', start_h)
        _set('sending_window', 'end_hour', end_h)
        if 'timezone' in sw:
            tz_name = str(sw['timezone'] or '').strip()
            try:
                ZoneInfo(tz_name)
            except (ZoneInfoNotFoundError, KeyError, ValueError):
                raise SettingsValidationError(f"Invalid IANA timezone '{tz_name}'.")
            _set('sending_window', 'timezone', tz_name)
        if 'sending_days' in sw:
            days = sw['sending_days']
            if not isinstance(days, list) or not days:
                raise SettingsValidationError('sending_window.sending_days must be a non-empty list of weekday numbers (0=Mon..6=Sun).')
            cleaned_days = sorted({ _as_int(d, 'sending_day', 0, 6) for d in days })
            _set('sending_window', 'sending_days', cleaned_days)
        if 'respect_recipient_timezone' in sw:
            _set('sending_window', 'respect_recipient_timezone', _as_bool(sw['respect_recipient_timezone'], 'respect_recipient_timezone'))

    # 2. Daily / Per-Minute Rate Limits (hard anti-spam ceilings)
    rl = payload.get('rate_limits')
    if rl is not None:
        if not isinstance(rl, dict):
            raise SettingsValidationError('rate_limits must be an object.')
        if 'daily_send_cap' in rl:
            _set('rate_limits', 'daily_send_cap', _as_int(rl['daily_send_cap'], 'daily_send_cap', 1, 500))
        if 'per_minute_cap' in rl:
            _set('rate_limits', 'per_minute_cap', _as_int(rl['per_minute_cap'], 'per_minute_cap', 1, 30))
        if 'min_gap_seconds' in rl:
            _set('rate_limits', 'min_gap_seconds', _as_int(rl['min_gap_seconds'], 'min_gap_seconds', 10, 3600))
        if 'max_retries' in rl:
            _set('rate_limits', 'max_retries', _as_int(rl['max_retries'], 'max_retries', 0, 5))

    # 3. Campaign Approvals
    ca = payload.get('campaign_approvals')
    if ca is not None:
        if not isinstance(ca, dict):
            raise SettingsValidationError('campaign_approvals must be an object.')
        for k in ('require_campaign_approval', 'allow_self_approval', 'require_test_send_before_launch'):
            if k in ca:
                _set('campaign_approvals', k, _as_bool(ca[k], f'campaign_approvals.{k}'))

    # 4. Stop-on-Reply Defaults (mandatory compliance stops cannot be disabled)
    sd = payload.get('stop_defaults')
    if sd is not None:
        if not isinstance(sd, dict):
            raise SettingsValidationError('stop_defaults must be an object.')
        for locked_k in ('stop_on_unsubscribe', 'stop_on_hard_bounce', 'stop_on_complaint'):
            if locked_k in sd and sd[locked_k] is not True:
                raise SettingsValidationError(f"Anti-spam safeguard '{locked_k}' cannot be disabled.")
        for k in ('stop_on_reply', 'stop_on_out_of_office'):
            if k in sd:
                _set('stop_defaults', k, _as_bool(sd[k], f'stop_defaults.{k}'))

    # 5. Suppression / Unsubscribe Controls
    sp = payload.get('suppression')
    if sp is not None:
        if not isinstance(sp, dict):
            raise SettingsValidationError('suppression must be an object.')
        for locked_k in ('auto_suppress_unsubscribe', 'include_unsubscribe_header'):
            if locked_k in sp and sp[locked_k] is not True:
                raise SettingsValidationError(f"Anti-spam safeguard '{locked_k}' cannot be disabled.")
        if 'suppress_existing_clients_from_cold' in sp:
            _set('suppression', 'suppress_existing_clients_from_cold', _as_bool(sp['suppress_existing_clients_from_cold'], 'suppress_existing_clients_from_cold'))
        if 'unsubscribe_footer_text' in sp:
            txt = sanitize_text(sp['unsubscribe_footer_text'], 500)
            if not txt:
                raise SettingsValidationError('unsubscribe_footer_text cannot be empty.')
            _set('suppression', 'unsubscribe_footer_text', txt)

    # 6. Bounce & Complaint Handling
    bh = payload.get('bounce_handling')
    if bh is not None:
        if not isinstance(bh, dict):
            raise SettingsValidationError('bounce_handling must be an object.')
        for locked_k in ('hard_bounce_auto_block', 'complaint_auto_suppress'):
            if locked_k in bh and bh[locked_k] is not True:
                raise SettingsValidationError(f"Anti-spam safeguard '{locked_k}' cannot be disabled.")
        if 'soft_bounce_max_retries' in bh:
            _set('bounce_handling', 'soft_bounce_max_retries', _as_int(bh['soft_bounce_max_retries'], 'soft_bounce_max_retries', 1, 5))
        if 'bounce_pause_threshold_pct' in bh:
            _set('bounce_handling', 'bounce_pause_threshold_pct', _as_int(bh['bounce_pause_threshold_pct'], 'bounce_pause_threshold_pct', 1, 25))

    # 7. Optional Tracking (OFF by default)
    tr = payload.get('tracking')
    if tr is not None:
        if not isinstance(tr, dict):
            raise SettingsValidationError('tracking must be an object.')
        for k in ('track_opens', 'track_clicks'):
            if k in tr:
                _set('tracking', k, _as_bool(tr[k], f'tracking.{k}'))

    # 8. Retention & Export Controls
    re_cfg = payload.get('retention_export')
    if re_cfg is not None:
        if not isinstance(re_cfg, dict):
            raise SettingsValidationError('retention_export must be an object.')
        if 'export_require_audit_log' in re_cfg and re_cfg['export_require_audit_log'] is not True:
            raise SettingsValidationError("Compliance safeguard 'export_require_audit_log' cannot be disabled.")
        if 'retention_days_email_metadata' in re_cfg:
            _set('retention_export', 'retention_days_email_metadata', _as_int(re_cfg['retention_days_email_metadata'], 'retention_days_email_metadata', 30, 1095))
        if 'retention_days_webhook_events' in re_cfg:
            _set('retention_export', 'retention_days_webhook_events', _as_int(re_cfg['retention_days_webhook_events'], 'retention_days_webhook_events', 14, 365))
        if 'retention_days_audit_logs' in re_cfg:
            _set('retention_export', 'retention_days_audit_logs', _as_int(re_cfg['retention_days_audit_logs'], 'retention_days_audit_logs', 365, 3650))
        if 'export_include_pii_emails' in re_cfg:
            _set('retention_export', 'export_include_pii_emails', _as_bool(re_cfg['export_include_pii_emails'], 'export_include_pii_emails'))
        if 'export_allowed_roles' in re_cfg:
            roles = re_cfg['export_allowed_roles']
            if not isinstance(roles, list) or not roles:
                raise SettingsValidationError('export_allowed_roles must be a non-empty list.')
            invalid = [r for r in roles if r not in VALID_EXPORT_ROLES]
            if invalid:
                raise SettingsValidationError(f"Unsupported export role(s): {', '.join(map(str, invalid))}. Allowed: admin, sales.")
            cleaned_roles = sorted(set(roles) | {'admin'})
            _set('retention_export', 'export_allowed_roles', cleaned_roles)

    # Reject manual spoofing of dns_verification.*.verified via settings PUT/PATCH
    if 'dns_verification' in payload:
        raise SettingsValidationError(
            'DNS verification status cannot be set manually. Use POST /api/crm/outreach/settings/check-dns/ to run an actual DNS check.'
        )

    return updated, changes


def save_outreach_settings(data):
    obj, _ = SiteSetting.objects.update_or_create(
        key=OUTREACH_SETTINGS_KEY,
        defaults={
            'value': data,
            'description': 'Non-secret global Outreach policy, rate caps, anti-spam safeguards, DNS check results, and retention controls.',
        },
    )
    return obj.updated_at.isoformat()


def _default_dns_txt_resolver(hostname):
    """Query TXT records using dnspython with strict timeout. Returns (records_list, error_code_or_None)."""
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        return [], 'resolver_unavailable'

    resolver = dns.resolver.Resolver()
    resolver.timeout = 2.5
    resolver.lifetime = 3.5
    try:
        answers = resolver.resolve(hostname, 'TXT')
        records = []
        for rdata in answers:
            txt = ''.join(part.decode('utf-8', errors='replace') if isinstance(part, bytes) else str(part) for part in rdata.strings)
            records.append(txt.strip())
        return records, None
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return [], None
    except (dns.exception.Timeout, dns.resolver.NoNameservers, Exception):
        return [], 'lookup_failed'


def _evaluate_spf(records, err):
    if err == 'resolver_unavailable':
        return {'status': 'check_unavailable', 'verified': False, 'record': '', 'warnings': ['DNS resolver library unavailable on server.']}
    if err == 'lookup_failed':
        return {'status': 'lookup_failed', 'verified': False, 'record': '', 'warnings': ['DNS TXT lookup failed or timed out.']}
    spf_recs = [r for r in records if r.lower().startswith('v=spf1')]
    if not spf_recs:
        return {'status': 'missing', 'verified': False, 'record': '', 'warnings': ['No v=spf1 TXT record found on domain.']}
    if len(spf_recs) > 1:
        return {'status': 'invalid', 'verified': False, 'record': spf_recs[0][:255], 'warnings': [f'Multiple SPF records detected ({len(spf_recs)}). RFC 7208 permits only one.']}
    rec = spf_recs[0]
    warnings = []
    if '+all' in rec.lower():
        return {'status': 'invalid', 'verified': False, 'record': rec[:255], 'warnings': ['SPF uses +all (allows any server). Use ~all or -all.']}
    if '~all' not in rec.lower() and '-all' not in rec.lower():
        warnings.append('SPF does not end with ~all or -all qualifier.')
    return {'status': 'verified', 'verified': True, 'record': rec[:255], 'warnings': warnings}


def _evaluate_dkim(records, err):
    if err == 'resolver_unavailable':
        return {'status': 'check_unavailable', 'verified': False, 'record': '', 'warnings': ['DNS resolver library unavailable on server.']}
    if err == 'lookup_failed':
        return {'status': 'lookup_failed', 'verified': False, 'record': '', 'warnings': ['DNS TXT lookup failed or timed out.']}
    dkim_recs = [r for r in records if 'v=dkim1' in r.lower() or 'p=' in r.lower()]
    if not dkim_recs:
        return {'status': 'missing', 'verified': False, 'record': '', 'warnings': ['No DKIM TXT record found for this selector.']}
    rec = dkim_recs[0]
    p_match = re.search(r'(?:^|;\s*)p=([^;\s]*)', rec, flags=re.IGNORECASE)
    if not p_match or not p_match.group(1):
        return {'status': 'invalid', 'verified': False, 'record': rec[:255], 'warnings': ['DKIM record has an empty/revoked public key (p=).']}
    warnings = []
    if 'v=dkim1' not in rec.lower():
        warnings.append('DKIM record missing explicit v=DKIM1 tag (recommended).')
    return {'status': 'verified', 'verified': True, 'record': rec[:255], 'warnings': warnings}


def _evaluate_dmarc(records, err):
    if err == 'resolver_unavailable':
        return {'status': 'check_unavailable', 'verified': False, 'record': '', 'warnings': ['DNS resolver library unavailable on server.']}
    if err == 'lookup_failed':
        return {'status': 'lookup_failed', 'verified': False, 'record': '', 'warnings': ['DNS TXT lookup failed or timed out.']}
    dmarc_recs = [r for r in records if r.lower().startswith('v=dmarc1')]
    if not dmarc_recs:
        return {'status': 'missing', 'verified': False, 'record': '', 'warnings': ['No v=DMARC1 TXT record found on _dmarc.<domain>.']}
    rec = dmarc_recs[0]
    warnings = []
    if re.search(r'(?:^|;\s*)p=none(?:\s*;|$)', rec, flags=re.IGNORECASE):
        warnings.append('DMARC policy is p=none (monitoring only). Consider p=quarantine or p=reject after warm-up.')
    if 'rua=' not in rec.lower():
        warnings.append('DMARC has no rua= aggregate reporting address.')
    return {'status': 'verified', 'verified': True, 'record': rec[:255], 'warnings': warnings}


def run_dns_auth_check(domain, dkim_selector='default', actor='System', dns_resolver=None):
    """
    Execute real SPF, DKIM, and DMARC TXT checks and persist verified results ONLY
    when actually checked. `dns_resolver` allows deterministic mocking in tests.
    """
    clean_domain = str(domain or '').strip().lower().rstrip('.')
    if clean_domain.startswith(('http://', 'https://')):
        clean_domain = clean_domain.split('://', 1)[1].split('/', 1)[0]
    if clean_domain.startswith('www.'):
        clean_domain = clean_domain[4:]
    if not DOMAIN_REGEX.match(clean_domain):
        raise SettingsValidationError(f"Invalid domain '{clean_domain}'. Enter a bare domain like mail.brixellabs.com.")

    clean_selector = str(dkim_selector or 'default').strip().lower()
    if not SELECTOR_REGEX.match(clean_selector):
        raise SettingsValidationError(f"Invalid DKIM selector '{clean_selector}'.")

    resolve_fn = dns_resolver or _default_dns_txt_resolver
    now_iso = timezone.now().isoformat()

    spf_recs, spf_err = resolve_fn(clean_domain)
    dkim_recs, dkim_err = resolve_fn(f'{clean_selector}._domainkey.{clean_domain}')
    dmarc_recs, dmarc_err = resolve_fn(f'_dmarc.{clean_domain}')

    spf_res = {**_evaluate_spf(spf_recs, spf_err), 'checked_at': now_iso}
    dkim_res = {**_evaluate_dkim(dkim_recs, dkim_err), 'checked_at': now_iso}
    dmarc_res = {**_evaluate_dmarc(dmarc_recs, dmarc_err), 'checked_at': now_iso}

    current, _ = load_outreach_settings()
    current['dns_verification'] = {
        'domain': clean_domain,
        'dkim_selector': clean_selector,
        'spf': spf_res,
        'dkim': dkim_res,
        'dmarc': dmarc_res,
        'last_checked_at': now_iso,
    }
    save_outreach_settings(current)

    record_outreach_audit(
        action='dns_auth_checked',
        summary=(
            f"DNS check on {clean_domain} (selector={clean_selector}): "
            f"SPF={spf_res['status']}, DKIM={dkim_res['status']}, DMARC={dmarc_res['status']}."
        ),
        actor=actor,
        metadata={'domain': clean_domain, 'selector': clean_selector},
    )
    return current['dns_verification']


def get_webhook_health_summary():
    """Live masked webhook health snapshot strictly from OutreachWebhookEvent & env flags."""
    rows = list(
        OutreachWebhookEvent.objects.values('provider').annotate(
            total=Count('id'),
            processed=Count('id', filter=Q(processing_status='processed')),
            ignored_duplicate=Count('id', filter=Q(processing_status='ignored_duplicate')),
            failed=Count('id', filter=Q(processing_status='failed')),
            rejected_signature=Count('id', filter=Q(processing_status='rejected_signature')),
            last_received_at=Max('received_at'),
        ).order_by('provider')
    )
    providers_health = [
        {
            'provider': r['provider'],
            'total': int(r['total'] or 0),
            'processed': int(r['processed'] or 0),
            'ignored_duplicate': int(r['ignored_duplicate'] or 0),
            'failed': int(r['failed'] or 0),
            'rejected_signature': int(r['rejected_signature'] or 0),
            'last_received_at': r['last_received_at'].isoformat() if r['last_received_at'] else None,
            'status': (
                'degraded'
                if (r['failed'] or 0) > 0 or (r['rejected_signature'] or 0) > 0
                else ('healthy' if (r['processed'] or 0) > 0 else 'idle')
            ),
        }
        for r in rows
    ]
    recent_failures = list(
        OutreachWebhookEvent.objects.filter(processing_status__in=('failed', 'rejected_signature'))
        .order_by('-received_at')
        .values('id', 'provider', 'event_type', 'processing_status', 'error_message', 'received_at')[:10]
    )
    for f in recent_failures:
        if f['received_at']:
            f['received_at'] = f['received_at'].isoformat()

    return {
        'calcom_webhook_secret_configured': bool((os.environ.get('CALCOM_WEBHOOK_SECRET') or '').strip()),
        'email_webhook_secret_configured': bool((os.environ.get('OUTREACH_WEBHOOK_SECRET') or '').strip()),
        'providers': providers_health,
        'recent_failures': recent_failures,
        'active_suppressions_count': OutreachSuppression.objects.filter(is_active=True).count(),
        'credentials_masked': True,
    }


def get_settings_audit_entries(limit=25):
    qs = OutreachAuditEvent.objects.filter(
        action__in=('settings_updated', 'dns_auth_checked', 'report_exported', 'suppression_added')
    ).order_by('-created_at')[:limit]
    return [
        {
            'id': e.id,
            'action': e.action,
            'summary': e.summary,
            'actor': e.actor,
            'created_at': e.created_at.isoformat(),
        }
        for e in qs
    ]

