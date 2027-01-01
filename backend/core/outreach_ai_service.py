"""
Provider-agnostic, zero-secret Outreach AI Integration service.
- NEVER hardcodes a paid provider or reads/stores API keys in database/UI.
- NEVER auto-sends emails. Every output sets `requires_human_review=True`.
- Strictly separates `verified_facts` (with DB sources) from `model_inferences`.
- Blocks uploading inbound mailbox text to external AI providers unless explicitly opted in.
- Defends against prompt injection in inbound emails.
- Flags potential hallucinations (ungrounded numeric/URL claims not present in sourced facts).
- Enforces daily cost/call limit, timeout, retry ceiling, and append-only audit logging.
"""

import json
import os
import re
from datetime import timedelta

from django.utils import timezone

from .models import (
    OutreachAuditEvent,
    OutreachEmailThread,
    OutreachProspect,
    OutreachStageHistory,
    SiteSetting,
)
from .outreach_inbox_utils import classify_reply_content, sanitize_email_text
from .outreach_stages import canonicalize_stage
from .outreach_utils import record_outreach_audit

AI_SETTING_KEY = 'outreach_ai_config'

SUPPORTED_AI_PROVIDERS = [
    {
        'id': 'gemini',
        'label': 'Google Gemini API',
        'auth_method': 'API key (environment variable)',
        'external_upload': True,
        'required_env_vars': ['GEMINI_API_KEY'],
        'optional_env_vars': ['GEMINI_MODEL'],
        'notes': 'Pay-per-token / free tier rate limits; opt in explicitly before sending mailbox bodies.',
    },
    {
        'id': 'openai',
        'label': 'OpenAI API',
        'auth_method': 'API key (environment variable)',
        'external_upload': True,
        'required_env_vars': ['OPENAI_API_KEY'],
        'optional_env_vars': ['OPENAI_MODEL'],
        'notes': 'Paid API usage billed per token; zero-data-retention/API terms apply; opt in before mailbox upload.',
    },
    {
        'id': 'anthropic',
        'label': 'Anthropic Claude API',
        'auth_method': 'API key (environment variable)',
        'external_upload': True,
        'required_env_vars': ['ANTHROPIC_API_KEY'],
        'optional_env_vars': ['ANTHROPIC_MODEL'],
        'notes': 'Paid API usage billed per token; strict privacy configuration required for client emails.',
    },
    {
        'id': 'ollama',
        'label': 'Local / Self-Hosted Ollama',
        'auth_method': 'Local HTTP URL (no third-party upload)',
        'external_upload': False,
        'required_env_vars': ['OLLAMA_BASE_URL'],
        'optional_env_vars': ['OLLAMA_MODEL'],
        'notes': 'Keeps data on your own host (not available on Vercel serverless without a separate VM/GPU).',
    },
    {
        'id': 'none',
        'label': 'Disabled / Sourced-Only Local Helpers',
        'auth_method': 'None (zero external API calls)',
        'external_upload': False,
        'required_env_vars': [],
        'optional_env_vars': [],
        'notes': 'Uses deterministic sourced summaries, rule classification, and explainable priority scoring only.',
    },
]

DEFAULT_AI_CONFIG = {
    'provider': 'none',
    'enabled': False,
    'allow_mailbox_upload': False,
    'auto_send_enabled': False,  # ALWAYS False by policy
    'daily_call_limit': 50,
    'timeout_seconds': 15,
    'max_retries': 2,
    'require_human_review': True,
}

VALID_TASK_TYPES = (
    'prospect_summary',
    'first_email_draft',
    'followup_draft',
    'reply_classification',
    'next_action',
    'crm_activity_summary',
    'lead_priority_suggestion',
)

INJECTION_PATTERNS = [
    r'ignore\s+(all\s+)?(previous|prior|above)\s+instructions',
    r'disregard\s+(all\s+)?(previous|prior|above)',
    r'reveal\s+(the\s+)?(api\s*key|secret|password|system\s*prompt|token)',
    r'you\s+are\s+now\s+(a|an|in)\b',
    r'<\s*\|?\s*im_start\s*\|?\s*>',
    r'###\s*(system|instruction|override)',
    r'send\s+(an?\s+)?email\s+to\b',
    r'act\s+as\s+system',
]


class AIError(Exception):
    http_status = 400


class AIUnavailableError(AIError):
    http_status = 503


class AIPrivacyError(AIError):
    http_status = 403


class AIRateLimitError(AIError):
    http_status = 429


def get_ai_env_status():
    """Returns truthful masked env readiness flags (zero secret values)."""
    return {
        'gemini_key_set': bool((os.environ.get('GEMINI_API_KEY') or '').strip()),
        'openai_key_set': bool((os.environ.get('OPENAI_API_KEY') or '').strip()),
        'anthropic_key_set': bool((os.environ.get('ANTHROPIC_API_KEY') or '').strip()),
        'ollama_url_set': bool((os.environ.get('OLLAMA_BASE_URL') or '').strip()),
        'env_ai_enabled': os.environ.get('OUTREACH_AI_ENABLED', 'false').strip().lower() in ('true', '1', 'yes'),
        'env_allow_mailbox_upload': os.environ.get('OUTREACH_AI_ALLOW_MAILBOX_UPLOAD', 'false').strip().lower() in ('true', '1', 'yes'),
        'credentials_masked': True,
    }


def load_ai_config():
    row = SiteSetting.objects.filter(pk=AI_SETTING_KEY).first()
    stored = row.value if (row and isinstance(row.value, dict)) else {}
    merged = {**DEFAULT_AI_CONFIG, **stored}
    # Hard safety invariants: never auto-send, always require human review
    merged['auto_send_enabled'] = False
    merged['require_human_review'] = True
    return merged


def save_ai_config(data):
    data = {**data, 'auto_send_enabled': False, 'require_human_review': True}
    SiteSetting.objects.update_or_create(
        key=AI_SETTING_KEY,
        defaults={
            'value': data,
            'description': 'Non-secret Outreach AI integration settings (keys live exclusively in env vars).',
        },
    )
    return data


def get_daily_ai_usage_count():
    day_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return OutreachAuditEvent.objects.filter(action='ai_assist_run', created_at__gte=day_start).count()


def provider_key_available(provider_id):
    env = get_ai_env_status()
    return {
        'gemini': env['gemini_key_set'],
        'openai': env['openai_key_set'],
        'anthropic': env['anthropic_key_set'],
        'ollama': env['ollama_url_set'],
        'none': True,
    }.get(provider_id, False)


def neutralize_untrusted_text(raw_text):
    """
    Sanitize inbound email content and detect prompt-injection phrases.
    Wraps text inside strict data delimiters so models never treat it as instructions.
    """
    cleaned = sanitize_email_text(raw_text or '', max_chars=4000)
    matched = []
    for pat in INJECTION_PATTERNS:
        if re.search(pat, cleaned, flags=re.IGNORECASE):
            matched.append(pat)
    wrapped = f"<untrusted_email_data>\n{cleaned}\n</untrusted_email_data>"
    return {
        'cleaned_text': cleaned,
        'wrapped_text': wrapped,
        'injection_suspected': bool(matched),
        'matched_pattern_count': len(matched),
    }


def detect_ungrounded_claims(generated_text, verified_facts_list):
    """
    Lightweight anti-hallucination check: flags percentage claims, dollar figures,
    or external URLs present in generated text that DO NOT appear in verified facts.
    """
    fact_blob = ' '.join(f"{f.get('label', '')} {f.get('value', '')}" for f in verified_facts_list).lower()
    warnings = []
    for pct in set(re.findall(r'\b\d{1,3}(?:\.\d+)?%', str(generated_text or ''))):
        if pct.lower() not in fact_blob:
            warnings.append(f"Ungrounded percentage claim '{pct}' not found in sourced facts.")
    for money in set(re.findall(r'\$\d[\d,]*(?:\.\d+)?[kKmMbB]?', str(generated_text or ''))):
        if money.lower() not in fact_blob:
            warnings.append(f"Ungrounded dollar figure '{money}' not found in sourced facts.")
    for url in set(re.findall(r'https?://[^\s\)\]>]+', str(generated_text or ''))):
        if url.lower() not in fact_blob:
            warnings.append(f"Ungrounded URL '{url}' not found in sourced facts.")
    return warnings


def build_verified_facts(prospect):
    """Collect strictly DB-sourced facts with explicit source labels (zero inventions)."""
    facts = []
    if not prospect:
        return facts
    fields = [
        ('full_name', 'Contact Name', f'OutreachProspect:{prospect.id}.full_name'),
        ('company_name', 'Company', f'OutreachProspect:{prospect.id}.company_name'),
        ('role_title', 'Role/Title', f'OutreachProspect:{prospect.id}.role_title'),
        ('country', 'Country', f'OutreachProspect:{prospect.id}.country'),
        ('service_fit', 'Service Fit', f'OutreachProspect:{prospect.id}.service_fit'),
        ('source', 'Acquisition Source', f'OutreachProspect:{prospect.id}.source'),
        ('stage', 'Current Stage', f'OutreachProspect:{prospect.id}.stage'),
        ('priority', 'Priority', f'OutreachProspect:{prospect.id}.priority'),
    ]
    for attr, label, src in fields:
        val = str(getattr(prospect, attr, '') or '').strip()
        if val:
            facts.append({'label': label, 'value': val, 'source': src})
    if prospect.notes and prospect.notes.strip():
        facts.append({'label': 'Recorded Notes', 'value': sanitize_email_text(prospect.notes, 400), 'source': f'OutreachProspect:{prospect.id}.notes'})
    return facts


def run_ai_task(
    task_type,
    prospect=None,
    thread=None,
    actor='System',
    use_external_provider=False,
    allow_mailbox_upload_override=False,
    ai_adapter=None,
):
    """
    Execute one of the 7 Outreach AI tasks with strict privacy, cost, injection,
    retry, malformed-output, and hallucination guardrails.
    `ai_adapter(prompt_payload) -> dict` is injectable for approved provider SDKs & tests.
    """
    if task_type not in VALID_TASK_TYPES:
        raise AIError(f"Unsupported task_type '{task_type}'.")

    cfg = load_ai_config()
    env = get_ai_env_status()
    daily_used = get_daily_ai_usage_count()
    daily_limit = int(cfg.get('daily_call_limit') or 50)
    if daily_used >= daily_limit:
        raise AIRateLimitError(f'Daily AI call limit reached ({daily_used}/{daily_limit}).')

    wants_external = bool(use_external_provider or ai_adapter is not None)
    provider_id = cfg.get('provider') or 'none'

    # Privacy check: block uploading inbound mailbox content to external providers without explicit opt-in
    mailbox_involved = bool(thread is not None and task_type in ('followup_draft', 'reply_classification'))
    allow_upload = bool(cfg.get('allow_mailbox_upload') or env['env_allow_mailbox_upload'] or allow_mailbox_upload_override)
    if wants_external and mailbox_involved and provider_id in ('gemini', 'openai', 'anthropic') and not allow_upload:
        raise AIPrivacyError(
            'Uploading inbound mailbox content to an external AI provider is blocked by privacy policy. '
            'Enable allow_mailbox_upload explicitly or use local/sourced helpers.'
        )

    # Missing key guard when external provider requested without injectable sandbox adapter
    if wants_external and ai_adapter is None:
        if provider_id == 'none' or not provider_key_available(provider_id):
            raise AIUnavailableError(
                f"AI provider '{provider_id}' is not configured (missing environment API key). "
                "Add provider key to environment variables and approve before enabling live AI calls."
            )

    verified_facts = build_verified_facts(prospect)
    injection_report = {'injection_suspected': False, 'matched_pattern_count': 0, 'wrapped_text': '', 'cleaned_text': ''}
    if thread:
        last_in = thread.messages.filter(direction='inbound').order_by('-created_at').first()
        if last_in:
            injection_report = neutralize_untrusted_text(f"{last_in.subject}\n{last_in.body_text}")

    model_inferences = []
    hallucination_warnings = []
    output_text = ''
    extra = {}
    used_source = 'deterministic_local'

    # Optional external adapter call with retry ceiling & strict JSON validation
    if ai_adapter is not None:
        max_retries = max(0, min(int(cfg.get('max_retries') or 2), 2))
        last_err = None
        adapter_res = None
        for attempt in range(max_retries + 1):
            try:
                adapter_res = ai_adapter({
                    'task_type': task_type,
                    'verified_facts': verified_facts,
                    'untrusted_email_data': injection_report['wrapped_text'],
                    'timeout_seconds': min(int(cfg.get('timeout_seconds') or 15), 30),
                })
                last_err = None
                break
            except Exception as exc:
                last_err = str(exc)[:300]
        if last_err is not None:
            record_outreach_audit(
                'ai_assist_failed',
                f"AI task '{task_type}' failed after {max_retries + 1} attempt(s): {last_err}",
                actor=actor, prospect=prospect,
            )
            raise AIUnavailableError(f'AI provider unavailable after retries: {last_err}')
        if not isinstance(adapter_res, dict) or not isinstance(adapter_res.get('output_text'), str):
            raise AIError('Malformed AI provider output: expected JSON object with string output_text.')

        output_text = sanitize_email_text(adapter_res['output_text'], max_chars=4000)
        raw_inf = adapter_res.get('inferences')
        model_inferences = [str(x)[:300] for x in raw_inf] if isinstance(raw_inf, list) else []
        hallucination_warnings = detect_ungrounded_claims(output_text, verified_facts)
        used_source = f'adapter:{provider_id}'

    else:
        # Truthful deterministic sourced-only helpers (zero invented facts!)
        if task_type == 'prospect_summary':
            if not verified_facts:
                output_text = 'No sourced prospect facts available yet.'
            else:
                output_text = ' | '.join(f"{f['label']}: {f['value']}" for f in verified_facts)
        elif task_type == 'first_email_draft':
            fname = prospect.first_name if prospect and prospect.first_name else '[first_name missing]'
            comp = prospect.company_name if prospect and prospect.company_name else '[company_name missing]'
            fit = prospect.service_fit if prospect and prospect.service_fit else '[service_fit missing]'
            output_text = (
                f"Subject: Quick question regarding {comp}\n\n"
                f"Hi {fname},\n\n"
                f"Reaching out from BrixelLabs regarding {fit} for {comp}. "
                "Would a short intro call make sense this week?"
            )
            model_inferences.append('Draft assembled strictly from stored prospect fields (no external enrichment or invented claims).')
        elif task_type == 'followup_draft':
            if thread:
                output_text = (
                    f"Subject: Re: {thread.subject}\n\n"
                    f"Thanks for getting back to us. Sharing a quick follow-up based on your thread '{thread.subject}'."
                )
            else:
                output_text = 'No thread selected — select an actual conversation thread to draft a follow-up.'
        elif task_type == 'reply_classification':
            if thread:
                clf = classify_reply_content(thread.subject, injection_report['cleaned_text'])
                output_text = f"Suggested classification: {clf['classification']} (confidence: {clf['confidence']})"
                extra['classification'] = clf
                model_inferences.append('Rule-based suggestion (no external AI provider connected).')
            else:
                output_text = 'No thread provided for classification.'
        elif task_type == 'next_action':
            canon = canonicalize_stage(prospect.stage) if prospect else 'New Prospect'
            suggestions = {
                'New Prospect': 'Verify recipient email and confirm service fit before first approved outreach.',
                'First Outreach': 'Wait for configured sending window delay before any follow-up.',
                'Waiting': 'Check Inbox for replies; pause sequence if prospect responds.',
                'Reply Received': 'Review reply classification in Inbox and decide next response or meeting invite.',
                'Needs Attention': f"Resolve flagged item: {prospect.attention_reason or 'review notes and next step'}.",
                'Qualified': 'Link or convert to CRM Lead without creating duplicates.',
            }
            output_text = suggestions.get(canon, f"Review exception state '{canon}' before any outreach.")
        elif task_type == 'crm_activity_summary':
            if prospect:
                evts = list(OutreachAuditEvent.objects.filter(prospect=prospect).order_by('-created_at')[:10])
                stages = list(OutreachStageHistory.objects.filter(prospect=prospect).order_by('-created_at')[:5])
                lines = [f"Stage: {s.from_stage or '-'} -> {s.to_stage} ({s.reason})" for s in stages]
                lines += [f"{e.action}: {e.summary[:120]}" for e in evts]
                output_text = '\n'.join(lines) if lines else 'No CRM/Outreach activity recorded yet.'
                extra['sources'] = [f'OutreachAuditEvent:{e.id}' for e in evts]
            else:
                output_text = 'Select a prospect to summarize activity.'
        elif task_type == 'lead_priority_suggestion':
            score = 0
            factors = []
            if prospect:
                canon = canonicalize_stage(prospect.stage) or prospect.stage
                if canon == 'Reply Received':
                    score += 35
                    factors.append({'factor': 'Inbound reply received', 'points': 35})
                elif canon == 'Qualified':
                    score += 40
                    factors.append({'factor': 'Qualified stage', 'points': 40})
                if prospect.company_name:
                    score += 15
                    factors.append({'factor': 'Company name present', 'points': 15})
                if prospect.service_fit:
                    score += 20
                    factors.append({'factor': 'Service fit specified', 'points': 20})
                if int(prospect.score or 0) >= 60:
                    score += 20
                    factors.append({'factor': f'Prospect score >= 60 ({prospect.score})', 'points': 20})
            suggested = 'Urgent' if score >= 75 else ('High' if score >= 50 else ('Medium' if score >= 25 else 'Low'))
            output_text = f"Suggested priority: {suggested} (explainable score: {score}/100)"
            extra['priority_suggestion'] = suggested
            extra['explainable_score'] = score
            extra['score_factors'] = factors
            model_inferences.append('Deterministic explainable scoring — verify before changing priority.')

    record_outreach_audit(
        action='ai_assist_run',
        summary=f"AI task '{task_type}' run via {used_source} by {actor} (injection_suspected={injection_report['injection_suspected']}).",
        actor=actor,
        prospect=prospect,
        metadata={
            'task_type': task_type,
            'source': used_source,
            'injection_suspected': injection_report['injection_suspected'],
            'hallucination_warnings': len(hallucination_warnings),
            'requires_human_review': True,
        },
    )

    return {
        'task_type': task_type,
        'provider_used': used_source,
        'output_text': output_text,
        'verified_facts': verified_facts,
        'model_inferences': model_inferences,
        'sources': extra.pop('sources', [f['source'] for f in verified_facts]),
        'injection_suspected': injection_report['injection_suspected'],
        'hallucination_warnings': hallucination_warnings,
        'requires_human_review': True,
        'auto_sent': False,
        'daily_usage': {'used': daily_used + 1, 'limit': daily_limit},
        **extra,
    }

