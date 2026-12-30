"""
Safe outbound email template rendering engine.
- Uses ONLY explicit {{ variable_name }} allowlisted substitution.
- Zero Django template engine execution, eval, or attribute traversal.
- Explicitly flags unknown/disallowed variables and missing required values.
"""

import html as html_lib
import re

SAFE_EMAIL_VARIABLES = (
    'recipient_name',
    'company_name',
    'service',
    'sender_name',
    'proposal_title',
    'proposal_total',
    'proposal_valid_until',
    'inquiry_id',
    'lead_stage',
)

VARIABLE_DESCRIPTIONS = {
    'recipient_name': 'Contact or client name',
    'company_name': 'Client or lead company name',
    'service': 'Requested or active service',
    'sender_name': 'Staff member sending the email',
    'proposal_title': 'Proposal title (if linked to a proposal)',
    'proposal_total': 'Proposal total with currency (if linked)',
    'proposal_valid_until': 'Proposal expiry date (if linked)',
    'inquiry_id': 'Original inquiry ID (if linked)',
    'lead_stage': 'Current lead stage (if linked)',
}

_VAR_PATTERN = re.compile(r'\{\{\s*([a-zA-Z0-9_]+)\s*\}\}')
_ANY_DOUBLE_BRACE_PATTERN = re.compile(r'\{\{(.*?)\}\}', re.DOTALL)
_VALID_VAR_INNER_PATTERN = re.compile(r'^\s*[a-zA-Z0-9_]+\s*$')
_UNSAFE_BRACES_PATTERN = re.compile(r'\{%|%\}|\{#|#\}')


def _find_syntax_errors(text):
    errors = []
    src = str(text or '')
    if _UNSAFE_BRACES_PATTERN.search(src):
        errors.append('Template syntax allows only simple {{ variable_name }} placeholders (no tags or comments).')
    for match in _ANY_DOUBLE_BRACE_PATTERN.finditer(src):
        if not _VALID_VAR_INNER_PATTERN.match(match.group(1)):
            errors.append(f"Invalid placeholder syntax '{{{{{match.group(1)}}}}}'. Use only simple {{{{ variable_name }}}}.")
            break
    return errors

STARTER_EMAIL_TEMPLATES = [
    {
        'slug': 'inquiry-acknowledgement',
        'name': 'Inquiry Acknowledgement',
        'category': 'Inquiry',
        'subject_template': 'Thanks for contacting BrixelLabs — {{ service }}',
        'body_template': (
            "Hi {{ recipient_name }},\n\n"
            "Thank you for reaching out regarding {{ service }} (Ref: {{ inquiry_id }}). "
            "Our engineering team has reviewed your inquiry and will follow up with next steps shortly.\n\n"
            "Best regards,\n{{ sender_name }}\nBrixelLabs"
        ),
    },
    {
        'slug': 'lead-follow-up',
        'name': 'Lead Follow-Up',
        'category': 'Follow-Up',
        'subject_template': 'Following up on {{ service }} for {{ company_name }}',
        'body_template': (
            "Hi {{ recipient_name }},\n\n"
            "Checking in regarding {{ service }} for {{ company_name }}. "
            "Let us know if you would like to walk through scope, timeline, or next milestones on a brief call.\n\n"
            "Best regards,\n{{ sender_name }}\nBrixelLabs"
        ),
    },
    {
        'slug': 'proposal-cover-note',
        'name': 'Proposal Cover Note',
        'category': 'Proposal',
        'subject_template': 'Proposal Ready: {{ proposal_title }}',
        'body_template': (
            "Hi {{ recipient_name }},\n\n"
            "Your proposal '{{ proposal_title }}' ({{ proposal_total }}) is ready for review "
            "and valid until {{ proposal_valid_until }}.\n\n"
            "Reply directly if you have any questions or would like to confirm next steps.\n\n"
            "Best regards,\n{{ sender_name }}\nBrixelLabs"
        ),
    },
]


def extract_template_variables(text):
    """Returns sorted unique variable names referenced via {{ var }}."""
    if not text:
        return []
    return sorted(set(_VAR_PATTERN.findall(str(text))))


def validate_template_syntax(subject_template, body_template):
    """
    Validates that templates contain ONLY allowlisted {{ variable }} tokens
    and no Django template tags or attribute/index traversal expressions.
    """
    combined = f"{subject_template or ''}\n{body_template or ''}"
    syntax_errs = _find_syntax_errors(combined)
    if syntax_errs:
        return syntax_errs

    used = extract_template_variables(combined)
    unknown = [v for v in used if v not in SAFE_EMAIL_VARIABLES]
    if unknown:
        return [f"Disallowed or unknown template variable(s): {', '.join(unknown)}."]
    return []


def build_safe_context(
    inquiry=None,
    lead=None,
    client=None,
    proposal=None,
    sender_user=None,
    overrides=None,
):
    """
    Builds a safe, plain-text string dictionary from authorized CRM records.
    NEVER reads private notes, credentials, tokens, or internal margin fields.
    """
    ctx = {k: '' for k in SAFE_EMAIL_VARIABLES}

    if sender_user:
        full_name = f"{getattr(sender_user, 'first_name', '')} {getattr(sender_user, 'last_name', '')}".strip()
        ctx['sender_name'] = full_name or getattr(sender_user, 'username', '') or 'BrixelLabs Team'
    else:
        ctx['sender_name'] = 'BrixelLabs Team'

    def _clean(val):
        return html_lib.unescape(str(val or '')).strip()

    if inquiry:
        ctx['recipient_name'] = _clean(inquiry.name)
        ctx['company_name'] = _clean(inquiry.company)
        ctx['service'] = _clean(inquiry.service)
        ctx['inquiry_id'] = _clean(inquiry.id)

    if lead:
        ctx['recipient_name'] = _clean(lead.name) or ctx['recipient_name']
        ctx['company_name'] = _clean(lead.company) or ctx['company_name']
        ctx['service'] = _clean(lead.service) or ctx['service']
        ctx['lead_stage'] = _clean(lead.stage)
        if not ctx['inquiry_id'] and lead.source_inquiry_id:
            ctx['inquiry_id'] = _clean(lead.source_inquiry_id)

    if client:
        ctx['recipient_name'] = _clean(client.contact_name) or ctx['recipient_name']
        ctx['company_name'] = _clean(client.company_name or client.contact_name) or ctx['company_name']
        if isinstance(client.services, list) and client.services:
            ctx['service'] = _clean(', '.join(str(s) for s in client.services[:3]))
        if not ctx['inquiry_id'] and client.source_lead_id and client.source_lead and client.source_lead.source_inquiry_id:
            ctx['inquiry_id'] = _clean(client.source_lead.source_inquiry_id)

    if proposal:
        ctx['recipient_name'] = _clean(proposal.recipient_name) or ctx['recipient_name']
        ctx['proposal_title'] = _clean(proposal.title)
        ctx['proposal_total'] = f"{proposal.currency} {proposal.total_value:,.2f}"
        ctx['proposal_valid_until'] = proposal.valid_until.isoformat() if proposal.valid_until else ''
        if proposal.deal:
            if not ctx['service'] and proposal.deal.service:
                ctx['service'] = _clean(proposal.deal.service)
            if not ctx['company_name'] and proposal.deal.client:
                ctx['company_name'] = _clean(proposal.deal.client.company_name or proposal.deal.client.contact_name)
            elif not ctx['company_name'] and proposal.deal.lead:
                ctx['company_name'] = _clean(proposal.deal.lead.company or proposal.deal.lead.name)

    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if k in SAFE_EMAIL_VARIABLES and v is not None:
                cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(v)).strip()[:255]
                if cleaned:
                    ctx[k] = cleaned

    return ctx


def render_safe_template(subject_template, body_template, context):
    """
    Renders subject and body using allowlisted {{ variable }} substitution only.
    Returns dict: {subject, body, used_variables, missing_variables, unknown_variables, syntax_errors}.
    """
    subject_src = str(subject_template or '')
    body_src = str(body_template or '')

    combined = f"{subject_src}\n{body_src}"
    syntax_errors = _find_syntax_errors(combined)

    used = extract_template_variables(combined)
    unknown = [v for v in used if v not in SAFE_EMAIL_VARIABLES]
    missing = [v for v in used if v in SAFE_EMAIL_VARIABLES and not str(context.get(v) or '').strip()]

    def _sub(match):
        key = match.group(1)
        if key not in SAFE_EMAIL_VARIABLES:
            return match.group(0)
        val = str(context.get(key) or '').strip()
        return val if val else match.group(0)

    rendered_subject = _VAR_PATTERN.sub(_sub, subject_src).replace('\r', ' ').replace('\n', ' ').strip()
    rendered_body = _VAR_PATTERN.sub(_sub, body_src).strip()

    return {
        'subject': rendered_subject,
        'body': rendered_body,
        'used_variables': used,
        'missing_variables': missing,
        'unknown_variables': unknown,
        'syntax_errors': syntax_errors,
    }
