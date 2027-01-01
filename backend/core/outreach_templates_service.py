"""
Safe Outreach Template Library & A/B Testing service.
- Strict HTML sanitization & variable HTML-escaping (prevents stored/reflected XSS).
- Reusable snippets (`[[ snippet:key ]]`) validated without recursion.
- Validates missing personalization variables — NEVER invents facts.
- AI-written copy defaults to `human_reviewed=False` until explicitly approved by a human.
- Deterministic SHA-256 A/B variant assignment with sample size cap & non-overlapping active tests.
"""

import hashlib
import html
import re

from django.db import transaction

from .models import (
    OutreachABAssignment,
    OutreachABTest,
    OutreachSnippet,
)

SAFE_PERSONALIZATION_VARS = (
    'first_name',
    'last_name',
    'full_name',
    'company_name',
    'service_area',
    'service_fit',
    'verified_fact',
    'country',
    'role_title',
    'email',
    'recipient_name',
    'service',
    'sender_name',
)

VAR_PATTERN = re.compile(r'\{\{\s*([a-zA-Z0-9_]+)\s*\}\}')
SNIPPET_PATTERN = re.compile(r'\[\[\s*snippet:([a-zA-Z0-9_-]+)\s*\]\]')


class TemplateError(Exception):
    http_status = 400


class ABConflictError(TemplateError):
    http_status = 409


def sanitize_template_html(raw_text):
    """Strip unsafe tags (<script>, <style>, <iframe>, <svg>), event handlers, and javascript: URIs."""
    text = str(raw_text or '')
    text = re.sub(r'<\s*(script|style|iframe|object|embed|svg)[^>]*>.*?<\s*/\s*\1\s*>', ' ', text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r'<\s*(script|style|iframe|object|embed|svg|meta|link|base)[^>]*>', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'\bon[a-z]+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', '', text, flags=re.IGNORECASE)
    text = re.sub(r'javascript\s*:', '', text, flags=re.IGNORECASE)
    # Strip any remaining raw HTML tags for plain-text safety
    text = re.sub(r'<[^>]+>', '', text)
    return text.strip()


def validate_safe_template(subject, body):
    """Reject Django template logic tags ({% ... %}) and unknown placeholders."""
    for label, text in (('subject', subject), ('body', body)):
        t = str(text or '')
        if '{%' in t or '%}' in t or '{#' in t:
            raise TemplateError(f'Logic tags are forbidden in {label} for security.')
        unknown = sorted({v for v in VAR_PATTERN.findall(t) if v not in SAFE_PERSONALIZATION_VARS})
        if unknown:
            raise TemplateError(
                f"Unknown variable(s) in {label}: {', '.join(unknown)}. Allowed: {', '.join(SAFE_PERSONALIZATION_VARS)}."
            )


def expand_snippets(body_text):
    """Expand [[ snippet:key ]] using active OutreachSnippet rows (no recursion)."""
    missing_snippets = []

    def _replace(match):
        key = match.group(1).strip()
        snip = OutreachSnippet.objects.filter(key=key, is_active=True).first()
        if not snip:
            missing_snippets.append(key)
            return f'[[missing:{key}]]'
        return sanitize_template_html(snip.body)

    expanded = SNIPPET_PATTERN.sub(_replace, str(body_text or ''))
    return expanded, sorted(set(missing_snippets))


def render_safe_preview(subject, body, context, escape_values=True):
    """
    Sanitize template, expand snippets, substitute allowlisted variables with optional
    HTML escaping, and explicitly report missing/empty variables (NEVER invents facts!).
    """
    validate_safe_template(subject, body)
    clean_subj = sanitize_template_html(subject)
    expanded_body, missing_snippets = expand_snippets(body)
    clean_body = sanitize_template_html(expanded_body)

    ctx = context if isinstance(context, dict) else {}
    missing_vars = []

    def _sub(match):
        var_name = match.group(1).strip()
        raw_val = ctx.get(var_name)
        if raw_val is None or str(raw_val).strip() == '':
            if var_name not in missing_vars:
                missing_vars.append(var_name)
            return f'[{var_name} missing]'
        val = str(raw_val).strip()
        # Strip unsafe script/tag fragments then escape HTML entities
        val = html.escape(val, quote=True) if escape_values else sanitize_template_html(val)
        return val

    rendered_subject = VAR_PATTERN.sub(_sub, clean_subj)[:255]
    rendered_body = VAR_PATTERN.sub(_sub, clean_body)
    return {
        'subject': rendered_subject,
        'body': rendered_body,
        'missing_variables': missing_vars,
        'missing_snippets': missing_snippets,
        'has_missing': bool(missing_vars or missing_snippets),
        'escaped': bool(escape_values),
    }


def assign_ab_variant(ab_test_id, prospect):
    """
    Deterministically assign ONE variant (A or B) to a prospect for an A/B test.
    Guarantees:
      - Same prospect always receives the exact same variant inside the test.
      - No overlapping active tests for the same prospect (409 Conflict).
      - Strictly respects sample_size cap.
    """
    with transaction.atomic():
        ab_test = OutreachABTest.objects.select_for_update().filter(pk=ab_test_id).first()
        if not ab_test:
            raise TemplateError('A/B test not found.')
        if ab_test.status != 'Active':
            raise ABConflictError(f"A/B test must be Active to assign variants (current: {ab_test.status}).")

        existing = OutreachABAssignment.objects.filter(ab_test=ab_test, prospect=prospect).first()
        if existing:
            return existing, False

        # Non-overlap guard: block if prospect is already in another ACTIVE A/B test
        overlap = OutreachABAssignment.objects.filter(
            prospect=prospect,
            ab_test__status='Active',
        ).exclude(ab_test=ab_test).select_related('ab_test').first()
        if overlap:
            raise ABConflictError(
                f"Prospect is already enrolled in active A/B test '{overlap.ab_test.name}'. Overlapping tests are blocked."
            )

        current_count = OutreachABAssignment.objects.filter(ab_test=ab_test).count()
        if current_count >= ab_test.sample_size:
            raise ABConflictError(f"A/B test sample size reached ({current_count}/{ab_test.sample_size}).")

        digest = hashlib.sha256(f"{ab_test.id}:{prospect.id}".encode('utf-8')).digest()
        bucket = int.from_bytes(digest[:4], 'big') % 100
        variant = 'A' if bucket < ab_test.split_percent_a else 'B'
        assignment = OutreachABAssignment.objects.create(
            ab_test=ab_test,
            prospect=prospect,
            variant=variant,
        )
        return assignment, True
