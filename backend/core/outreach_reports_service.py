"""
Outreach Reports & Analytics aggregation service.

Safety & accuracy guarantees:
- Strictly aggregates verified database records — zero fabricated or demo numbers.
- Zero N+1 queries: uses SQL aggregations (Count/Q, Subquery, values().annotate()).
- Timezone-aware date boundaries using settings.TIME_ZONE (Asia/Karachi).
- Excludes test_mode=True outbound messages from live metrics (counted in reconciliation).
- Excludes archived prospects by default (include_archived=true opts them in cleanly).
- Separates `total_sent` (provider accepted+) from `provider_confirmed_delivery`.
- Never treats `opens` as proof of reading (`is_estimate=True`, `not_proof_of_reading=True`).
- Suppresses percentage calculation when denominator == 0 or denominator < MIN_SAMPLE_SIZE (10).
- Formula-injection safe CSV export (CWE-1236) containing zero private notes, emails, or secrets.
"""

import csv
import io
from datetime import datetime, time as dt_time

from django.contrib.auth.models import User
from django.db.models import Count, F, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import (
    CRMClient,
    CRMDeal,
    CRMLead,
    CRMTask,
    Consultation,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachChannelActivity,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequenceExecutionLog,
    OutreachSuppression,
)
from .views import _csv_safe

MIN_SAMPLE_SIZE = 10

SENT_STATUSES = ('accepted', 'delivered', 'opened', 'replied')
PROVIDER_DELIVERED_STATUSES = ('delivered', 'opened', 'replied')
HARD_BOUNCE_STATUSES = ('bounced',)
SOFT_BOUNCE_STATUSES = ('soft_bounced',)
BOUNCE_STATUSES = HARD_BOUNCE_STATUSES + SOFT_BOUNCE_STATUSES
FAILED_STATUSES = ('failed', 'complained')
SUPPRESSED_MSG_STATUSES = ('suppressed',)

QUALIFIED_PROSPECT_STAGES = ('Qualified', 'Converted')
QUALIFIED_LEAD_STAGES = ('Qualified', 'Proposal Sent', 'Won')
MEETING_BOOKED_STATUSES = ('booked', 'rescheduled', 'attended', 'no_show')

VALID_CHANNELS = ('all', 'email', 'linkedin', 'whatsapp', 'sms', 'call')
NON_EMAIL_CHANNELS = ('linkedin', 'whatsapp', 'sms', 'call')

METRIC_DEFINITIONS = {
    'prospects_added': {
        'label': 'Prospects Added',
        'definition': 'Count of OutreachProspect records created within the active filters (archived excluded unless include_archived=true).',
        'denominator': None,
    },
    'prospects_qualified': {
        'label': 'Prospects Qualified',
        'definition': 'Prospects in scope with canonical stage Qualified (includes legacy Converted).',
        'denominator': 'prospects_added',
    },
    'first_outreach': {
        'label': 'First Outreach (Unique Prospects)',
        'definition': 'Distinct prospects with >= 1 live (non-test-mode) outbound email in status accepted/delivered/opened/replied.',
        'denominator': 'prospects_added',
    },
    'total_sent': {
        'label': 'Total Sent',
        'definition': 'Live outbound email messages in status accepted, delivered, opened, or replied. Excludes drafts, scheduled, queued, failed, suppressed, cancelled, and test_mode sends.',
        'denominator': None,
    },
    'provider_confirmed_delivery': {
        'label': 'Provider-Confirmed Delivery',
        'definition': 'Live outbound email messages with explicit provider delivery confirmation (delivered, opened, replied). Does NOT count provider-accepted SMTP/API handoff as delivered.',
        'denominator': 'total_sent',
    },
    'bounce_failure': {
        'label': 'Bounces & Failures',
        'definition': 'Hard bounces (bounced), soft bounces (soft_bounced), and failed/complained outbound messages. Suppressed blocks are reported separately.',
        'denominator': 'total_sent + bounced + failed',
    },
    'replies': {
        'label': 'Replies Received',
        'definition': 'Distinct OutreachEmailThread records in scope with has_reply=True.',
        'denominator': 'first_outreach',
    },
    'positive_replies': {
        'label': 'Positive Replies (Interested)',
        'definition': 'Distinct reply threads in scope classified as Interested.',
        'denominator': 'replies',
    },
    'unsubscribe_suppression': {
        'label': 'Unsubscribes & Suppressions',
        'definition': 'Prospects in Unsubscribed stage plus active OutreachSuppression records (reason=unsubscribed vs total active).',
        'denominator': 'first_outreach',
    },
    'opens_estimate': {
        'label': 'Opens (Estimate Only)',
        'definition': 'Estimated open events reported by provider pixels. NOT proof of human reading (distorted by Apple Mail Privacy Protection and security scanners).',
        'denominator': 'provider_confirmed_delivery',
    },
    'meetings_booked': {
        'label': 'Meetings Booked',
        'definition': 'Consultation records with status booked, rescheduled, attended, or no_show (cancelled shown separately).',
        'denominator': 'first_outreach',
    },
    'meetings_attended': {
        'label': 'Meetings Attended',
        'definition': 'Consultation records with status attended.',
        'denominator': 'meetings_booked',
    },
    'conversion_to_lead': {
        'label': 'Converted to CRM Lead',
        'definition': 'Distinct existing CRMLead records linked from in-scope OutreachProspect rows (no duplicate counting).',
        'denominator': 'prospects_added',
    },
    'conversion_to_deal': {
        'label': 'Converted to CRM Deal',
        'definition': 'Distinct CRMDeal records linked via the prospect\'s CRMLead or CRMClient.',
        'denominator': 'conversion_to_lead',
    },
    'conversion_to_client': {
        'label': 'Converted to CRM Client',
        'definition': 'Distinct CRMClient records linked from in-scope OutreachProspect rows.',
        'denominator': 'prospects_added',
    },
    'sequence_step_performance': {
        'label': 'Sequence Step Performance',
        'definition': 'Aggregated OutreachSequenceExecutionLog outcomes grouped by sequence, step_order, and step_type.',
        'denominator': 'total_executions per step',
    },
    'owner_follow_up_completion': {
        'label': 'Owner Follow-Up Completion',
        'definition': 'Outreach-linked CRMTask completion ratio per assigned owner (Completed / Total Outreach Tasks).',
        'denominator': 'total Outreach-linked tasks per owner',
    },
    'rate_policy': {
        'label': 'Percentage Suppression Policy',
        'definition': f'Percentages are suppressed (returned as null with insufficient_sample=true) whenever denominator is 0 or less than {MIN_SAMPLE_SIZE} to avoid misleading ratios.',
        'denominator': None,
    },
}


def safe_rate(numerator, denominator, min_sample=MIN_SAMPLE_SIZE):
    """
    Calculate percentage strictly when denominator >= min_sample.
    Never divides by zero or reports misleading percentages on tiny samples.
    """
    num = int(numerator or 0)
    den = int(denominator or 0)
    if den == 0:
        return {
            'numerator': num,
            'denominator': 0,
            'rate_pct': None,
            'insufficient_sample': True,
            'min_sample': min_sample,
            'reason': 'zero_denominator',
        }
    if den < min_sample:
        return {
            'numerator': num,
            'denominator': den,
            'rate_pct': None,
            'insufficient_sample': True,
            'min_sample': min_sample,
            'reason': 'tiny_sample',
        }
    return {
        'numerator': num,
        'denominator': den,
        'rate_pct': round((num / den) * 100.0, 2),
        'insufficient_sample': False,
        'min_sample': min_sample,
        'reason': None,
    }


def _parse_bool(raw, default=False):
    if raw is None or str(raw).strip() == '':
        return default
    return str(raw).strip().lower() in ('1', 'true', 'yes', 'on')


def parse_report_filters(params):
    """Validate and parse query parameters. Returns (filters_dict, error_str|None)."""
    tz = timezone.get_current_timezone()
    raw_from = (params.get('date_from') or '').strip()
    raw_to = (params.get('date_to') or '').strip()
    d_from = None
    d_to = None
    if raw_from:
        d_from = parse_date(raw_from)
        if not d_from:
            return None, 'Invalid date_from format. Use YYYY-MM-DD.'
    if raw_to:
        d_to = parse_date(raw_to)
        if not d_to:
            return None, 'Invalid date_to format. Use YYYY-MM-DD.'
    if d_from and d_to and d_to < d_from:
        return None, 'date_to cannot be earlier than date_from.'

    start_dt = timezone.make_aware(datetime.combine(d_from, dt_time.min), tz) if d_from else None
    end_dt = timezone.make_aware(datetime.combine(d_to, dt_time.max), tz) if d_to else None

    campaign = (params.get('campaign') or '').strip()
    if campaign.lower() in ('', 'all'):
        campaign = ''

    owner_raw = (params.get('owner') or '').strip()
    owner_mode = 'all'
    owner_id = None
    if owner_raw.lower() == 'unassigned':
        owner_mode = 'unassigned'
    elif owner_raw and owner_raw.lower() != 'all':
        try:
            owner_id = int(owner_raw)
            owner_mode = 'user'
        except (TypeError, ValueError):
            return None, 'Invalid owner filter. Use a numeric user ID, unassigned, or all.'

    sender = (params.get('sender') or '').strip().lower()
    if sender in ('', 'all'):
        sender = ''

    channel = (params.get('channel') or 'all').strip().lower()
    if channel == '':
        channel = 'all'
    if channel not in VALID_CHANNELS:
        return None, f"Invalid channel filter. Allowed: {', '.join(VALID_CHANNELS)}."

    include_archived = _parse_bool(params.get('include_archived'), default=False)

    return {
        'date_from': d_from,
        'date_to': d_to,
        'start_dt': start_dt,
        'end_dt': end_dt,
        'campaign': campaign,
        'owner_mode': owner_mode,
        'owner_id': owner_id,
        'sender': sender,
        'channel': channel,
        'include_archived': include_archived,
        'timezone': str(tz),
    }, None


def build_outreach_report(filters, role='admin'):
    """
    Compute complete, reconciled Outreach report from live DB records.
    Designed to run in a small constant number of SQL queries regardless of dataset size.
    """
    start_dt = filters['start_dt']
    end_dt = filters['end_dt']
    campaign_id = filters['campaign']
    owner_mode = filters['owner_mode']
    owner_id = filters['owner_id']
    sender = filters['sender']
    channel = filters['channel']
    include_archived = filters['include_archived']
    now = timezone.now()
    email_applicable = channel in ('all', 'email')

    # --- 1. Base Prospect queryset ---
    prospect_qs = OutreachProspect.objects.all()
    if not include_archived:
        prospect_qs = prospect_qs.filter(is_archived=False).exclude(stage='Archived')
    if campaign_id:
        member_subq = OutreachCampaignMember.objects.filter(campaign_id=campaign_id).values('prospect_id')
        prospect_qs = prospect_qs.filter(id__in=Subquery(member_subq))
    if owner_mode == 'user':
        prospect_qs = prospect_qs.filter(owner_id=owner_id)
    elif owner_mode == 'unassigned':
        prospect_qs = prospect_qs.filter(owner__isnull=True)

    # --- 2. Outbound Email Messages (exclude test_mode from live totals!) ---
    base_msg_qs = OutreachEmailMessage.objects.filter(direction='outbound')
    if not include_archived:
        base_msg_qs = base_msg_qs.filter(
            Q(prospect__isnull=True) | (Q(prospect__is_archived=False) & ~Q(prospect__stage='Archived'))
        ).filter(
            Q(campaign__isnull=True) | ~Q(campaign__status='Archived')
        )
    if campaign_id:
        base_msg_qs = base_msg_qs.filter(campaign_id=campaign_id)
    if owner_mode == 'user':
        base_msg_qs = base_msg_qs.filter(prospect__owner_id=owner_id)
    elif owner_mode == 'unassigned':
        base_msg_qs = base_msg_qs.filter(prospect__owner__isnull=True)
    if sender:
        base_msg_qs = base_msg_qs.filter(sender_email__iexact=sender)
    if start_dt or end_dt:
        base_msg_qs = base_msg_qs.annotate(_event_at=Coalesce('sent_at', 'created_at'))
        if start_dt:
            base_msg_qs = base_msg_qs.filter(_event_at__gte=start_dt)
        if end_dt:
            base_msg_qs = base_msg_qs.filter(_event_at__lte=end_dt)

    # Keep test_mode count strictly for reconciliation visibility
    test_mode_excluded = base_msg_qs.filter(test_mode=True).count() if email_applicable else 0
    msg_qs = base_msg_qs.filter(test_mode=False)

    # If sender filter is active, scope prospect-dependent metrics to prospects contacted by that sender
    if sender:
        sender_prospect_subq = msg_qs.filter(prospect_id__isnull=False).values('prospect_id').distinct()
        prospect_qs = prospect_qs.filter(id__in=Subquery(sender_prospect_subq))

    # Date-scoped prospects (for prospects_added, prospects_qualified, conversions)
    prospect_date_qs = prospect_qs
    if start_dt:
        prospect_date_qs = prospect_date_qs.filter(created_at__gte=start_dt)
    if end_dt:
        prospect_date_qs = prospect_date_qs.filter(created_at__lte=end_dt)

    prospect_agg = prospect_date_qs.aggregate(
        prospects_added=Count('id'),
        prospects_qualified=Count('id', filter=Q(stage__in=QUALIFIED_PROSPECT_STAGES)),
        prospects_unsubscribed=Count('id', filter=Q(stage='Unsubscribed')),
        prospects_bounced=Count('id', filter=Q(stage='Bounced')),
        prospects_archived=Count('id', filter=Q(is_archived=True) | Q(stage='Archived')),
    )
    prospects_added = int(prospect_agg['prospects_added'] or 0)
    prospects_qualified = int(prospect_agg['prospects_qualified'] or 0)
    prospects_unsubscribed = int(prospect_agg['prospects_unsubscribed'] or 0)

    # --- 3. Email Delivery Metrics (single SQL aggregate) ---
    if email_applicable:
        msg_agg = msg_qs.aggregate(
            total_sent=Count('id', filter=Q(delivery_status__in=SENT_STATUSES)),
            accepted_only=Count('id', filter=Q(delivery_status='accepted')),
            provider_confirmed_delivery=Count('id', filter=Q(delivery_status__in=PROVIDER_DELIVERED_STATUSES)),
            hard_bounced=Count('id', filter=Q(delivery_status__in=HARD_BOUNCE_STATUSES)),
            soft_bounced=Count('id', filter=Q(delivery_status__in=SOFT_BOUNCE_STATUSES)),
            failed=Count('id', filter=Q(delivery_status__in=FAILED_STATUSES)),
            suppressed_messages=Count('id', filter=Q(delivery_status__in=SUPPRESSED_MSG_STATUSES)),
            opens_estimate=Count('id', filter=Q(delivery_status='opened')),
            first_outreach=Count(
                'prospect_id',
                filter=Q(delivery_status__in=SENT_STATUSES, prospect_id__isnull=False),
                distinct=True,
            ),
        )
        total_sent = int(msg_agg['total_sent'] or 0)
        accepted_only = int(msg_agg['accepted_only'] or 0)
        provider_confirmed_delivery = int(msg_agg['provider_confirmed_delivery'] or 0)
        hard_bounced = int(msg_agg['hard_bounced'] or 0)
        soft_bounced = int(msg_agg['soft_bounced'] or 0)
        bounced = hard_bounced + soft_bounced
        failed = int(msg_agg['failed'] or 0)
        suppressed_messages = int(msg_agg['suppressed_messages'] or 0)
        opens_estimate = int(msg_agg['opens_estimate'] or 0)
        first_outreach = int(msg_agg['first_outreach'] or 0)
    else:
        total_sent = accepted_only = provider_confirmed_delivery = 0
        hard_bounced = soft_bounced = bounced = failed = suppressed_messages = 0
        opens_estimate = first_outreach = 0

    # --- 4. Replies & Positive Replies (distinct threads with has_reply=True) ---
    if email_applicable:
        thread_qs = OutreachEmailThread.objects.filter(has_reply=True)
        if not include_archived:
            thread_qs = thread_qs.filter(is_archived=False).filter(
                Q(prospect__isnull=True) | (Q(prospect__is_archived=False) & ~Q(prospect__stage='Archived'))
            )
        if campaign_id:
            camp_thread_subq = OutreachEmailMessage.objects.filter(campaign_id=campaign_id).values('thread_id')
            thread_qs = thread_qs.filter(id__in=Subquery(camp_thread_subq))
        if owner_mode == 'user':
            thread_qs = thread_qs.filter(Q(prospect__owner_id=owner_id) | Q(assigned_to_id=owner_id))
        elif owner_mode == 'unassigned':
            thread_qs = thread_qs.filter(prospect__owner__isnull=True, assigned_to__isnull=True)
        if sender:
            sender_thread_subq = OutreachEmailMessage.objects.filter(
                direction='outbound', sender_email__iexact=sender, test_mode=False,
            ).values('thread_id')
            thread_qs = thread_qs.filter(id__in=Subquery(sender_thread_subq))
        if start_dt or end_dt:
            thread_qs = thread_qs.annotate(_reply_at=Coalesce('last_message_at', 'created_at'))
            if start_dt:
                thread_qs = thread_qs.filter(_reply_at__gte=start_dt)
            if end_dt:
                thread_qs = thread_qs.filter(_reply_at__lte=end_dt)

        thread_agg = thread_qs.aggregate(
            replies=Count('id', distinct=True),
            positive_replies=Count('id', filter=Q(classification='Interested'), distinct=True),
        )
        replies = int(thread_agg['replies'] or 0)
        positive_replies = int(thread_agg['positive_replies'] or 0)
    else:
        replies = positive_replies = 0

    # --- 5. Unsubscribes & Active Suppressions ---
    sup_qs = OutreachSuppression.objects.filter(is_active=True)
    if not include_archived:
        sup_qs = sup_qs.filter(
            Q(prospect__isnull=True) | (Q(prospect__is_archived=False) & ~Q(prospect__stage='Archived'))
        )
    if campaign_id:
        member_subq = OutreachCampaignMember.objects.filter(campaign_id=campaign_id).values('prospect_id')
        sup_qs = sup_qs.filter(prospect_id__in=Subquery(member_subq))
    if owner_mode == 'user':
        sup_qs = sup_qs.filter(prospect__owner_id=owner_id)
    elif owner_mode == 'unassigned':
        sup_qs = sup_qs.filter(prospect__owner__isnull=True)
    if sender:
        sender_prospect_subq = msg_qs.filter(prospect_id__isnull=False).values('prospect_id').distinct()
        sup_qs = sup_qs.filter(prospect_id__in=Subquery(sender_prospect_subq))
    if start_dt:
        sup_qs = sup_qs.filter(created_at__gte=start_dt)
    if end_dt:
        sup_qs = sup_qs.filter(created_at__lte=end_dt)

    sup_agg = sup_qs.aggregate(
        active_suppressions=Count('id'),
        unsub_suppressions=Count('id', filter=Q(reason='unsubscribed')),
        hard_bounce_suppressions=Count('id', filter=Q(reason='hard_bounce')),
    )
    active_suppressions = int(sup_agg['active_suppressions'] or 0)
    unsub_suppressions = int(sup_agg['unsub_suppressions'] or 0)

    # --- 6. Meetings (Consultation records) ---
    cons_qs = Consultation.objects.all()
    if not include_archived:
        cons_qs = cons_qs.filter(
            Q(prospect__isnull=True) | (Q(prospect__is_archived=False) & ~Q(prospect__stage='Archived'))
        )
    if campaign_id:
        cons_qs = cons_qs.filter(campaign_id=campaign_id)
    if owner_mode == 'user':
        cons_qs = cons_qs.filter(Q(owner_id=owner_id) | Q(prospect__owner_id=owner_id))
    elif owner_mode == 'unassigned':
        cons_qs = cons_qs.filter(owner__isnull=True)
    if sender:
        sender_prospect_subq = msg_qs.filter(prospect_id__isnull=False).values('prospect_id').distinct()
        cons_qs = cons_qs.filter(prospect_id__in=Subquery(sender_prospect_subq))
    if start_dt:
        cons_qs = cons_qs.filter(start_at__gte=start_dt)
    if end_dt:
        cons_qs = cons_qs.filter(start_at__lte=end_dt)

    cons_agg = cons_qs.aggregate(
        meetings_booked=Count('id', filter=Q(status__in=MEETING_BOOKED_STATUSES)),
        meetings_attended=Count('id', filter=Q(status='attended')),
        meetings_no_show=Count('id', filter=Q(status='no_show')),
        meetings_cancelled=Count('id', filter=Q(status='cancelled')),
        meetings_total_records=Count('id'),
    )
    meetings_booked = int(cons_agg['meetings_booked'] or 0)
    meetings_attended = int(cons_agg['meetings_attended'] or 0)
    meetings_no_show = int(cons_agg['meetings_no_show'] or 0)
    meetings_cancelled = int(cons_agg['meetings_cancelled'] or 0)

    # --- 7. CRM Conversions (Lead -> Deal -> Client, strictly distinct, subquery-based) ---
    linked_lead_subq = prospect_date_qs.filter(linked_lead_id__isnull=False).values('linked_lead_id').distinct()
    linked_client_subq = prospect_date_qs.filter(linked_client_id__isnull=False).values('linked_client_id').distinct()

    lead_agg = CRMLead.objects.filter(id__in=Subquery(linked_lead_subq)).aggregate(
        total=Count('id', distinct=True),
        qualified=Count('id', filter=Q(stage__in=QUALIFIED_LEAD_STAGES), distinct=True),
    )
    converted_to_lead = int(lead_agg['total'] or 0)
    qualified_leads = int(lead_agg['qualified'] or 0)

    deal_agg = CRMDeal.objects.filter(
        Q(lead_id__in=Subquery(linked_lead_subq)) | Q(client_id__in=Subquery(linked_client_subq))
    ).aggregate(
        total=Count('id', distinct=True),
        won=Count('id', filter=Q(stage='Won'), distinct=True),
    )
    converted_to_deal = int(deal_agg['total'] or 0)
    won_deals = int(deal_agg['won'] or 0)

    converted_to_client = CRMClient.objects.filter(id__in=Subquery(linked_client_subq)).distinct().count()

    # --- 8. Channel Activity Breakdown ---
    chan_qs = OutreachChannelActivity.objects.all()
    if not include_archived:
        chan_qs = chan_qs.filter(
            Q(prospect__isnull=True) | (Q(prospect__is_archived=False) & ~Q(prospect__stage='Archived'))
        )
    if campaign_id:
        chan_qs = chan_qs.filter(campaign_id=campaign_id)
    if owner_mode == 'user':
        chan_qs = chan_qs.filter(owner_id=owner_id)
    elif owner_mode == 'unassigned':
        chan_qs = chan_qs.filter(owner__isnull=True)
    if sender:
        sender_prospect_subq = msg_qs.filter(prospect_id__isnull=False).values('prospect_id').distinct()
        chan_qs = chan_qs.filter(prospect_id__in=Subquery(sender_prospect_subq))
    if channel != 'all':
        chan_qs = chan_qs.filter(channel=channel)
    if start_dt:
        chan_qs = chan_qs.filter(occurred_at__gte=start_dt)
    if end_dt:
        chan_qs = chan_qs.filter(occurred_at__lte=end_dt)

    chan_rows = list(
        chan_qs.values('channel').annotate(
            total=Count('id'),
            sent_or_completed=Count('id', filter=Q(status__in=('sent', 'completed', 'logged'))),
            reminders=Count('id', filter=Q(status='reminder')),
            blocked=Count('id', filter=Q(status__in=('blocked_opt_out', 'blocked_consent', 'blocked_policy'))),
            failed=Count('id', filter=Q(status='failed')),
        ).order_by('channel')
    )
    channel_breakdown = {r['channel']: {
        'channel': r['channel'],
        'total': int(r['total'] or 0),
        'sent_or_completed': int(r['sent_or_completed'] or 0),
        'reminders': int(r['reminders'] or 0),
        'blocked': int(r['blocked'] or 0),
        'failed': int(r['failed'] or 0),
    } for r in chan_rows}
    # Merge real email outbound messages into the email channel summary when applicable
    if email_applicable:
        em_entry = channel_breakdown.setdefault('email', {
            'channel': 'email', 'total': 0, 'sent_or_completed': 0, 'reminders': 0, 'blocked': 0, 'failed': 0,
        })
        em_entry['email_messages_sent'] = total_sent
        em_entry['email_provider_delivered'] = provider_confirmed_delivery
        em_entry['email_replies'] = replies

    # --- 9. Sequence Step Performance (single grouped query) ---
    seq_log_qs = OutreachSequenceExecutionLog.objects.all()
    if not include_archived:
        seq_log_qs = seq_log_qs.filter(
            Q(prospect__isnull=True) | (Q(prospect__is_archived=False) & ~Q(prospect__stage='Archived'))
        )
    if campaign_id:
        seq_log_qs = seq_log_qs.filter(sequence__campaign_id=campaign_id)
    if owner_mode == 'user':
        seq_log_qs = seq_log_qs.filter(Q(sequence__owner_id=owner_id) | Q(prospect__owner_id=owner_id))
    elif owner_mode == 'unassigned':
        seq_log_qs = seq_log_qs.filter(sequence__owner__isnull=True)
    if sender:
        sender_prospect_subq = msg_qs.filter(prospect_id__isnull=False).values('prospect_id').distinct()
        seq_log_qs = seq_log_qs.filter(prospect_id__in=Subquery(sender_prospect_subq))
    if start_dt:
        seq_log_qs = seq_log_qs.filter(created_at__gte=start_dt)
    if end_dt:
        seq_log_qs = seq_log_qs.filter(created_at__lte=end_dt)

    seq_rows = list(
        seq_log_qs.values('sequence_id', 'sequence__name', 'step_order', 'step_type').annotate(
            total_executions=Count('id'),
            unique_prospects=Count('prospect_id', filter=Q(prospect_id__isnull=False), distinct=True),
            executed=Count('id', filter=Q(outcome='executed')),
            completed=Count('id', filter=Q(outcome='completed')),
            waited=Count('id', filter=Q(outcome='waited')),
            branched=Count('id', filter=Q(outcome='branched')),
            enrolled=Count('id', filter=Q(outcome='enrolled')),
            paused_or_stopped=Count('id', filter=Q(outcome__in=('paused', 'stopped'))),
            failed=Count('id', filter=Q(outcome__in=('failed', 'failed_retryable'))),
        ).order_by('sequence__name', 'step_order')
    )
    sequence_step_performance = [
        {
            'sequence_id': r['sequence_id'],
            'sequence_name': r['sequence__name'] or r['sequence_id'],
            'step_order': r['step_order'],
            'step_type': r['step_type'] or 'unknown',
            'total_executions': int(r['total_executions'] or 0),
            'unique_prospects': int(r['unique_prospects'] or 0),
            'executed': int(r['executed'] or 0),
            'completed': int(r['completed'] or 0),
            'waited': int(r['waited'] or 0),
            'branched': int(r['branched'] or 0),
            'enrolled': int(r['enrolled'] or 0),
            'paused_or_stopped': int(r['paused_or_stopped'] or 0),
            'failed': int(r['failed'] or 0),
            'failure_rate': safe_rate(r['failed'] or 0, r['total_executions'] or 0),
        }
        for r in seq_rows
    ]

    # --- 10. Owner Follow-Up Task Completion (Outreach-linked CRMTask only) ---
    task_qs = CRMTask.objects.filter(
        Q(outreach_prospect__isnull=False) | Q(outreach_campaign__isnull=False) | Q(outreach_thread__isnull=False)
    )
    if not include_archived:
        task_qs = task_qs.filter(
            Q(outreach_prospect__isnull=True) | (Q(outreach_prospect__is_archived=False) & ~Q(outreach_prospect__stage='Archived'))
        )
    if campaign_id:
        task_qs = task_qs.filter(outreach_campaign_id=campaign_id)
    if owner_mode == 'user':
        task_qs = task_qs.filter(assignee_id=owner_id)
    elif owner_mode == 'unassigned':
        task_qs = task_qs.filter(assignee__isnull=True)
    if sender:
        sender_prospect_subq = msg_qs.filter(prospect_id__isnull=False).values('prospect_id').distinct()
        task_qs = task_qs.filter(outreach_prospect_id__in=Subquery(sender_prospect_subq))
    if start_dt:
        task_qs = task_qs.filter(created_at__gte=start_dt)
    if end_dt:
        task_qs = task_qs.filter(created_at__lte=end_dt)

    owner_task_rows = list(
        task_qs.values('assignee_id', 'assignee__username').annotate(
            total=Count('id'),
            completed=Count('id', filter=Q(status='Completed')),
            open=Count('id', filter=~Q(status='Completed')),
            overdue=Count('id', filter=~Q(status='Completed') & Q(due_at__isnull=False, due_at__lt=now)),
        ).order_by(F('assignee__username').asc(nulls_last=True))
    )
    owner_follow_up_completion = [
        {
            'owner_id': r['assignee_id'],
            'owner_name': r['assignee__username'] or 'Unassigned',
            'total': int(r['total'] or 0),
            'completed': int(r['completed'] or 0),
            'open': int(r['open'] or 0),
            'overdue': int(r['overdue'] or 0),
            'completion_rate': safe_rate(r['completed'] or 0, r['total'] or 0),
        }
        for r in owner_task_rows
    ]
    tasks_total_sum = sum(r['total'] for r in owner_follow_up_completion)

    # --- 11. Filter Options (lightweight single queries) ---
    campaign_opts = list(
        OutreachCampaign.objects.all()
        .order_by('name')
        .values('id', 'name', 'status')[:200]
    )
    owner_opts = list(
        User.objects.filter(is_staff=True, is_active=True)
        .order_by('username')
        .values('id', 'username')[:100]
    )
    sender_opts = list(
        OutreachEmailMessage.objects.filter(direction='outbound', test_mode=False)
        .exclude(sender_email='')
        .values_list('sender_email', flat=True)
        .distinct()
        .order_by('sender_email')[:50]
    )

    delivery_attempts_den = total_sent + bounced + failed
    from .outreach_settings_service import get_allowed_export_roles
    allowed_export_roles = get_allowed_export_roles()

    return {
        'role': role,
        'timezone': filters['timezone'],
        'generated_at': now.isoformat(),
        'min_sample_size': MIN_SAMPLE_SIZE,
        'filters': {
            'date_from': filters['date_from'].isoformat() if filters['date_from'] else None,
            'date_to': filters['date_to'].isoformat() if filters['date_to'] else None,
            'campaign': campaign_id or 'all',
            'owner': ('unassigned' if owner_mode == 'unassigned' else (str(owner_id) if owner_mode == 'user' else 'all')),
            'sender': sender or 'all',
            'channel': channel,
            'include_archived': include_archived,
            'email_metrics_applicable': email_applicable,
        },
        'filter_options': {
            'campaigns': campaign_opts,
            'owners': owner_opts,
            'senders': sender_opts,
            'channels': list(VALID_CHANNELS),
        },
        'metrics': {
            'prospects_added': prospects_added,
            'prospects_qualified': prospects_qualified,
            'first_outreach': first_outreach,
            'total_sent': total_sent,
            'accepted_only': accepted_only,
            'provider_confirmed_delivery': provider_confirmed_delivery,
            'bounced': bounced,
            'hard_bounced': hard_bounced,
            'soft_bounced': soft_bounced,
            'failed': failed,
            'suppressed_messages': suppressed_messages,
            'replies': replies,
            'positive_replies': positive_replies,
            'prospects_unsubscribed': prospects_unsubscribed,
            'active_suppressions': active_suppressions,
            'unsub_suppressions': unsub_suppressions,
            'hard_bounce_suppressions': int(sup_agg['hard_bounce_suppressions'] or 0),
            'meetings_booked': meetings_booked,
            'meetings_attended': meetings_attended,
            'meetings_no_show': meetings_no_show,
            'meetings_cancelled': meetings_cancelled,
            'converted_to_lead': converted_to_lead,
            'qualified_leads': qualified_leads,
            'converted_to_deal': converted_to_deal,
            'won_deals': won_deals,
            'converted_to_client': converted_to_client,
        },
        'rates': {
            'qualification_rate': safe_rate(prospects_qualified, prospects_added),
            'first_outreach_rate': safe_rate(first_outreach, prospects_added),
            'confirmed_delivery_rate': safe_rate(provider_confirmed_delivery, total_sent),
            'bounce_failure_rate': safe_rate(bounced + failed, delivery_attempts_den),
            'reply_rate': safe_rate(replies, first_outreach),
            'positive_reply_rate': safe_rate(positive_replies, replies),
            'unsubscribe_rate': safe_rate(max(prospects_unsubscribed, unsub_suppressions), first_outreach),
            'meeting_booked_rate': safe_rate(meetings_booked, first_outreach),
            'meeting_attendance_rate': safe_rate(meetings_attended, meetings_booked),
            'lead_conversion_rate': safe_rate(converted_to_lead, prospects_added),
            'deal_conversion_rate': safe_rate(converted_to_deal, converted_to_lead),
            'client_conversion_rate': safe_rate(converted_to_client, prospects_added),
        },
        'opens_tracking': {
            'opens_estimate': opens_estimate,
            'is_estimate': True,
            'not_proof_of_reading': True,
            'open_rate_estimate': safe_rate(opens_estimate, provider_confirmed_delivery),
            'disclaimer': (
                'Opens are reported as rough estimates only and are NOT proof that a human read the email. '
                'Apple Mail Privacy Protection, corporate link/image scanners, and blocked images distort open counts.'
            ),
        },
        'channel_breakdown': list(channel_breakdown.values()),
        'sequence_step_performance': sequence_step_performance,
        'owner_follow_up_completion': owner_follow_up_completion,
        'reconciliation': {
            'total_sent_equals_accepted_plus_delivered': total_sent == (accepted_only + provider_confirmed_delivery),
            'bounced_equals_hard_plus_soft': bounced == (hard_bounced + soft_bounced),
            'meetings_total_check': (meetings_booked + meetings_cancelled) == int(cons_agg['meetings_total_records'] or 0),
            'owner_tasks_total': tasks_total_sum,
            'test_mode_messages_excluded': test_mode_excluded,
            'archived_prospects_included': include_archived,
            'archived_prospects_in_date_scope': int(prospect_agg['prospects_archived'] or 0),
        },
        'definitions': METRIC_DEFINITIONS,
        'visibility': {
            'export_csv': role in allowed_export_roles,
        },
    }


def _fmt_rate_for_csv(rate_obj):
    if not rate_obj or rate_obj['insufficient_sample'] or rate_obj['rate_pct'] is None:
        return f"N/A ({rate_obj['reason'] if rate_obj else 'unavailable'})"
    return f"{rate_obj['rate_pct']}%"


def build_outreach_reports_csv(report):
    """
    Generate formula-safe CSV summary from a pre-computed report dict.
    Strictly excludes prospect email addresses, private notes, and secrets.
    """
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['Section', 'Metric', 'Group', 'Value', 'Denominator', 'Note'])

    f = report['filters']
    writer.writerow(['Meta', 'Timezone', '', _csv_safe(report['timezone']), '', ''])
    writer.writerow(['Meta', 'Date From', '', _csv_safe(f['date_from'] or 'ALL'), '', ''])
    writer.writerow(['Meta', 'Date To', '', _csv_safe(f['date_to'] or 'ALL'), '', ''])
    writer.writerow(['Meta', 'Campaign', '', _csv_safe(f['campaign']), '', ''])
    writer.writerow(['Meta', 'Owner', '', _csv_safe(f['owner']), '', ''])
    writer.writerow(['Meta', 'Sender', '', _csv_safe(f['sender']), '', ''])
    writer.writerow(['Meta', 'Channel', '', _csv_safe(f['channel']), '', ''])
    writer.writerow(['Meta', 'Include Archived', '', _csv_safe(f['include_archived']), '', ''])

    m = report['metrics']
    r = report['rates']
    summary_rows = [
        ('Prospects Added', m['prospects_added'], '', ''),
        ('Prospects Qualified', m['prospects_qualified'], m['prospects_added'], _fmt_rate_for_csv(r['qualification_rate'])),
        ('First Outreach (Unique Prospects)', m['first_outreach'], m['prospects_added'], _fmt_rate_for_csv(r['first_outreach_rate'])),
        ('Total Sent (Live Only)', m['total_sent'], '', 'Excludes test_mode/draft/queued/failed/suppressed'),
        ('Accepted Only (Not Confirmed Delivered)', m['accepted_only'], m['total_sent'], ''),
        ('Provider-Confirmed Delivery', m['provider_confirmed_delivery'], m['total_sent'], _fmt_rate_for_csv(r['confirmed_delivery_rate'])),
        ('Hard Bounced', m['hard_bounced'], '', ''),
        ('Soft Bounced', m['soft_bounced'], '', ''),
        ('Failed / Complained', m['failed'], '', _fmt_rate_for_csv(r['bounce_failure_rate'])),
        ('Suppressed Messages', m['suppressed_messages'], '', ''),
        ('Replies Received', m['replies'], m['first_outreach'], _fmt_rate_for_csv(r['reply_rate'])),
        ('Positive Replies (Interested)', m['positive_replies'], m['replies'], _fmt_rate_for_csv(r['positive_reply_rate'])),
        ('Prospects Unsubscribed', m['prospects_unsubscribed'], m['first_outreach'], _fmt_rate_for_csv(r['unsubscribe_rate'])),
        ('Active Suppressions', m['active_suppressions'], '', ''),
        ('Meetings Booked', m['meetings_booked'], m['first_outreach'], _fmt_rate_for_csv(r['meeting_booked_rate'])),
        ('Meetings Attended', m['meetings_attended'], m['meetings_booked'], _fmt_rate_for_csv(r['meeting_attendance_rate'])),
        ('Meetings Cancelled', m['meetings_cancelled'], '', ''),
        ('Converted to CRM Lead', m['converted_to_lead'], m['prospects_added'], _fmt_rate_for_csv(r['lead_conversion_rate'])),
        ('Qualified CRM Leads', m['qualified_leads'], m['converted_to_lead'], ''),
        ('Converted to CRM Deal', m['converted_to_deal'], m['converted_to_lead'], _fmt_rate_for_csv(r['deal_conversion_rate'])),
        ('Won CRM Deals', m['won_deals'], m['converted_to_deal'], ''),
        ('Converted to CRM Client', m['converted_to_client'], m['prospects_added'], _fmt_rate_for_csv(r['client_conversion_rate'])),
    ]
    for label, val, den, note in summary_rows:
        writer.writerow(['Metrics', _csv_safe(label), '', val, den, _csv_safe(note)])

    ot = report['opens_tracking']
    writer.writerow([
        'Opens (Estimate)', 'Opens Estimate', '', ot['opens_estimate'],
        ot['open_rate_estimate']['denominator'],
        _csv_safe('ESTIMATE ONLY — NOT PROOF OF READING'),
    ])

    for ch in report['channel_breakdown']:
        writer.writerow([
            'Channel Breakdown', 'Total Activities', _csv_safe(ch['channel']),
            ch['total'], '', _csv_safe(f"completed={ch['sent_or_completed']}, reminders={ch['reminders']}, blocked={ch['blocked']}, failed={ch['failed']}"),
        ])

    for step in report['sequence_step_performance']:
        writer.writerow([
            'Sequence Step Performance',
            _csv_safe(f"{step['sequence_name']} / Step {step['step_order']} ({step['step_type']})"),
            _csv_safe(step['sequence_id']),
            step['total_executions'],
            step['unique_prospects'],
            _csv_safe(f"executed={step['executed']}, completed={step['completed']}, paused_or_stopped={step['paused_or_stopped']}, failed={step['failed']}"),
        ])

    for ow in report['owner_follow_up_completion']:
        writer.writerow([
            'Owner Follow-Up Completion',
            _csv_safe(ow['owner_name']),
            '',
            ow['completed'],
            ow['total'],
            _csv_safe(f"open={ow['open']}, overdue={ow['overdue']}, rate={_fmt_rate_for_csv(ow['completion_rate'])}"),
        ])

    return buf.getvalue()

