"""
Normalization, duplicate detection, suppression check, and audit helpers for the
BrixelLabs Outreach data foundation.
Reuses existing Inquiry, CRMLead, and CRMClient records — never auto-merges.
"""

import re
import uuid
from urllib.parse import urlparse

from django.core.exceptions import ValidationError


def normalize_email(raw_email):
    """Return lowercased, trimmed email or raise ValidationError if invalid."""
    val = str(raw_email or '').strip().lower()
    if not val or '@' not in val or len(val) > 254:
        raise ValidationError('A valid email address (max 254 characters) is required.')
    local, _, domain = val.partition('@')
    if not local or not domain or '.' not in domain or ' ' in val:
        raise ValidationError('A valid email address is required.')
    return val


def normalize_domain(raw_domain_or_url):
    """
    Normalize a domain or URL to a clean lowercase hostname without scheme,
    leading 'www.', path, query, fragment, port, or trailing dot.
    Returns '' for empty input.
    """
    raw = str(raw_domain_or_url or '').strip().lower()
    if not raw:
        return ''
    if '://' not in raw:
        raw = 'https://' + raw
    parsed = urlparse(raw)
    host = (parsed.hostname or '').strip().lower().rstrip('.')
    if host.startswith('www.'):
        host = host[4:]
    if not host or ' ' in host:
        return ''
    return host[:255]


def normalize_company_name(raw_name):
    """Normalize company name for duplicate checks (lowercase, collapsed spaces)."""
    return re.sub(r'\s+', ' ', str(raw_name or '').strip().lower())[:255]


def normalize_tags(raw_tags, max_tags=25, max_len=40):
    """Deduplicate and normalize a list of tag strings safely."""
    if raw_tags is None:
        return []
    if not isinstance(raw_tags, (list, tuple)):
        raise ValidationError('Tags must be provided as a list of strings.')
    cleaned = []
    seen = set()
    for item in raw_tags:
        tag = re.sub(r'\s+', ' ', str(item or '').strip().lower())[:max_len]
        if tag and tag not in seen:
            seen.add(tag)
            cleaned.append(tag)
        if len(cleaned) >= max_tags:
            break
    return cleaned


def is_email_suppressed(raw_email):
    """
    Returns True if the normalized email has an active OutreachSuppression record.
    Fail-safe: returns False only if email is empty/unparseable or no active suppression exists.
    """
    val = str(raw_email or '').strip().lower()
    if not val or '@' not in val:
        return False
    from .models import OutreachSuppression
    return OutreachSuppression.objects.filter(email_normalized=val, is_active=True).exists()


def find_duplicate_prospects(email='', domain='', company_name='', exclude_id=None):
    """
    Detect duplicate/overlapping prospects and existing CRM records WITHOUT auto-merging.
    Checks:
      - exact_prospect: OutreachProspect matching normalized email
      - potential_prospects: OutreachProspect matching normalized domain or company name
      - existing_inquiries: non-deleted Inquiry matching normalized email
      - existing_leads: CRMLead matching normalized email
      - existing_clients: CRMClient matching normalized email
      - suppressed: active OutreachSuppression matching normalized email
    """
    from .models import CRMClient, CRMLead, Inquiry, OutreachProspect, OutreachSuppression

    norm_email = str(email or '').strip().lower()
    norm_domain = normalize_domain(domain)
    norm_company = normalize_company_name(company_name)

    prospect_qs = OutreachProspect.objects.all()
    if exclude_id:
        prospect_qs = prospect_qs.exclude(pk=exclude_id)

    exact_prospect = None
    if norm_email:
        exact_prospect = prospect_qs.filter(email_normalized=norm_email).first()

    potential_prospects = []
    if norm_domain or norm_company:
        from django.db.models import Q
        q_filter = Q()
        if norm_domain:
            q_filter |= Q(company__domain_normalized=norm_domain)
        if norm_company:
            q_filter |= Q(company__name_normalized=norm_company) | Q(company_name__iexact=company_name.strip())
        pot_qs = prospect_qs.filter(q_filter)
        if exact_prospect:
            pot_qs = pot_qs.exclude(pk=exact_prospect.pk)
        potential_prospects = list(pot_qs.order_by('-created_at')[:10])

    existing_inquiries = list(
        Inquiry.objects.filter(email__iexact=norm_email, is_deleted=False).order_by('-created_at')[:5]
    ) if norm_email else []
    existing_leads = list(
        CRMLead.objects.filter(email__iexact=norm_email).order_by('-created_at')[:5]
    ) if norm_email else []
    existing_clients = list(
        CRMClient.objects.filter(email__iexact=norm_email).order_by('-created_at')[:5]
    ) if norm_email else []
    suppressed = bool(
        norm_email and OutreachSuppression.objects.filter(email_normalized=norm_email, is_active=True).exists()
    )

    match_type = None
    if exact_prospect:
        match_type = 'exact'
    elif existing_clients or existing_leads or existing_inquiries or potential_prospects:
        match_type = 'potential'

    return {
        'match_type': match_type,
        'exact_prospect': exact_prospect,
        'potential_prospects': potential_prospects,
        'existing_inquiries': existing_inquiries,
        'existing_leads': existing_leads,
        'existing_clients': existing_clients,
        'suppressed': suppressed,
    }


AUDIT_REDACTED_TOKENS = (
    'password', 'passwd', 'secret', 'api_key', 'apikey', 'token',
    'authorization', 'auth_header', 'cookie', 'private_key', 'bearer',
    'client_secret', 'webhook_secret', 'app_password',
)
AUDIT_DISALLOWED_CONTENT_KEYS = (
    'body', 'body_text', 'body_html', 'html', 'raw_email', 'message_body', 'email_content',
)


def sanitize_audit_metadata(metadata):
    """Recursively redact secret keys and strip full email content before persisting audit metadata."""
    if not isinstance(metadata, dict):
        return {}
    cleaned = {}
    for k, v in metadata.items():
        key_str = str(k)
        kl = key_str.lower()
        if any(tok in kl for tok in AUDIT_REDACTED_TOKENS):
            cleaned[key_str] = '[REDACTED]'
        elif kl in AUDIT_DISALLOWED_CONTENT_KEYS:
            cleaned[key_str] = '[OMITTED_CONTENT]'
        elif isinstance(v, dict):
            cleaned[key_str] = sanitize_audit_metadata(v)
        elif isinstance(v, str) and len(v) > 300:
            cleaned[key_str] = v[:300] + '...[truncated]'
        else:
            cleaned[key_str] = v
    return cleaned


def record_outreach_audit(
    action,
    summary,
    actor='System',
    prospect=None,
    campaign=None,
    sequence=None,
    lead=None,
    client=None,
    metadata=None,
):
    """Create an append-only OutreachAuditEvent with secret-redacted safe metadata only."""
    from .models import OutreachAuditEvent

    safe_meta = sanitize_audit_metadata(metadata)
    safe_summary = str(summary or '')[:1000]
    return OutreachAuditEvent.objects.create(
        id=f"oaud-{uuid.uuid4().hex[:10]}",
        action=str(action or 'event')[:64],
        summary=safe_summary,
        actor=str(actor or 'System')[:128],
        prospect=prospect,
        campaign=campaign,
        sequence=sequence,
        lead=lead,
        client=client,
        metadata=safe_meta,
    )

