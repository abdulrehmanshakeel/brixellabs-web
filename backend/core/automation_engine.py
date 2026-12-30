"""
Safe, database-driven CRM Automation Center engine.
- ZERO arbitrary code execution, eval(), exec(), or user-supplied scripts.
- Strictly allowlisted triggers, condition fields/operators, and action types.
- DB-backed execution queue with idempotency keys, exponential backoff retries,
  dead-letter alerts, loop prevention, timezone/business-hours scheduling, and
  zero-side-effect dry-run mode.
"""

import logging
import threading
import uuid
from datetime import datetime, time as dt_time, timedelta
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .emails import get_email_integration_status, send_crm_email
from .models import (
    AuditLog,
    CRMAutomationRun,
    CRMAutomationWorkflow,
    CRMClient,
    CRMDeal,
    CRMEmailLog,
    CRMInvoice,
    CRMLead,
    CRMProposal,
    CRMTask,
    Inquiry,
)
from .notifications_service import create_notification_safe, notify_role_users

logger = logging.getLogger(__name__)

# Thread-local guard preventing infinite automation loops
_LOOP_STATE = threading.local()
MAX_AUTOMATION_DEPTH = 1

TRIGGER_EVENTS = {
    'inquiry_created': {
        'label': 'New website inquiry',
        'entity_type': 'inquiry',
        'requires_integration': '',
        'description': 'Fires when a new website inquiry is submitted.',
    },
    'proposal_sent': {
        'label': 'Proposal sent',
        'entity_type': 'proposal',
        'requires_integration': '',
        'description': 'Schedules follow-up after a proposal is sent; auto-cancels if client responds or status changes.',
    },
    'consultation_booked': {
        'label': 'Consultation booked',
        'entity_type': 'consultation',
        'requires_integration': 'cal.com',
        'description': 'Requires Cal.com webhook/API setup before live bookings can trigger this workflow.',
    },
    'deal_won': {
        'label': 'Deal won',
        'entity_type': 'deal',
        'requires_integration': '',
        'description': 'Creates/links client and onboarding task when required contact/client details exist.',
    },
    'invoice_due_overdue': {
        'label': 'Invoice due / overdue',
        'entity_type': 'invoice',
        'requires_integration': '',
        'description': 'Sends/queues reminder for due/overdue invoices; auto-cancels once Paid or Cancelled.',
    },
    'task_approaching_deadline': {
        'label': 'Task approaching deadline',
        'entity_type': 'task',
        'requires_integration': '',
        'description': 'Notifies the assigned team member ahead of a task deadline.',
    },
}

ALLOWED_CONDITION_FIELDS = (
    'service', 'country', 'source', 'budget', 'email', 'company',
    'status', 'stage', 'currency', 'estimated_value', 'total', 'balance',
    'priority', 'has_email', 'has_client', 'has_assignee', 'days_overdue',
)

CONDITION_OPERATORS = (
    'equals', 'not_equals', 'contains', 'in', 'not_in',
    'gte', 'lte', 'is_set', 'not_empty',
)

ALLOWED_ACTION_TYPES = {
    'create_or_update_lead': 'Create or update CRM Lead safely (duplicate-aware)',
    'send_acknowledgement_email': 'Send acknowledgement email (only if Email Center configured)',
    'notify_admin': 'Send in-app notification to CRM Admin',
    'schedule_followup_task': 'Schedule follow-up CRM task (auto-cancelled on proposal response)',
    'link_or_create_consultation': 'Link/create consultation record (requires Cal.com integration)',
    'create_or_update_client': 'Create or update CRM Client (only when required info exists)',
    'create_onboarding_task': 'Create project onboarding task (only when required info exists)',
    'send_invoice_reminder': 'Send invoice due/overdue reminder (stops once Paid/Cancelled)',
    'notify_task_assignee': 'Notify assigned team member in-app',
}

APPROVED_DEFAULT_WORKFLOWS = [
    {
        'id': 'wf-inquiry-intake',
        'name': 'New Website Inquiry Intake',
        'description': 'Creates/updates a CRM lead safely, sends acknowledgement only if Email Center is configured (and not already sent), and notifies CRM Admin.',
        'trigger_event': 'inquiry_created',
        'is_enabled': True,
        'is_system': True,
        'requires_integration': '',
        'conditions': [{'field': 'email', 'operator': 'not_empty', 'value': True}],
        'actions': [
            {'type': 'create_or_update_lead', 'config': {}},
            {'type': 'send_acknowledgement_email', 'config': {'skip_if_already_sent': True}},
            {'type': 'notify_admin', 'config': {'event_type': 'new_inquiry', 'severity': 'info'}},
        ],
        'delay_minutes': 0,
        'respect_business_hours': False,
        'business_hours_start': 9,
        'business_hours_end': 18,
        'business_days': [0, 1, 2, 3, 4],
        'max_retries': 3,
    },
    {
        'id': 'wf-proposal-followup',
        'name': 'Proposal Sent Follow-Up',
        'description': 'Schedules a follow-up task 2 business days after a proposal is sent; automatically cancels if the client responds or proposal status changes.',
        'trigger_event': 'proposal_sent',
        'is_enabled': True,
        'is_system': True,
        'requires_integration': '',
        'conditions': [{'field': 'status', 'operator': 'equals', 'value': 'Sent'}],
        'actions': [
            {'type': 'schedule_followup_task', 'config': {'due_in_hours': 48, 'priority': 'Medium'}},
        ],
        'delay_minutes': 0,
        'respect_business_hours': True,
        'business_hours_start': 9,
        'business_hours_end': 18,
        'business_days': [0, 1, 2, 3, 4],
        'max_retries': 3,
    },
    {
        'id': 'wf-consultation-booked',
        'name': 'Consultation Booked Confirmation',
        'description': 'Disabled until Cal.com webhook/API integration is configured. Links/creates consultation record and sends confirmation when configured.',
        'trigger_event': 'consultation_booked',
        'is_enabled': False,
        'is_system': True,
        'requires_integration': 'cal.com',
        'conditions': [],
        'actions': [
            {'type': 'link_or_create_consultation', 'config': {}},
            {'type': 'send_acknowledgement_email', 'config': {'subject_prefix': 'Consultation Confirmed'}},
        ],
        'delay_minutes': 0,
        'respect_business_hours': False,
        'business_hours_start': 9,
        'business_hours_end': 18,
        'business_days': [0, 1, 2, 3, 4],
        'max_retries': 3,
    },
    {
        'id': 'wf-deal-won-onboarding',
        'name': 'Deal Won Onboarding',
        'description': 'When a deal is marked Won and required client/contact info exists, creates/links the CRM Client and creates a project onboarding task.',
        'trigger_event': 'deal_won',
        'is_enabled': True,
        'is_system': True,
        'requires_integration': '',
        'conditions': [{'field': 'stage', 'operator': 'equals', 'value': 'Won'}],
        'actions': [
            {'type': 'create_or_update_client', 'config': {}},
            {'type': 'create_onboarding_task', 'config': {'due_in_hours': 24, 'priority': 'High'}},
        ],
        'delay_minutes': 0,
        'respect_business_hours': False,
        'business_hours_start': 9,
        'business_hours_end': 18,
        'business_days': [0, 1, 2, 3, 4],
        'max_retries': 3,
    },
    {
        'id': 'wf-invoice-overdue-reminder',
        'name': 'Invoice Due / Overdue Reminder',
        'description': 'Reminds admin (and emails client only if Email Center is configured) for overdue invoices. Stops automatically once Paid or Cancelled.',
        'trigger_event': 'invoice_due_overdue',
        'is_enabled': True,
        'is_system': True,
        'requires_integration': '',
        'conditions': [{'field': 'balance', 'operator': 'gte', 'value': 0.01}],
        'actions': [
            {'type': 'send_invoice_reminder', 'config': {'send_email': True}},
        ],
        'delay_minutes': 0,
        'respect_business_hours': True,
        'business_hours_start': 9,
        'business_hours_end': 18,
        'business_days': [0, 1, 2, 3, 4],
        'max_retries': 3,
    },
    {
        'id': 'wf-task-deadline-notify',
        'name': 'Task Approaching Deadline Alert',
        'description': 'Notifies the assigned team member when a task deadline is approaching (deduplicated per task deadline).',
        'trigger_event': 'task_approaching_deadline',
        'is_enabled': True,
        'is_system': True,
        'requires_integration': '',
        'conditions': [{'field': 'has_assignee', 'operator': 'equals', 'value': True}],
        'actions': [
            {'type': 'notify_task_assignee', 'config': {}},
        ],
        'delay_minutes': 0,
        'respect_business_hours': False,
        'business_hours_start': 9,
        'business_hours_end': 18,
        'business_days': [0, 1, 2, 3, 4],
        'max_retries': 3,
    },
]


def get_automation_metadata():
    """Returns strict declarative schemas & honest scheduler info for the Admin UI."""
    email_status = get_email_integration_status()
    return {
        'timezone': str(timezone.get_current_timezone()),
        'triggers': [{'key': k, **v} for k, v in TRIGGER_EVENTS.items()],
        'condition_fields': list(ALLOWED_CONDITION_FIELDS),
        'condition_operators': list(CONDITION_OPERATORS),
        'actions': [{'key': k, 'label': v} for k, v in ALLOWED_ACTION_TYPES.items()],
        'email_configured': email_status['configured'],
        'email_reason': email_status['reason'],
        'calcom_configured': False,
        'scheduler': {
            'mode': 'database_queue_manual_or_cron',
            'background_worker_installed': False,
            'management_command': 'python manage.py run_crm_automations',
            'recommended_option': (
                'No Celery/Redis worker exists in this Vercel serverless repo. '
                'Simplest reliable option: schedule a Vercel Cron Job (or GitHub Actions workflow) '
                'every 5-15 minutes to invoke the secured scheduler/management command. '
                'Approval required before adding cron infrastructure.'
            ),
        },
    }


def seed_default_workflows():
    """Idempotently seeds the 6 approved system workflows without overwriting admin customizations."""
    created_count = 0
    for wf in APPROVED_DEFAULT_WORKFLOWS:
        _, created = CRMAutomationWorkflow.objects.get_or_create(
            id=wf['id'],
            defaults={
                'name': wf['name'],
                'description': wf['description'],
                'trigger_event': wf['trigger_event'],
                'is_enabled': wf['is_enabled'],
                'is_system': True,
                'requires_integration': wf['requires_integration'],
                'conditions': wf['conditions'],
                'actions': wf['actions'],
                'delay_minutes': wf['delay_minutes'],
                'respect_business_hours': wf['respect_business_hours'],
                'business_hours_start': wf['business_hours_start'],
                'business_hours_end': wf['business_hours_end'],
                'business_days': wf['business_days'],
                'max_retries': wf['max_retries'],
                'created_by': 'System Seed',
                'updated_by': 'System Seed',
            },
        )
        if created:
            created_count += 1
    return created_count


def _has_forbidden_config_key(obj):
    forbidden = {'code', 'script', 'eval', 'exec', 'python', 'js', 'command', 'shell'}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in forbidden or _has_forbidden_config_key(v):
                return True
    elif isinstance(obj, list):
        return any(_has_forbidden_config_key(item) for item in obj)
    return False


def _parse_strict_int(raw_value, label):
    if isinstance(raw_value, bool):
        raise ValueError(f"{label} must be an integer, not a boolean.")
    try:
        return int(raw_value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be an integer.")


def validate_workflow_definition(trigger_event, conditions, actions, delay_minutes=0,
                                 respect_business_hours=False, bh_start=9, bh_end=18,
                                 business_days=None, max_retries=3):
    """Strictly validates a workflow definition against allowlists — zero arbitrary code allowed."""
    if trigger_event not in TRIGGER_EVENTS:
        raise ValueError(f"Unsupported trigger_event '{trigger_event}'.")

    if not isinstance(conditions, list) or len(conditions) > 20:
        raise ValueError("Conditions must be a list of at most 20 rules.")
    clean_conditions = []
    for i, rule in enumerate(conditions, start=1):
        if not isinstance(rule, dict):
            raise ValueError(f"Condition #{i} must be an object.")
        field = str(rule.get('field') or '').strip()
        op = str(rule.get('operator') or '').strip()
        if field not in ALLOWED_CONDITION_FIELDS:
            raise ValueError(f"Condition #{i} uses unsupported field '{field}'.")
        if op not in CONDITION_OPERATORS:
            raise ValueError(f"Condition #{i} uses unsupported operator '{op}'.")
        clean_conditions.append({'field': field, 'operator': op, 'value': rule.get('value')})

    if not isinstance(actions, list) or len(actions) == 0 or len(actions) > 10:
        raise ValueError("Actions must contain between 1 and 10 allowlisted steps.")
    clean_actions = []
    for i, act in enumerate(actions, start=1):
        if not isinstance(act, dict):
            raise ValueError(f"Action #{i} must be an object.")
        atype = str(act.get('type') or '').strip()
        if atype not in ALLOWED_ACTION_TYPES:
            raise ValueError(f"Action #{i} uses unsupported action type '{atype}'.")
        cfg = act.get('config') if isinstance(act.get('config'), dict) else {}
        # Reject any script/code keys defensively (including nested objects/lists)
        if _has_forbidden_config_key(cfg):
            raise ValueError(f"Action #{i} cannot contain script or command configuration.")
        if 'due_in_hours' in cfg and cfg['due_in_hours'] not in (None, ''):
            dih = _parse_strict_int(cfg['due_in_hours'], f"Action #{i} due_in_hours")
            if dih < 1 or dih > 720:
                raise ValueError(f"Action #{i} due_in_hours must be between 1 and 720.")
        clean_actions.append({'type': atype, 'config': cfg})

    delay_val = _parse_strict_int(delay_minutes, "delay_minutes")
    if delay_val < 0 or delay_val > 43200:
        raise ValueError("delay_minutes must be between 0 and 43200 (30 days).")

    retries_val = _parse_strict_int(max_retries, "max_retries")
    if retries_val < 0 or retries_val > 10:
        raise ValueError("max_retries must be between 0 and 10.")

    start_h = _parse_strict_int(bh_start, "Business hours start")
    end_h = _parse_strict_int(bh_end, "Business hours end")
    if not (0 <= start_h < end_h <= 24):
        raise ValueError("Business hours must satisfy 0 <= start < end <= 24.")

    days = business_days if business_days is not None else [0, 1, 2, 3, 4]
    if not isinstance(days, list) or not all(isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6 for d in days):
        raise ValueError("business_days must be a list of integers 0 (Mon) through 6 (Sun).")
    if respect_business_hours and len(days) == 0:
        raise ValueError("Select at least one business day when respect_business_hours is enabled.")

    return {
        'conditions': clean_conditions,
        'actions': clean_actions,
        'delay_minutes': delay_val,
        'business_hours_start': start_h,
        'business_hours_end': end_h,
        'business_days': sorted(set(days)),
        'max_retries': retries_val,
    }


def _to_decimal_safe(val):
    try:
        d = Decimal(str(val))
        return d if d.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def _parse_bool_strict(val):
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, Decimal)) and not isinstance(val, bool):
        if val == 1:
            return True
        if val == 0:
            return False
    text = str(val or '').strip().lower()
    if text in ('true', '1', 'yes'):
        return True
    if text in ('false', '0', 'no'):
        return False
    return None


def evaluate_conditions(conditions, payload):
    """Pure declarative condition evaluation. Returns (matched: bool, trace: list[dict])."""
    trace = []
    all_matched = True
    for rule in (conditions or []):
        field = rule.get('field')
        op = rule.get('operator')
        expected = rule.get('value')
        actual = payload.get(field)
        matched = False

        if op == 'is_set':
            matched = actual is not None
        elif op == 'not_empty':
            matched = bool(str(actual).strip()) if actual is not None and not isinstance(actual, bool) else bool(actual)
        elif op == 'equals':
            if isinstance(expected, bool) or isinstance(actual, bool):
                a_bool, e_bool = _parse_bool_strict(actual), _parse_bool_strict(expected)
                matched = a_bool is not None and e_bool is not None and a_bool == e_bool
            else:
                matched = str(actual or '').strip().lower() == str(expected or '').strip().lower()
        elif op == 'not_equals':
            if isinstance(expected, bool) or isinstance(actual, bool):
                a_bool, e_bool = _parse_bool_strict(actual), _parse_bool_strict(expected)
                matched = a_bool is not None and e_bool is not None and a_bool != e_bool
            else:
                matched = str(actual or '').strip().lower() != str(expected or '').strip().lower()
        elif op == 'contains':
            matched = str(expected or '').strip().lower() in str(actual or '').strip().lower()
        elif op == 'in':
            opts = expected if isinstance(expected, list) else [x.strip() for x in str(expected or '').split(',') if x.strip()]
            matched = str(actual or '').strip().lower() in {str(o).strip().lower() for o in opts}
        elif op == 'not_in':
            opts = expected if isinstance(expected, list) else [x.strip() for x in str(expected or '').split(',') if x.strip()]
            matched = str(actual or '').strip().lower() not in {str(o).strip().lower() for o in opts}
        elif op == 'gte':
            a_dec, e_dec = _to_decimal_safe(actual), _to_decimal_safe(expected)
            matched = a_dec is not None and e_dec is not None and a_dec >= e_dec
        elif op == 'lte':
            a_dec, e_dec = _to_decimal_safe(actual), _to_decimal_safe(expected)
            matched = a_dec is not None and e_dec is not None and a_dec <= e_dec

        trace.append({
            'field': field,
            'operator': op,
            'expected': expected,
            'actual': actual,
            'matched': matched,
        })
        if not matched:
            all_matched = False

    return all_matched, trace


def compute_scheduled_time(base_dt, delay_minutes=0, respect_business_hours=False,
                           bh_start=9, bh_end=18, business_days=None):
    """
    Computes timezone-aware execution timestamp in settings.TIME_ZONE (Asia/Karachi).
    Shifts into the next valid local business window when respect_business_hours is True.
    """
    tz = timezone.get_current_timezone()
    target = (base_dt or timezone.now()) + timedelta(minutes=max(0, int(delay_minutes or 0)))
    if not respect_business_hours:
        return target

    days = set(business_days if business_days else [0, 1, 2, 3, 4])
    local = timezone.localtime(target, tz)
    start_h = max(0, min(23, int(bh_start)))
    end_h = max(start_h + 1, min(24, int(bh_end)))

    for _ in range(14):  # Search up to 2 weeks ahead
        if local.weekday() in days:
            if local.hour < start_h:
                candidate = datetime.combine(local.date(), dt_time(start_h, 0))
                return timezone.make_aware(candidate, tz)
            if start_h <= local.hour < end_h:
                return local
        next_date = local.date() + timedelta(days=1)
        local = timezone.make_aware(datetime.combine(next_date, dt_time(start_h, 0)), tz)

    return target


def dry_run_workflow(workflow, payload, base_dt=None):
    """
    Simulates trigger match, condition trace, scheduling, and planned actions.
    Strictly ZERO side effects: sends no emails, creates/updates no DB rows.
    """
    safe_payload = payload if isinstance(payload, dict) else {}
    matched, trace = evaluate_conditions(workflow.conditions, safe_payload)
    scheduled_for = compute_scheduled_time(
        base_dt or timezone.now(),
        delay_minutes=workflow.delay_minutes,
        respect_business_hours=workflow.respect_business_hours,
        bh_start=workflow.business_hours_start,
        bh_end=workflow.business_hours_end,
        business_days=workflow.business_days,
    )
    email_status = get_email_integration_status()
    planned = []
    for act in (workflow.actions or []):
        atype = act.get('type')
        note = ALLOWED_ACTION_TYPES.get(atype, atype)
        ready = True
        if atype == 'link_or_create_consultation':
            ready = False
            note = 'Blocked: Cal.com webhook/API integration not configured yet (no fake consultation created).'
        elif atype in ('send_acknowledgement_email', 'send_invoice_reminder') and not email_status['configured']:
            ready = False
            note = f"Email step would skip: {email_status['reason']}"
        planned.append({
            'type': atype,
            'would_execute': bool(matched and workflow.is_enabled and ready),
            'ready': ready,
            'summary': note,
        })

    return {
        'dry_run': True,
        'side_effects': False,
        'workflow_id': workflow.id,
        'workflow_enabled': workflow.is_enabled,
        'trigger_event': workflow.trigger_event,
        'requires_integration': workflow.requires_integration,
        'conditions_matched': matched,
        'condition_trace': trace,
        'timezone': str(timezone.get_current_timezone()),
        'scheduled_for': scheduled_for.isoformat(),
        'planned_actions': planned,
    }


def is_inside_automation():
    return bool(getattr(_LOOP_STATE, 'active', False))


def enqueue_automation_event(trigger_event, entity_type, entity_id, payload=None,
                             dedupe_suffix='', depth=0, origin='event'):
    """
    Matches enabled workflows for `trigger_event` and queues idempotent CRMAutomationRun rows.
    Blocks recursive triggering (loop prevention) whenever active or depth >= MAX_AUTOMATION_DEPTH.
    """
    if is_inside_automation() or depth >= MAX_AUTOMATION_DEPTH:
        logger.warning(f"Loop guard blocked automation trigger '{trigger_event}' (depth={depth}, origin={origin}).")
        return []
    if trigger_event not in TRIGGER_EVENTS:
        return []

    now = timezone.now()
    safe_payload = payload if isinstance(payload, dict) else {}
    workflows = CRMAutomationWorkflow.objects.filter(trigger_event=trigger_event, is_enabled=True)
    created_runs = []

    for wf in workflows:
        idemp_key = f"{trigger_event}:{entity_type}:{entity_id}"
        if dedupe_suffix:
            idemp_key = f"{idemp_key}:{dedupe_suffix}"
        idemp_key = idemp_key[:180]

        if CRMAutomationRun.objects.filter(workflow=wf, idempotency_key=idemp_key).exists():
            continue

        sched = compute_scheduled_time(
            now,
            delay_minutes=wf.delay_minutes,
            respect_business_hours=wf.respect_business_hours,
            bh_start=wf.business_hours_start,
            bh_end=wf.business_hours_end,
            business_days=wf.business_days,
        )
        try:
            with transaction.atomic():
                run = CRMAutomationRun.objects.create(
                    id=f"run-{uuid.uuid4().hex[:10]}",
                    workflow=wf,
                    trigger_event=trigger_event,
                    entity_type=str(entity_type)[:32],
                    entity_id=str(entity_id)[:64],
                    idempotency_key=idemp_key,
                    payload=safe_payload,
                    status='queued',
                    scheduled_for=sched,
                    max_retries=wf.max_retries,
                    depth=depth + 1,
                    origin=str(origin)[:64],
                )
                created_runs.append(run)
        except IntegrityError:
            # Duplicate event race safely absorbed by DB UniqueConstraint
            continue

    return created_runs


def cancel_pending_runs(entity_type, entity_id, trigger_event=None, reason='Superseded by state change'):
    """Cancels queued/failed runs when source record state invalidates the pending automation."""
    qs = CRMAutomationRun.objects.filter(
        entity_type=str(entity_type),
        entity_id=str(entity_id),
        status__in=['queued', 'failed'],
    )
    if trigger_event:
        qs = qs.filter(trigger_event=trigger_event)
    now = timezone.now()
    count = qs.update(
        status='cancelled',
        cancel_reason=str(reason or '')[:255],
        completed_at=now,
        next_attempt_at=None,
    )
    return count


def _check_live_stop_condition(run):
    """Re-checks authoritative live DB state before executing any delayed/retried run."""
    if not run.workflow.is_enabled:
        return ('skipped', 'Workflow disabled before execution.')

    if run.trigger_event == 'proposal_sent' and run.entity_type == 'proposal':
        prop = CRMProposal.objects.filter(pk=run.entity_id).first()
        if not prop:
            return ('cancelled', 'Proposal no longer exists.')
        if prop.status != 'Sent':
            return ('cancelled', f"Proposal status changed to '{prop.status}'; follow-up stopped.")

    if run.trigger_event == 'invoice_due_overdue' and run.entity_type == 'invoice':
        inv = CRMInvoice.objects.filter(pk=run.entity_id).first()
        if not inv:
            return ('cancelled', 'Invoice no longer exists.')
        if inv.status in ('Paid', 'Cancelled') or inv.balance <= Decimal('0.00'):
            return ('cancelled', f"Invoice is '{inv.status}' (balance {inv.balance}); reminder stopped.")

    return (None, '')


def _execute_action(run, action_spec):
    atype = action_spec.get('type')
    cfg = action_spec.get('config') or {}
    payload = run.payload or {}

    if atype == 'create_or_update_lead':
        inq = Inquiry.objects.filter(pk=run.entity_id).first() if run.entity_type == 'inquiry' else None
        if not inq:
            return {'type': atype, 'status': 'skipped', 'summary': 'Inquiry record not found.'}
        lead = CRMLead.objects.filter(source_inquiry=inq).first()
        if lead:
            return {'type': atype, 'status': 'completed', 'summary': f'Lead {lead.id} already linked.', 'created_ref': lead.id}
        lead = CRMLead.objects.create(
            id=f"lead-{uuid.uuid4().hex[:8]}",
            source_inquiry=inq,
            name=inq.name or 'Unknown',
            company=inq.company or '',
            email=(inq.email or '').strip().lower(),
            phone=inq.phone or '',
            country=inq.country or '',
            service=inq.service or '',
            budget=inq.budget or '',
            project_brief=inq.project_brief[:5000] if inq.project_brief else '',
            source=inq.source or 'Website Form',
            stage='New',
            notes='',
        )
        return {'type': atype, 'status': 'completed', 'summary': f'Created CRM Lead {lead.id}.', 'created_ref': lead.id}

    if atype == 'send_acknowledgement_email':
        if cfg.get('skip_if_already_sent') and payload.get('ack_already_sent'):
            return {'type': atype, 'status': 'skipped', 'summary': 'Acknowledgement already sent by inquiry intake handler (duplicate avoided).'}
        email_status = get_email_integration_status()
        if not email_status['configured']:
            return {'type': atype, 'status': 'skipped', 'summary': f"Email not configured: {email_status['reason']}"}
        recipient = str(payload.get('email') or '').strip().lower()
        if not recipient or '@' not in recipient:
            return {'type': atype, 'status': 'skipped', 'summary': 'No valid recipient email available.'}
        subj = f"{cfg.get('subject_prefix') or 'Thank you for contacting BrixelLabs'}".strip()
        body = f"Hi {payload.get('name') or 'there'},\n\nWe received your request and our team will follow up shortly.\n\n-- BrixelLabs"
        res = send_crm_email(recipient_email=recipient, recipient_name=payload.get('name') or '', subject=subj, body_text=body)
        inq_obj = Inquiry.objects.filter(pk=run.entity_id).first() if run.entity_type == 'inquiry' else None
        lead_obj = CRMLead.objects.filter(pk=run.entity_id).first() if run.entity_type == 'lead' else None
        client_obj = CRMClient.objects.filter(pk=run.entity_id).first() if run.entity_type == 'client' else None
        prop_obj = CRMProposal.objects.filter(pk=run.entity_id).first() if run.entity_type == 'proposal' else None
        if inq_obj or lead_obj or client_obj or prop_obj:
            CRMEmailLog.objects.create(
                id=f"eml-{uuid.uuid4().hex[:8]}",
                inquiry=inq_obj,
                lead=lead_obj,
                client=client_obj,
                proposal=prop_obj,
                recipient_email=recipient,
                recipient_name=payload.get('name') or '',
                sender_email=res.get('sender', ''),
                sent_by_username='Automation Center',
                subject=subj[:255],
                body_text=body,
                provider=res.get('provider', 'none'),
                provider_message_id=res.get('provider_message_id', '')[:255],
                delivery_status=res.get('status', 'failed'),
                status_evidence=res.get('status_evidence', '')[:255],
                error_message=res.get('error_message', ''),
            )
        if not res['accepted']:
            err_text = res.get('error_message') or 'Email provider rejected acknowledgement.'
            return {'type': atype, 'status': 'failed', 'summary': err_text, 'error': err_text}
        return {'type': atype, 'status': 'completed', 'summary': f"Acknowledgement sent to {recipient} ({res.get('status')})."}

    if atype == 'notify_admin':
        event_type = cfg.get('event_type') or 'new_inquiry'
        if event_type not in {'new_inquiry', 'consultation_booked', 'incoming_email', 'payment_received', 'overdue_invoice', 'approaching_task_deadline', 'automation_failure'}:
            event_type = 'automation_failure'
        count = notify_role_users(
            ('admin',),
            event_type=event_type,
            title=str(payload.get('title') or f"Automation: {run.workflow.name}")[:200],
            message=str(payload.get('message') or f"Triggered for {run.entity_type}:{run.entity_id}.")[:2000],
            severity=cfg.get('severity') or 'info',
            related_type=run.entity_type,
            related_id=run.entity_id,
            link_path='/admin/crm',
            dedupe_key=f"{event_type}:{run.entity_id}",
        )
        return {'type': atype, 'status': 'completed', 'summary': f'Notified admin ({count} new notification(s)).'}

    if atype == 'schedule_followup_task':
        due_hours = max(1, min(720, int(cfg.get('due_in_hours') or 48)))
        priority = cfg.get('priority') if cfg.get('priority') in ('Low', 'Medium', 'High', 'Urgent') else 'Medium'
        title = f"Follow up: {payload.get('title') or run.entity_id}"[:200]
        if CRMTask.objects.filter(title=title, status__in=['Pending', 'In Progress']).exists():
            return {'type': atype, 'status': 'skipped', 'summary': 'Active follow-up task already exists.'}
        task = CRMTask.objects.create(
            id=f"tsk-{uuid.uuid4().hex[:8]}",
            title=title,
            description=f"Auto-scheduled by workflow '{run.workflow.name}'. Cancel if client responds.",
            due_at=timezone.now() + timedelta(hours=due_hours),
            priority=priority,
            status='Pending',
            created_by=None,
        )
        return {'type': atype, 'status': 'completed', 'summary': f'Created follow-up task {task.id}.', 'created_ref': task.id}

    if atype == 'link_or_create_consultation':
        return {
            'type': atype,
            'status': 'skipped',
            'summary': 'Skipped: Cal.com API/webhook integration is not configured in this environment.',
        }

    if atype == 'create_or_update_client':
        deal = CRMDeal.objects.select_related('client', 'lead').filter(pk=run.entity_id).first() if run.entity_type == 'deal' else None
        if not deal:
            return {'type': atype, 'status': 'skipped', 'summary': 'Deal record not found.'}
        if deal.client:
            return {'type': atype, 'status': 'completed', 'summary': f'Client {deal.client.id} already linked.', 'created_ref': deal.client.id}
        if not deal.lead or not (deal.lead.email or deal.lead.company):
            return {'type': atype, 'status': 'skipped', 'summary': 'Required client info (email or company via lead) missing; skipped safely.'}
        email_norm = (deal.lead.email or '').strip().lower()
        existing = CRMClient.objects.filter(email__iexact=email_norm).first() if email_norm else None
        if existing:
            deal.client = existing
            deal.save(update_fields=['client', 'updated_at'])
            return {'type': atype, 'status': 'completed', 'summary': f'Linked existing client {existing.id}.', 'created_ref': existing.id}
        client = CRMClient.objects.create(
            id=f"cli-{uuid.uuid4().hex[:8]}",
            source_lead=deal.lead,
            company_name=deal.lead.company or deal.lead.name,
            contact_name=deal.lead.name or deal.lead.company,
            email=email_norm,
            phone=deal.lead.phone or '',
            country=deal.lead.country or '',
            services=deal.service or deal.lead.service or '',
            owner=deal.owner,
        )
        deal.client = client
        deal.save(update_fields=['client', 'updated_at'])
        return {'type': atype, 'status': 'completed', 'summary': f'Created CRM Client {client.id}.', 'created_ref': client.id}

    if atype == 'create_onboarding_task':
        deal = CRMDeal.objects.select_related('client', 'owner').filter(pk=run.entity_id).first() if run.entity_type == 'deal' else None
        if not deal or not deal.client:
            return {'type': atype, 'status': 'skipped', 'summary': 'Client record not available yet; onboarding task skipped safely.'}
        title = f"Onboarding: {deal.client.company_name or deal.client.contact_name} ({deal.title})"[:200]
        if CRMTask.objects.filter(title=title, client=deal.client).exists():
            return {'type': atype, 'status': 'skipped', 'summary': 'Onboarding task already exists.'}
        due_hours = max(1, min(720, int(cfg.get('due_in_hours') or 24)))
        task = CRMTask.objects.create(
            id=f"tsk-{uuid.uuid4().hex[:8]}",
            title=title,
            description=f"Kickoff onboarding checklist for won deal '{deal.title}'.",
            due_at=timezone.now() + timedelta(hours=due_hours),
            priority=cfg.get('priority') if cfg.get('priority') in ('Low', 'Medium', 'High', 'Urgent') else 'High',
            assignee=deal.owner,
            status='Pending',
            client=deal.client,
            deal=deal,
            created_by=deal.owner,
        )
        return {'type': atype, 'status': 'completed', 'summary': f'Created onboarding task {task.id}.', 'created_ref': task.id}

    if atype == 'send_invoice_reminder':
        inv = CRMInvoice.objects.select_related('client').filter(pk=run.entity_id).first() if run.entity_type == 'invoice' else None
        if not inv or inv.status in ('Paid', 'Cancelled') or inv.balance <= Decimal('0.00'):
            return {'type': atype, 'status': 'skipped', 'summary': 'Invoice already settled or cancelled.'}
        notify_role_users(
            ('admin',),
            event_type='overdue_invoice',
            title=f"Overdue invoice reminder: {inv.invoice_number}",
            message=f"{inv.client.company_name or inv.client.contact_name} owes {inv.currency} {inv.balance:,.2f}.",
            severity='warning',
            related_type='invoice',
            related_id=inv.id,
            link_path='/admin/crm/invoices',
            dedupe_key=f"overdue_invoice:{inv.id}:{timezone.localdate().isoformat()}",
        )
        email_status = get_email_integration_status()
        if cfg.get('send_email') and email_status['configured']:
            recipient = (inv.recipient_email or inv.client.email or '').strip().lower()
            if recipient and '@' in recipient:
                subj = f"Payment Reminder: Invoice {inv.invoice_number} ({inv.currency} {inv.balance:,.2f} due)"
                body = (
                    f"Hi {inv.client.contact_name or inv.client.company_name or 'there'},\n\n"
                    f"Friendly reminder that invoice {inv.invoice_number} has an outstanding balance of "
                    f"{inv.currency} {inv.balance:,.2f} (due {inv.due_date.isoformat()}).\n\n"
                    f"-- BrixelLabs"
                )
                res = send_crm_email(recipient_email=recipient, recipient_name=inv.client.contact_name or '', subject=subj, body_text=body)
                CRMEmailLog.objects.create(
                    id=f"eml-{uuid.uuid4().hex[:8]}",
                    client=inv.client,
                    recipient_email=recipient,
                    recipient_name=inv.client.contact_name or '',
                    sender_email=res.get('sender', ''),
                    sent_by_username='Automation Center',
                    subject=subj[:255],
                    body_text=body,
                    provider=res.get('provider', 'none'),
                    provider_message_id=res.get('provider_message_id', '')[:255],
                    delivery_status=res.get('status', 'failed'),
                    status_evidence=res.get('status_evidence', '')[:255],
                    error_message=res.get('error_message', ''),
                )
                if not res['accepted']:
                    err_text = res.get('error_message') or 'Invoice reminder email failed.'
                    return {'type': atype, 'status': 'failed', 'summary': err_text, 'error': err_text}
                return {'type': atype, 'status': 'completed', 'summary': f"Admin notified & reminder sent to {recipient} ({res.get('status')})."}
        return {'type': atype, 'status': 'completed', 'summary': f'Admin notified (client email skipped: {email_status["reason"]}).'}

    if atype == 'notify_task_assignee':
        task = CRMTask.objects.select_related('assignee').filter(pk=run.entity_id).first() if run.entity_type == 'task' else None
        if not task or not task.assignee or task.status == 'Completed':
            return {'type': atype, 'status': 'skipped', 'summary': 'Task completed or has no active assignee.'}
        local_due = timezone.localtime(task.due_at).strftime('%Y-%m-%d %H:%M %Z')
        _, created = create_notification_safe(
            recipient=task.assignee,
            event_type='approaching_task_deadline',
            title=f"Upcoming deadline: {task.title}",
            message=f"Task '{task.title}' is due {local_due}.",
            severity='warning' if task.priority in ('High', 'Urgent') else 'info',
            related_type='task',
            related_id=task.id,
            link_path=f"/admin/crm/follow-ups?task={task.id}",
            dedupe_key=f"task_deadline:{task.id}:{task.due_at.isoformat()}",
        )
        return {'type': atype, 'status': 'completed', 'summary': 'Assignee notified.' if created else 'Assignee already notified (deduplicated).'}

    return {'type': atype, 'status': 'skipped', 'summary': f"Unsupported action '{atype}' skipped safely."}


def execute_run(run_id):
    """
    Executes a single CRMAutomationRun safely under row lock, exponential backoff retries,
    dead-letter escalation, and loop protection.
    """
    now = timezone.now()
    with transaction.atomic():
        run = CRMAutomationRun.objects.select_for_update().select_related('workflow').filter(pk=run_id).first()
        if not run:
            return None
        if run.status not in ('queued', 'failed'):
            return run

        stop_status, stop_reason = _check_live_stop_condition(run)
        if stop_status:
            run.status = stop_status
            run.cancel_reason = stop_reason[:255]
            run.completed_at = now
            run.next_attempt_at = None
            run.save(update_fields=['status', 'cancel_reason', 'completed_at', 'next_attempt_at', 'updated_at'])
            return run

        matched, _ = evaluate_conditions(run.workflow.conditions, run.payload or {})
        if not matched:
            run.status = 'skipped'
            run.cancel_reason = 'Conditions did not match payload.'
            run.completed_at = now
            run.next_attempt_at = None
            run.save(update_fields=['status', 'cancel_reason', 'completed_at', 'next_attempt_at', 'updated_at'])
            return run

        run.status = 'running'
        run.attempt_count += 1
        run.started_at = now
        run.error_message = ''
        run.save(update_fields=['status', 'attempt_count', 'started_at', 'error_message', 'updated_at'])

    # Execute actions with loop guard enabled
    results = []
    error_msg = ''
    prev_active = getattr(_LOOP_STATE, 'active', False)
    _LOOP_STATE.active = True
    try:
        for action_spec in (run.workflow.actions or []):
            with transaction.atomic():
                step_res = _execute_action(run, action_spec)
            results.append(step_res)
            # Commit failure audit log (e.g. failed CRMEmailLog) instead of rolling it back
            if step_res.get('status') == 'failed':
                error_msg = str(step_res.get('error') or step_res.get('summary') or 'Action failed.')[:1000]
                break
    except Exception as exc:
        error_msg = str(exc)[:1000]
        logger.exception(f"Automation run {run.id} failed on attempt {run.attempt_count}: {error_msg}")
    finally:
        _LOOP_STATE.active = prev_active

    finished = timezone.now()
    with transaction.atomic():
        run = CRMAutomationRun.objects.select_for_update().select_related('workflow').get(pk=run_id)
        run.action_results = results
        if not error_msg:
            run.status = 'completed'
            run.completed_at = finished
            run.next_attempt_at = None
            run.save(update_fields=['status', 'action_results', 'completed_at', 'next_attempt_at', 'updated_at'])
        else:
            run.error_message = error_msg
            if run.attempt_count >= run.max_retries:
                run.status = 'dead_letter'
                run.completed_at = finished
                run.next_attempt_at = None
                run.save(update_fields=['status', 'action_results', 'error_message', 'completed_at', 'next_attempt_at', 'updated_at'])
                notify_role_users(
                    ('admin',),
                    event_type='automation_failure',
                    title=f"Automation dead-letter: {run.workflow.name}",
                    message=f"Run {run.id} exhausted {run.attempt_count}/{run.max_retries} retries: {error_msg[:200]}",
                    severity='error',
                    related_type='automation',
                    related_id=run.id,
                    link_path='/admin/crm/automations',
                    dedupe_key=f"automation_failure:{run.id}",
                )
            else:
                backoff_secs = min(3600, 60 * (2 ** (run.attempt_count - 1)))
                run.status = 'failed'
                run.next_attempt_at = finished + timedelta(seconds=backoff_secs)
                run.save(update_fields=['status', 'action_results', 'error_message', 'next_attempt_at', 'updated_at'])
    return run


def process_due_runs(limit=50):
    """Processes due queued runs and retryable failed runs whose backoff elapsed."""
    now = timezone.now()
    due_ids = list(
        CRMAutomationRun.objects.filter(
            Q(status='queued', scheduled_for__lte=now)
            | Q(status='failed', next_attempt_at__lte=now)
        )
        .order_by('scheduled_for', 'created_at')
        .values_list('id', flat=True)[:max(1, min(200, int(limit)))]
    )
    summary = {'processed': 0, 'completed': 0, 'skipped': 0, 'cancelled': 0, 'failed': 0, 'dead_letter': 0}
    for rid in due_ids:
        run = execute_run(rid)
        if not run:
            continue
        summary['processed'] += 1
        if run.status in summary:
            summary[run.status] += 1
    return summary
