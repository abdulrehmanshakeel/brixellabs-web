"""
Canonical Outreach Prospect stage & exception state engine.

Primary stages (non-linear — records are NOT forced through every stage):
  - New Prospect
  - First Outreach
  - Waiting
  - Reply Received
  - Needs Attention
  - Qualified

Exception states:
  - Not Interested
  - Unsubscribed   (immediately suppresses future outreach & stops sequences)
  - Bounced        (sets delivery_blocked=True, creates delivery issue, blocks unsafe retries)
  - Invalid Address (sets delivery_blocked=True, blocks unsafe retries)
  - Archived       (syncs is_archived=True)

Safety guarantees:
  - Atomic row locking via select_for_update() (NO nullable select_related joins for PostgreSQL).
  - Optional optimistic concurrency check (`expected_stage`) -> raises StageConflictError (409).
  - Every stage change writes an append-only OutreachStageHistory row + OutreachAuditEvent.
  - Hard compliance / delivery-block guards prevent Sales or retries from re-sending to
    Unsubscribed, Bounced, or Invalid Address prospects without explicit CRM Admin override.
"""

import uuid

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import (
    CRMLead,
    OutreachEmailMessage,
    OutreachProspect,
    OutreachSequenceEnrollment,
    OutreachStageHistory,
    OutreachSuppression,
)
from .outreach_utils import is_email_suppressed, record_outreach_audit

PRIMARY_STAGES = (
    'New Prospect',
    'First Outreach',
    'Waiting',
    'Reply Received',
    'Needs Attention',
    'Qualified',
)

EXCEPTION_STAGES = (
    'Not Interested',
    'Unsubscribed',
    'Bounced',
    'Invalid Address',
    'Archived',
)

CANONICAL_STAGES = PRIMARY_STAGES + EXCEPTION_STAGES
CANONICAL_STAGE_SET = set(CANONICAL_STAGES)

LEGACY_STAGE_MAP = {
    'New': 'New Prospect',
    'Researching': 'New Prospect',
    'Contacted': 'First Outreach',
    'Engaged': 'Waiting',
    'Replied': 'Reply Received',
    'Converted': 'Qualified',
    'Unqualified': 'Not Interested',
}

DELIVERY_BLOCK_STAGES = frozenset({'Unsubscribed', 'Bounced', 'Invalid Address'})
ACTIVE_OUTREACH_STAGES = frozenset({'New Prospect', 'First Outreach', 'Waiting'})
TERMINAL_STAGES = frozenset({'Qualified', 'Not Interested', 'Unsubscribed', 'Bounced', 'Invalid Address', 'Archived'})

STAGE_DESCRIPTIONS = {
    'New Prospect': 'Fresh target contact added manually or via CSV; no approved outreach sent yet.',
    'First Outreach': 'First approved outreach message recorded or dispatched.',
    'Waiting': 'Awaiting reply after outbound outreach or follow-up.',
    'Reply Received': 'Verified inbound reply received; matching sequences paused automatically.',
    'Needs Attention': 'Flagged by a team member for review with required reason and next action.',
    'Qualified': 'Confirmed fit; ready to link or convert to an existing CRM Lead without duplication.',
    'Not Interested': 'Prospect declined or is not a fit for now.',
    'Unsubscribed': 'Compliance opt-out; immediately added to global suppression list.',
    'Bounced': 'Email bounced; delivery issue recorded and unsafe retries blocked.',
    'Invalid Address': 'Address is malformed/undeliverable; unsafe retries blocked.',
    'Archived': 'Removed from active outreach queue without deleting audit history.',
}


class StageError(Exception):
    """Base error with HTTP status code for safe API responses."""
    http_status = 400


class InvalidStageTransitionError(StageError):
    http_status = 400


class StageConflictError(StageError):
    http_status = 409


class StagePermissionError(StageError):
    http_status = 403


def canonicalize_stage(raw_stage):
    """Normalize canonical or legacy stage name; return None if invalid."""
    val = str(raw_stage or '').strip()
    if val in CANONICAL_STAGE_SET:
        return val
    if val in LEGACY_STAGE_MAP:
        return LEGACY_STAGE_MAP[val]
    # Case-insensitive lookup across canonical + legacy
    lower_map = {s.lower(): s for s in CANONICAL_STAGES}
    for old_k, new_v in LEGACY_STAGE_MAP.items():
        lower_map[old_k.lower()] = new_v
    return lower_map.get(val.lower())


def allowed_targets_for_stage(current_stage, is_admin=False):
    """
    Non-linear flexible transition map.
    Records are NEVER forced through every stage, but hard compliance/delivery
    guards block unsafe retries on Unsubscribed, Bounced, and Invalid Address.
    """
    curr = canonicalize_stage(current_stage) or 'New Prospect'
    if curr in DELIVERY_BLOCK_STAGES:
        if is_admin:
            return [s for s in CANONICAL_STAGES if s != curr]
        # Non-admins may only move between safe non-sending exception/review states
        safe_non_sending = ['Needs Attention', 'Not Interested', 'Archived']
        if curr == 'Bounced':
            safe_non_sending.append('Invalid Address')
        return [s for s in safe_non_sending if s != curr]

    if curr == 'Qualified':
        # Qualified prospects do not silently revert to New Prospect
        return [s for s in CANONICAL_STAGES if s not in ('Qualified', 'New Prospect')]

    if curr == 'Archived':
        return [s for s in CANONICAL_STAGES if s != 'Archived']

    return [s for s in CANONICAL_STAGES if s != curr]


def transition_prospect_stage(
    prospect_id,
    to_stage,
    actor='System',
    reason='',
    next_action=None,
    next_action_at=None,
    source='manual',
    expected_stage=None,
    is_admin=False,
    override_compliance=False,
    metadata=None,
    allow_same_stage=False,
):
    """
    Atomically transition an OutreachProspect to a canonical stage or exception state.
    Uses select_for_update() with NO nullable joins (PostgreSQL safe).
    """
    target = canonicalize_stage(to_stage)
    if not target:
        raise InvalidStageTransitionError(
            f"Invalid stage '{to_stage}'. Valid stages: {', '.join(CANONICAL_STAGES)}."
        )

    clean_reason = str(reason or '').strip()[:255]
    clean_next_action = None if next_action is None else str(next_action).strip()[:255]

    with transaction.atomic():
        try:
            prospect = OutreachProspect.objects.select_for_update().get(pk=prospect_id)
        except OutreachProspect.DoesNotExist:
            raise StageError('Prospect not found.')

        current_raw = prospect.stage
        current = canonicalize_stage(current_raw) or current_raw

        # Optimistic concurrency guard (prevents stale overwrites in races)
        if expected_stage is not None and str(expected_stage).strip() != '':
            exp = canonicalize_stage(expected_stage)
            if exp and current != exp:
                raise StageConflictError(
                    f"Stage was already updated concurrently to '{current}' (expected '{exp}'). Refresh and retry."
                )

        if current == target:
            if allow_same_stage:
                return {'prospect': prospect, 'changed': False, 'history': None, 'paused_enrollments': 0}
            # Allow updating reason/next_action when explicitly flagging Needs Attention again
            if target != 'Needs Attention':
                return {'prospect': prospect, 'changed': False, 'history': None, 'paused_enrollments': 0}

        # Needs Attention strictly requires reason + next action
        if target == 'Needs Attention':
            effective_next = clean_next_action if clean_next_action is not None else (prospect.next_action or '').strip()
            if not clean_reason:
                raise InvalidStageTransitionError('Flagging Needs Attention requires a reason.')
            if not effective_next:
                raise InvalidStageTransitionError('Flagging Needs Attention requires a next action.')

        # Hard compliance & delivery-block protection
        is_blocked_current = current in DELIVERY_BLOCK_STAGES or prospect.delivery_blocked
        if is_blocked_current and target in ACTIVE_OUTREACH_STAGES:
            if not (is_admin and override_compliance and clean_reason):
                if current == 'Unsubscribed' or is_email_suppressed(prospect.email_normalized):
                    raise StageConflictError(
                        "Cannot move an Unsubscribed/suppressed prospect back to active outreach. "
                        "CRM Admin must provide an explicit compliance override reason."
                    )
                raise StageConflictError(
                    f"Delivery is blocked ({current}: {prospect.delivery_blocked_reason or 'unsafe retry blocked'}). "
                    "Fix/verify the email or have CRM Admin override with a documented reason."
                )

        # Qualified cannot silently revert to New Prospect unless admin override
        if current == 'Qualified' and target == 'New Prospect' and not (is_admin and override_compliance and clean_reason):
            raise InvalidStageTransitionError(
                'Qualified prospect cannot revert directly to New Prospect. Use Needs Attention or an exception state.'
            )

        now = timezone.now()
        paused_count = 0

        # Apply stage field + side effects
        prospect.stage = target
        prospect.stage_reason = clean_reason or f'Transitioned to {target}'
        prospect.stage_changed_at = now
        prospect.stage_changed_by = str(actor or 'System')[:128]

        if clean_next_action is not None:
            prospect.next_action = clean_next_action
        if next_action_at is not None:
            prospect.next_action_at = next_action_at

        if target == 'Needs Attention':
            prospect.attention_reason = clean_reason
        elif current == 'Needs Attention':
            prospect.attention_reason = ''

        if target == 'Unsubscribed':
            prospect.delivery_blocked = True
            prospect.delivery_blocked_reason = clean_reason or 'Unsubscribed — future outreach suppressed.'
            OutreachSuppression.objects.update_or_create(
                email_normalized=prospect.email_normalized,
                defaults={
                    'reason': 'unsubscribed',
                    'source': f'stage:{source}',
                    'is_active': True,
                    'prospect': prospect,
                    'notes': clean_reason or 'Suppressed immediately on Unsubscribed stage.',
                    'created_by': str(actor or 'System')[:128],
                },
            )
            paused_count = OutreachSequenceEnrollment.objects.filter(
                prospect=prospect, status__in=('Pending', 'Active'),
            ).update(
                status='Unsubscribed',
                stopped_reason='Unsubscribed — future outreach suppressed.',
                updated_at=now,
            )

        elif target == 'Bounced':
            prospect.delivery_blocked = True
            prospect.delivery_blocked_reason = clean_reason or 'Email bounced — unsafe retries blocked.'
            paused_count = OutreachSequenceEnrollment.objects.filter(
                prospect=prospect, status__in=('Pending', 'Active'),
            ).update(
                status='Bounced',
                stopped_reason='Bounced — unsafe retries blocked.',
                updated_at=now,
            )

        elif target == 'Invalid Address':
            prospect.delivery_blocked = True
            prospect.delivery_blocked_reason = clean_reason or 'Invalid email address — unsafe retries blocked.'
            paused_count = OutreachSequenceEnrollment.objects.filter(
                prospect=prospect, status__in=('Pending', 'Active'),
            ).update(
                status='Stopped',
                stopped_reason='Invalid Address — unsafe retries blocked.',
                updated_at=now,
            )

        elif target == 'Reply Received':
            paused_count = OutreachSequenceEnrollment.objects.filter(
                prospect=prospect, status__in=('Pending', 'Active'),
            ).update(
                status='Paused',
                stopped_reason='Paused automatically on verified inbound reply.',
                updated_at=now,
            )

        elif target == 'Archived':
            prospect.is_archived = True
            prospect.archived_at = now
            prospect.archived_by = str(actor or 'System')[:128]
            paused_count = OutreachSequenceEnrollment.objects.filter(
                prospect=prospect, status__in=('Pending', 'Active'),
            ).update(
                status='Paused',
                stopped_reason='Prospect archived.',
                updated_at=now,
            )

        elif target == 'Not Interested':
            paused_count = OutreachSequenceEnrollment.objects.filter(
                prospect=prospect, status__in=('Pending', 'Active'),
            ).update(
                status='Stopped',
                stopped_reason='Marked Not Interested.',
                updated_at=now,
            )

        elif target in ACTIVE_OUTREACH_STAGES:
            # Explicit admin compliance override clears block on active outreach transition
            if is_blocked_current and is_admin and override_compliance:
                prospect.delivery_blocked = False
                prospect.delivery_blocked_reason = ''
                if current == 'Unsubscribed':
                    OutreachSuppression.objects.filter(
                        email_normalized=prospect.email_normalized, is_active=True,
                    ).update(is_active=False, updated_at=now)
            if current == 'Archived':
                prospect.is_archived = False
                prospect.archived_at = None
                prospect.archived_by = ''

        elif current == 'Archived' and target not in ('Archived',):
            prospect.is_archived = False
            prospect.archived_at = None
            prospect.archived_by = ''

        prospect.save()

        hist = OutreachStageHistory.objects.create(
            prospect=prospect,
            from_stage=current,
            to_stage=target,
            reason=prospect.stage_reason,
            next_action=prospect.next_action,
            source=str(source or 'manual')[:48],
            actor=str(actor or 'System')[:128],
            metadata={
                **(metadata if isinstance(metadata, dict) else {}),
                'override_compliance': bool(override_compliance),
                'paused_enrollments': paused_count,
                'delivery_blocked': prospect.delivery_blocked,
            },
        )

        record_outreach_audit(
            action='prospect_stage_changed',
            summary=(
                f"Stage changed {current} -> {target} for '{prospect.full_name}' "
                f"by {actor}. Reason: {prospect.stage_reason}"
            ),
            actor=actor,
            prospect=prospect,
            lead=prospect.linked_lead,
            client=prospect.linked_client,
            metadata={
                'from_stage': current,
                'to_stage': target,
                'reason': prospect.stage_reason,
                'source': source,
                'paused_enrollments': paused_count,
                'override_compliance': bool(override_compliance),
            },
        )

    return {
        'prospect': prospect,
        'changed': True,
        'history': hist,
        'paused_enrollments': paused_count,
    }


def record_first_approved_outreach(prospect_id, actor='System', reason='First approved outreach recorded.', metadata=None):
    """
    Safely advance a New Prospect -> First Outreach after approved outbound dispatch.
    Blocks immediately if delivery_blocked or globally suppressed.
    Does NOT overwrite Waiting, Reply Received, Needs Attention, or Qualified.
    """
    with transaction.atomic():
        try:
            prospect = OutreachProspect.objects.select_for_update().get(pk=prospect_id)
        except OutreachProspect.DoesNotExist:
            raise StageError('Prospect not found.')

        if prospect.delivery_blocked or is_email_suppressed(prospect.email_normalized):
            raise StageConflictError(
                f"Outreach blocked for {prospect.email_normalized}: "
                f"{prospect.delivery_blocked_reason or 'address is globally suppressed.'}"
            )
        curr = canonicalize_stage(prospect.stage) or prospect.stage
        if curr != 'New Prospect':
            return {'prospect': prospect, 'changed': False, 'history': None}

    return transition_prospect_stage(
        prospect_id=prospect_id,
        to_stage='First Outreach',
        actor=actor,
        reason=reason,
        source='first_outreach',
        expected_stage=curr,
        metadata=metadata,
    )


def convert_or_link_qualified_prospect(prospect_id, actor='System', service='Outreach Inquiry', ip_address=None):
    """
    Link/convert a Qualified (or active) prospect into existing CRM Leads WITHOUT duplication.
    - If prospect already has linked_lead -> returns existing lead (already_linked=True).
    - If an existing CRMLead matches email__iexact -> links to it (matched_existing=True).
    - Otherwise creates exactly ONE CRMLead with stage='Qualified' and links it.
    Uses select_for_update() with NO nullable joins (PostgreSQL safe).
    """
    from .crm_views import record_lead_activity

    with transaction.atomic():
        try:
            prospect = OutreachProspect.objects.select_for_update().get(pk=prospect_id)
        except OutreachProspect.DoesNotExist:
            raise StageError('Prospect not found.')

        if prospect.linked_lead_id:
            lead = CRMLead.objects.get(pk=prospect.linked_lead_id)
            return {
                'prospect': prospect,
                'lead': lead,
                'created': False,
                'already_linked': True,
                'matched_existing': False,
            }

        existing_lead = CRMLead.objects.filter(email__iexact=prospect.email_normalized).order_by('created_at').first()
        created = False
        matched_existing = False
        if existing_lead:
            lead = existing_lead
            matched_existing = True
        else:
            lead = CRMLead.objects.create(
                id=f"lead-{uuid.uuid4().hex[:10]}",
                name=prospect.full_name or prospect.email_normalized,
                email=prospect.email_normalized,
                phone=prospect.phone or '',
                company=prospect.company_name or '',
                country=prospect.country or '',
                service=prospect.service_fit or service or 'Outreach Inquiry',
                source=f"Outreach ({prospect.source or 'Manual'})",
                stage='Qualified',
                priority=prospect.priority or 'Medium',
                owner=prospect.owner,
                project_brief=prospect.notes or '',
            )
            created = True

        # Ensure prospect cannot already be linked by race (OneToOne constraint guards DB too)
        try:
            prospect.linked_lead = lead
            prospect.save(update_fields=['linked_lead', 'updated_at'])
        except IntegrityError:
            lead = CRMLead.objects.get(pk=lead.id)
            raise StageConflictError('This CRM Lead is already linked to another Outreach prospect.')

    # Transition prospect to Qualified if not already Qualified
    curr = canonicalize_stage(prospect.stage) or prospect.stage
    if curr != 'Qualified' and curr not in DELIVERY_BLOCK_STAGES:
        transition_prospect_stage(
            prospect_id=prospect.id,
            to_stage='Qualified',
            actor=actor,
            reason=f"{'Linked to existing' if matched_existing else 'Converted to'} CRM Lead {lead.id}.",
            source='crm_lead_link',
            metadata={'lead_id': lead.id, 'matched_existing': matched_existing, 'created': created},
        )
        prospect.refresh_from_db()

    record_lead_activity(
        lead,
        'created' if created else 'updated',
        f"{'Converted' if created else 'Linked'} from Outreach Prospect '{prospect.full_name}' ({prospect.id}) by {actor}.",
        actor=actor,
    )
    return {
        'prospect': prospect,
        'lead': lead,
        'created': created,
        'already_linked': False,
        'matched_existing': matched_existing,
    }
