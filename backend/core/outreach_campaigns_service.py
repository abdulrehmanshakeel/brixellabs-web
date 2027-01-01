"""
Safe Outreach Campaign setup, audience eligibility filtering, template preview,
approval/lifecycle controls, kill switch, pre-send suppression recheck, and verified reports.
- Never executes arbitrary template code (allowlisted {{ variable }} substitution only).
- Never launches a real campaign without explicit production approval + kill-switch OFF
  + global OUTREACH_SENDING_ENABLED=true.
- Clearly labels optional open/click metrics as estimates (OFF by default).
- Separates provider-confirmed `delivered` from `accepted`/`sent`.
"""

import csv
import io
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from .models import (
    CRMTask,
    OutreachAuditEvent,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSuppression,
)
from .outreach_outbox_service import (
    create_draft_message,
    is_live_sending_enabled,
    send_outbox_message,
)
from .outreach_stages import canonicalize_stage
from .outreach_utils import is_email_suppressed, normalize_email, record_outreach_audit

ALLOWED_TEMPLATE_VARS = (
    # Outreach prospect variables
    'first_name',
    'last_name',
    'full_name',
    'company_name',
    'role_title',
    'country',
    'service_fit',
    'email',
    # Existing CRM Email template compatibility
    'recipient_name',
    'service',
    'sender_name',
)

INELIGIBLE_STAGES = frozenset({'Not Interested', 'Qualified', 'Archived'})


class CampaignError(Exception):
    http_status = 400


class CampaignConflictError(CampaignError):
    http_status = 409


def validate_template_safety(template_text):
    """Reject Django logic tags ({% ... %}) and unknown placeholders safely."""
    text = str(template_text or '')
    if '{%' in text or '%}' in text or '{#' in text:
        raise CampaignError('Template logic tags ({% ... %} / {# ... #}) are not allowed for security.')
    found = re.findall(r'\{\{\s*([a-zA-Z0-9_]+)\s*\}\}', text)
    unknown = sorted({v for v in found if v not in ALLOWED_TEMPLATE_VARS})
    if unknown:
        raise CampaignError(
            f"Unsupported template variable(s): {', '.join(unknown)}. Allowed: {', '.join(ALLOWED_TEMPLATE_VARS)}."
        )
    return text


def render_campaign_template(subject_tpl, body_tpl, prospect_dict):
    """Safely substitute allowlisted {{ variable }} placeholders."""
    def _sub(match):
        key = match.group(1).strip()
        val = prospect_dict.get(key)
        return str(val or '').strip()

    pattern = re.compile(r'\{\{\s*([a-zA-Z0-9_]+)\s*\}\}')
    return (
        pattern.sub(_sub, str(subject_tpl or '')).strip()[:255],
        pattern.sub(_sub, str(body_tpl or '')).strip(),
    )


def validate_campaign_timezone(tz_name):
    tz_str = str(tz_name or 'Asia/Karachi').strip()
    try:
        ZoneInfo(tz_str)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        raise CampaignError(f"Invalid timezone '{tz_str}'.")
    return tz_str


def evaluate_audience_eligibility(campaign, candidate_prospects=None):
    """
    Evaluate audience contacts against campaign filters and strict compliance rules.
    Explicitly categorizes every exclusion:
      - duplicates
      - unsubscribed
      - suppressed
      - hard_bounced
      - invalid
      - ineligible
    Returns eligible list, exclusion counts, exclusion reasons, and up to 5 sample previews.
    """
    if candidate_prospects is None:
        qs = OutreachProspect.objects.all()
        filters = campaign.audience_filters if isinstance(campaign.audience_filters, dict) else {}
        if filters.get('stage') and str(filters['stage']).lower() != 'all':
            from .outreach_stages import LEGACY_STAGE_MAP
            target_canon = canonicalize_stage(str(filters['stage'])) or str(filters['stage']).strip()
            stage_matches = {target_canon} | {
                legacy for legacy, canon in LEGACY_STAGE_MAP.items() if canon == target_canon
            }
            qs = qs.filter(stage__in=stage_matches)
        if filters.get('priority') and str(filters['priority']).lower() != 'all':
            qs = qs.filter(priority__iexact=str(filters['priority']))
        if filters.get('country'):
            qs = qs.filter(country__icontains=str(filters['country']).strip())
        if filters.get('service_fit'):
            qs = qs.filter(service_fit__icontains=str(filters['service_fit']).strip())
        if filters.get('source'):
            qs = qs.filter(source__icontains=str(filters['source']).strip())
        candidate_prospects = list(qs.order_by('-created_at')[:1000])

    # Load active suppression map in a single query
    sup_map = {
        row['email_normalized']: row['reason']
        for row in OutreachSuppression.objects.filter(is_active=True).values('email_normalized', 'reason')
    }
    seen_emails = set()
    eligible = []
    exclusions = {
        'duplicates': 0,
        'unsubscribed': 0,
        'suppressed': 0,
        'hard_bounced': 0,
        'invalid': 0,
        'ineligible': 0,
    }
    excluded_samples = []

    def _record_excl(bucket, email, reason):
        exclusions[bucket] += 1
        if len(excluded_samples) < 25:
            excluded_samples.append({'email': email, 'bucket': bucket, 'reason': reason})

    for p in candidate_prospects:
        raw_email = getattr(p, 'email_normalized', '') or getattr(p, 'email', '')
        try:
            norm_email = normalize_email(raw_email)
        except Exception:
            _record_excl('invalid', str(raw_email), 'Malformed email address')
            continue

        if norm_email in seen_emails:
            _record_excl('duplicates', norm_email, 'Duplicate email in audience')
            continue
        seen_emails.add(norm_email)

        canon = canonicalize_stage(getattr(p, 'stage', 'New Prospect')) or 'New Prospect'
        if getattr(p, 'is_archived', False) or canon in INELIGIBLE_STAGES:
            _record_excl('ineligible', norm_email, f"Stage/state '{canon}' is not eligible for cold campaign")
            continue
        if canon == 'Unsubscribed':
            _record_excl('unsubscribed', norm_email, 'Prospect stage is Unsubscribed')
            continue
        if norm_email in sup_map:
            if sup_map[norm_email] == 'unsubscribed':
                _record_excl('unsubscribed', norm_email, 'Active unsubscribe suppression')
            else:
                _record_excl('suppressed', norm_email, f"Active suppression ({sup_map[norm_email]})")
            continue
        if canon == 'Bounced':
            _record_excl('hard_bounced', norm_email, 'Prospect stage is Bounced')
            continue
        if canon == 'Invalid Address':
            _record_excl('invalid', norm_email, 'Prospect stage is Invalid Address')
            continue
        if getattr(p, 'delivery_blocked', False):
            _record_excl('hard_bounced', norm_email, getattr(p, 'delivery_blocked_reason', 'Delivery blocked'))
            continue

        eligible.append(p)

    # Generate up to 5 personalized previews
    subj_tpl = campaign.subject_template or (campaign.email_template.subject if campaign.email_template_id else 'Hello {{ first_name }}')
    body_tpl = campaign.body_template or (campaign.email_template.body if campaign.email_template_id else '')
    previews = []
    for p in eligible[:5]:
        ctx = {
            'first_name': p.first_name or (p.full_name.split(' ')[0] if p.full_name else ''),
            'last_name': p.last_name or '',
            'full_name': p.full_name or '',
            'company_name': p.company_name or 'your company',
            'role_title': p.role_title or '',
            'country': p.country or '',
            'service_fit': p.service_fit or 'AI & Software Engineering',
            'email': p.email_normalized,
        }
        r_subj, r_body = render_campaign_template(subj_tpl, body_tpl, ctx)
        previews.append({
            'prospect_id': p.id,
            'email': p.email_normalized,
            'full_name': p.full_name,
            'subject': r_subj,
            'body_text': r_body,
        })

    return {
        'eligible_count': len(eligible),
        'total_evaluated': len(candidate_prospects),
        'excluded_total': sum(exclusions.values()),
        'excluded_counts': exclusions,
        'excluded_samples': excluded_samples,
        'eligible_prospects': eligible,
        'sample_previews': previews,
    }


def preview_csv_audience(campaign, csv_bytes, add_to_campaign=False, actor='System'):
    """Safely parse & validate a CSV audience (max 2MB / 500 rows) against exclusions."""
    if len(csv_bytes) > 2 * 1024 * 1024:
        raise CampaignError('CSV file exceeds 2 MB limit.')
    try:
        decoded = csv_bytes.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise CampaignError('CSV must be UTF-8 encoded.')

    reader = csv.DictReader(io.StringIO(decoded))
    if not reader.fieldnames:
        raise CampaignError('CSV header row is missing.')

    sup_map = {
        r['email_normalized']: r['reason']
        for r in OutreachSuppression.objects.filter(is_active=True).values('email_normalized', 'reason')
    }
    seen = set()
    counts = {'eligible': 0, 'duplicates': 0, 'unsubscribed': 0, 'suppressed': 0, 'hard_bounced': 0, 'invalid': 0, 'ineligible': 0, 'added_members': 0}
    samples = []

    for idx, row in enumerate(reader):
        if idx >= 500:
            break
        raw_email = (row.get('email') or row.get('Email') or row.get('work email') or '').strip()
        try:
            norm = normalize_email(raw_email)
        except Exception:
            counts['invalid'] += 1
            continue
        if norm in seen:
            counts['duplicates'] += 1
            continue
        seen.add(norm)
        if norm in sup_map:
            if sup_map[norm] == 'unsubscribed':
                counts['unsubscribed'] += 1
            else:
                counts['suppressed'] += 1
            continue

        prospect = OutreachProspect.objects.filter(email_normalized=norm).first()
        if prospect:
            canon = canonicalize_stage(prospect.stage) or prospect.stage
            if canon == 'Unsubscribed':
                counts['unsubscribed'] += 1
                continue
            if canon == 'Bounced' or prospect.delivery_blocked:
                counts['hard_bounced'] += 1
                continue
            if canon == 'Invalid Address':
                counts['invalid'] += 1
                continue
            if prospect.is_archived or canon in INELIGIBLE_STAGES:
                counts['ineligible'] += 1
                continue
        elif add_to_campaign:
            fname = str(row.get('first_name') or row.get('First Name') or '').strip()[:128]
            lname = str(row.get('last_name') or row.get('Last Name') or '').strip()[:128]
            full = str(row.get('full_name') or row.get('Full Name') or row.get('name') or f"{fname} {lname}".strip() or norm.split('@')[0]).strip()[:255]
            comp = str(row.get('company_name') or row.get('company') or row.get('Company') or '').strip()[:255]
            prospect = OutreachProspect.objects.create(
                email=norm,
                first_name=fname,
                last_name=lname,
                full_name=full,
                company_name=comp,
                source=f'Campaign CSV: {campaign.name[:60]}',
                stage='New Prospect',
                created_by=actor,
            )

        counts['eligible'] += 1
        if len(samples) < 5:
            samples.append({'email': norm, 'existing_prospect': bool(prospect)})
        if add_to_campaign and prospect:
            _, created = OutreachCampaignMember.objects.get_or_create(
                campaign=campaign,
                prospect=prospect,
                defaults={'source': 'CSV Import', 'added_by': actor, 'status': 'Active'},
            )
            if created:
                counts['added_members'] += 1

    return {'counts': counts, 'samples': samples, 'added_to_campaign': bool(add_to_campaign)}


def build_campaign_report(campaign):
    """
    Verified campaign report strictly from real DB records.
    Distinguishes `sent` (accepted/delivered/opened/replied) from `provider_confirmed_delivered`.
    Optional open/click counts are explicitly labelled as estimates.
    """
    msg_qs = OutreachEmailMessage.objects.filter(campaign=campaign, direction='outbound', test_mode=False)
    agg = msg_qs.aggregate(
        queued=Count('id', filter=Q(delivery_status__in=('draft', 'scheduled', 'queued', 'sending'))),
        sent=Count('id', filter=Q(delivery_status__in=('accepted', 'delivered', 'opened', 'replied'))),
        provider_confirmed_delivered=Count('id', filter=Q(delivery_status__in=('delivered', 'opened', 'replied'))),
        bounced=Count('id', filter=Q(delivery_status__in=('bounced', 'soft_bounced'))),
        failed=Count('id', filter=Q(delivery_status__in=('failed', 'cancelled'))),
        suppressed=Count('id', filter=Q(delivery_status='suppressed')),
        opens_estimate=Count('id', filter=Q(delivery_status='opened')),
    )

    member_prospect_ids = list(campaign.members.values_list('prospect_id', flat=True))
    thread_qs = OutreachEmailThread.objects.filter(prospect_id__in=member_prospect_ids, has_reply=True)
    replies = thread_qs.count()
    positive_replies = thread_qs.filter(classification='Interested').count()
    unsubscribes = OutreachCampaignMember.objects.filter(campaign=campaign, status='Unsubscribed').count()
    if member_prospect_ids:
        unsubscribes = max(
            unsubscribes,
            OutreachProspect.objects.filter(id__in=member_prospect_ids, stage='Unsubscribed').count(),
        )

    meetings = OutreachAuditEvent.objects.filter(campaign=campaign, action='meeting_booked').count()
    meetings_tasks = CRMTask.objects.filter(outreach_campaign=campaign, title__icontains='meeting').count()

    tracking_enabled = bool(campaign.track_opens or campaign.track_clicks)
    return {
        'campaign_id': campaign.id,
        'status': campaign.status,
        'kill_switch_active': campaign.kill_switch_active,
        'members_total': len(member_prospect_ids),
        'metrics': {
            'queued': int(agg['queued'] or 0),
            'sent': int(agg['sent'] or 0),
            'provider_confirmed_delivered': int(agg['provider_confirmed_delivered'] or 0),
            'bounced': int(agg['bounced'] or 0),
            'failed': int(agg['failed'] or 0),
            'suppressed': int(agg['suppressed'] or 0),
            'replies': replies,
            'positive_replies': positive_replies,
            'unsubscribes': unsubscribes,
            'meetings': meetings + meetings_tasks,
        },
        'tracking': {
            'track_opens': campaign.track_opens,
            'track_clicks': campaign.track_clicks,
            'opens_estimate': int(agg['opens_estimate'] or 0) if campaign.track_opens else None,
            'clicks_estimate': 0 if campaign.track_clicks else None,
            'is_estimate': True,
            'disclaimer': (
                'Open/click tracking is optional (OFF by default). Reported figures are estimates only and may be distorted by Apple Mail Privacy Protection or corporate security scanners.'
            ),
        },
    }


def dispatch_single_campaign_message(campaign, prospect, actor='System', test_mode=False, sender_adapter=None):
    """
    Create and dispatch one campaign message with IMMEDIATE pre-send suppression recheck,
    kill-switch check, and daily / hourly cap enforcement.
    """
    if campaign.kill_switch_active and not test_mode:
        raise CampaignConflictError('Campaign kill switch is ACTIVE — sending halted immediately.')

    if not test_mode:
        if is_email_suppressed(prospect.email_normalized):
            OutreachCampaignMember.objects.filter(campaign=campaign, prospect=prospect).update(status='Unsubscribed')
            raise CampaignConflictError('Recipient is suppressed — blocked immediately before send.')
        if prospect.delivery_blocked:
            raise CampaignConflictError(f'Recipient delivery is blocked ({prospect.stage}).')
        if campaign.status != 'Active':
            raise CampaignConflictError(f"Campaign must be Active to send live (current: {campaign.status}).")

        # Enforce daily cap & per-account hourly rate limit
        now = timezone.now()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        sent_today = OutreachEmailMessage.objects.filter(
            campaign=campaign, direction='outbound', sent_at__gte=day_start,
        ).count()
        if sent_today >= campaign.daily_send_cap:
            raise CampaignConflictError(f'Daily send cap reached ({sent_today}/{campaign.daily_send_cap}).')

        hour_ago = now - timezone.timedelta(hours=1)
        sent_hour = OutreachEmailMessage.objects.filter(
            sender_email=campaign.sender_email.lower(),
            direction='outbound',
            sent_at__gte=hour_ago,
        ).count()
        if campaign.sender_email and sent_hour >= campaign.per_account_rate_per_hour:
            raise CampaignConflictError(f'Per-account hourly rate cap reached ({sent_hour}/{campaign.per_account_rate_per_hour}).')

    subj_tpl = campaign.subject_template or (campaign.email_template.subject if campaign.email_template_id else 'Hello {{ first_name }}')
    body_tpl = campaign.body_template or (campaign.email_template.body if campaign.email_template_id else '')
    ctx = {
        'first_name': prospect.first_name or prospect.full_name.split(' ')[0],
        'last_name': prospect.last_name,
        'full_name': prospect.full_name,
        'company_name': prospect.company_name or 'your company',
        'role_title': prospect.role_title,
        'country': prospect.country,
        'service_fit': prospect.service_fit,
        'email': prospect.email_normalized,
    }
    r_subj, r_body = render_campaign_template(subj_tpl, body_tpl, ctx)
    msg, _ = create_draft_message({
        'recipient_email': prospect.email_normalized,
        'sender_email': campaign.sender_email,
        'sender_name': campaign.sender_name,
        'subject': r_subj,
        'body_text': r_body,
        'prospect_id': prospect.id,
        'campaign_id': campaign.id,
        'test_mode': test_mode,
        'idempotency_key': f"cmp-{campaign.id}-{prospect.id}-{'test' if test_mode else 'live'}",
    }, actor=actor)
    return send_outbox_message(
        msg_id=msg.id,
        actor=actor,
        confirm_real_send=not test_mode,
        test_mode=test_mode,
        sender_adapter=sender_adapter,
    )

