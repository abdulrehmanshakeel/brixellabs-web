"""
Safe Outreach Sequence execution engine, DAG cycle detector, timezone window scheduler,
branching evaluator, dry-run simulator, suppression recheck, idempotency, and retry recovery.
- Strictly zero arbitrary code execution.
- Prevents infinite loops both at save time (DFS cycle check) AND runtime (max_steps_per_run).
- Rechecks suppression, delivery blocks, replies during wait, and eligibility before every send.
- Duplicate-worker safe via select_for_update() + unique OutreachSequenceExecutionLog.idempotency_key.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import (
    CRMNotification,
    CRMTask,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachSequenceExecutionLog,
    OutreachSequenceStep,
)
from .outreach_campaigns_service import render_campaign_template, validate_template_safety
from .outreach_outbox_service import create_draft_message, send_outbox_message
from .outreach_stages import canonicalize_stage
from .outreach_utils import is_email_suppressed, record_outreach_audit

VALID_STEP_TYPES = ('send_email', 'wait_delay', 'create_task', 'notify_owner', 'condition_branch', 'end')
INELIGIBLE_STAGES = frozenset({'Not Interested', 'Archived'})


class SequenceError(Exception):
    http_status = 400


class SequenceConflictError(SequenceError):
    http_status = 409


def validate_sequence_timezone(tz_name):
    tz_str = str(tz_name or 'Asia/Karachi').strip()
    try:
        ZoneInfo(tz_str)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        raise SequenceError(f"Invalid timezone '{tz_str}'.")
    return tz_str


def validate_sequence_graph(steps_list):
    """
    Validate step orders, branching targets, template safety, and prevent ANY cycle
    (including self-loops and multi-hop loops) via DFS coloring.
    """
    if not isinstance(steps_list, list) or len(steps_list) == 0:
        raise SequenceError('Sequence must contain at least one step.')
    if len(steps_list) > 30:
        raise SequenceError('Sequence limit is 30 steps maximum.')

    orders = set()
    by_order = {}
    for item in steps_list:
        try:
            ord_num = int(item.get('step_order'))
        except (TypeError, ValueError):
            raise SequenceError('Every step must have a positive integer step_order.')
        if ord_num < 1:
            raise SequenceError('step_order must be >= 1.')
        if ord_num in orders:
            raise SequenceError(f'Duplicate step_order {ord_num}.')
        stype = str(item.get('step_type') or 'send_email').strip()
        if stype not in VALID_STEP_TYPES:
            raise SequenceError(f"Invalid step_type '{stype}'.")
        if stype == 'send_email':
            validate_template_safety(item.get('subject_template') or '')
            validate_template_safety(item.get('body_template') or '')
        orders.add(ord_num)
        by_order[ord_num] = {**item, 'step_order': ord_num, 'step_type': stype}

    sorted_orders = sorted(orders)
    next_default = {sorted_orders[i]: (sorted_orders[i + 1] if i + 1 < len(sorted_orders) else None) for i in range(len(sorted_orders))}

    # Build directed adjacency list and validate target existence
    adj = {}
    for ord_num in sorted_orders:
        st = by_order[ord_num]
        cfg = st.get('config') if isinstance(st.get('config'), dict) else {}
        targets = []
        if st['step_type'] == 'end':
            adj[ord_num] = []
            continue
        if st['step_type'] == 'condition_branch':
            t_true = cfg.get('if_true_step_order')
            t_false = cfg.get('if_false_step_order')
            for label, tgt in (('if_true_step_order', t_true), ('if_false_step_order', t_false)):
                if tgt is not None and tgt != '':
                    tgt_int = int(tgt)
                    if tgt_int not in orders:
                        raise SequenceError(f'Step {ord_num} {label} points to missing step {tgt_int}.')
                    if tgt_int == ord_num:
                        raise SequenceError(f'Infinite loop detected: step {ord_num} links to itself.')
                    targets.append(tgt_int)
                elif next_default[ord_num] is not None:
                    targets.append(next_default[ord_num])
        else:
            explicit_next = st.get('next_step_order')
            if explicit_next is not None and explicit_next != '':
                nxt = int(explicit_next)
                if nxt not in orders:
                    raise SequenceError(f'Step {ord_num} next_step_order points to missing step {nxt}.')
                if nxt == ord_num:
                    raise SequenceError(f'Infinite loop detected: step {ord_num} links to itself.')
                targets.append(nxt)
            elif next_default[ord_num] is not None:
                targets.append(next_default[ord_num])
        adj[ord_num] = targets

    # DFS cycle detection: 0=unvisited, 1=visiting, 2=done
    color = {o: 0 for o in sorted_orders}

    def dfs(u):
        color[u] = 1
        for v in adj.get(u, []):
            if color[v] == 1:
                raise SequenceError(f'Infinite loop cycle detected involving step {u} -> step {v}.')
            if color[v] == 0:
                dfs(v)
        color[u] = 2

    for o in sorted_orders:
        if color[o] == 0:
            dfs(o)

    return [by_order[o] for o in sorted_orders]


def compute_next_window_time(base_dt, delay_days=0, delay_hours=0, tz_name='Asia/Karachi', window_start=9, window_end=18, sending_days=None):
    """
    Add delay_days + delay_hours to base_dt, align to sequence timezone sending window
    and sending days (0=Mon .. 6=Sun), then return UTC datetime.
    """
    tz = ZoneInfo(validate_sequence_timezone(tz_name))
    utc_tz = ZoneInfo('UTC')
    days_allowed = set(sending_days if sending_days else [0, 1, 2, 3, 4])
    if not days_allowed:
        days_allowed = {0, 1, 2, 3, 4}

    if base_dt.tzinfo is None:
        base_dt = base_dt.replace(tzinfo=utc_tz)
    target_local = base_dt.astimezone(tz) + timedelta(days=int(delay_days or 0), hours=int(delay_hours or 0))

    # Align to sending window & allowed weekday (cap 14 iterations to prevent infinite loop)
    for _ in range(14):
        if target_local.weekday() not in days_allowed:
            target_local = (target_local + timedelta(days=1)).replace(hour=int(window_start), minute=0, second=0, microsecond=0)
            continue
        if target_local.hour < int(window_start):
            target_local = target_local.replace(hour=int(window_start), minute=0, second=0, microsecond=0)
            break
        if target_local.hour >= int(window_end):
            target_local = (target_local + timedelta(days=1)).replace(hour=int(window_start), minute=0, second=0, microsecond=0)
            continue
        break
    return target_local.astimezone(utc_tz)


def evaluate_branch_condition(prospect, config):
    """Safe declarative condition evaluator (zero eval/exec)."""
    cfg = config if isinstance(config, dict) else {}
    field = str(cfg.get('field') or 'has_reply').strip()
    op = str(cfg.get('operator') or 'is_true').strip()
    val = cfg.get('value')

    if field == 'has_reply':
        replied = bool(
            (canonicalize_stage(prospect.stage) == 'Reply Received')
            or OutreachEmailThread.objects.filter(prospect=prospect, has_reply=True).exists()
        )
        return replied if op != 'is_false' else (not replied)

    if field == 'stage':
        curr = canonicalize_stage(prospect.stage) or prospect.stage
        target = canonicalize_stage(val) or str(val or '')
        return (curr == target) if op != 'neq' else (curr != target)

    if field == 'score_gte':
        try:
            return int(prospect.score or 0) >= int(val or 0)
        except (TypeError, ValueError):
            return False

    if field == 'priority':
        p = str(prospect.priority or '').lower()
        t = str(val or '').lower()
        return (p == t) if op != 'neq' else (p != t)

    return False


def _prospect_ctx(p):
    full = p.full_name or ''
    return {
        'first_name': p.first_name or (full.split(' ')[0] if full else ''),
        'last_name': p.last_name or '',
        'full_name': full,
        'recipient_name': full,
        'company_name': p.company_name or 'your company',
        'role_title': p.role_title or '',
        'country': p.country or '',
        'service_fit': p.service_fit or 'AI & Software Engineering',
        'service': p.service_fit or 'AI & Software Engineering',
        'sender_name': 'BrixelLabs Engineering',
        'email': p.email_normalized,
    }


def dry_run_sequence(sequence, prospect, start_dt=None):
    """
    Simulate sequence execution with ZERO DB side effects (no emails, tasks, or notifications).
    """
    steps = list(sequence.steps.filter(is_active=True).order_by('step_order'))
    if not steps:
        return {'steps_simulated': [], 'halted_reason': 'Sequence has no active steps.'}

    by_order = {s.step_order: s for s in steps}
    ordered_keys = [s.step_order for s in steps]
    next_default = {ordered_keys[i]: (ordered_keys[i + 1] if i + 1 < len(ordered_keys) else None) for i in range(len(ordered_keys))}

    sim_dt = start_dt or timezone.now()
    curr_order = ordered_keys[0]
    visited = set()
    trace = []
    ctx = _prospect_ctx(prospect)
    halted_reason = ''

    for _ in range(sequence.max_steps_per_run):
        if curr_order is None or curr_order not in by_order:
            break
        if curr_order in visited:
            halted_reason = f'Cycle guard stopped simulation at step {curr_order}.'
            break
        visited.add(curr_order)
        s = by_order[curr_order]
        cfg = s.config if isinstance(s.config, dict) else {}

        if s.step_type == 'send_email':
            subj, body = render_campaign_template(s.subject_template, s.body_template, ctx)
            trace.append({
                'step_order': s.step_order, 'step_type': s.step_type, 'label': s.label or f'Send Email',
                'scheduled_utc': sim_dt.isoformat(),
                'preview': {'subject': subj, 'body_text': body[:240], 'suppressed': is_email_suppressed(prospect.email_normalized)},
            })
            curr_order = s.next_step_order or next_default[s.step_order]
        elif s.step_type == 'wait_delay':
            sim_dt = compute_next_window_time(
                sim_dt, s.delay_days, s.delay_hours, sequence.timezone,
                sequence.send_window_start, sequence.send_window_end, sequence.sending_days,
            )
            trace.append({
                'step_order': s.step_order, 'step_type': s.step_type, 'label': s.label or f'Wait +{s.delay_days}d {s.delay_hours}h',
                'scheduled_utc': sim_dt.isoformat(),
            })
            curr_order = s.next_step_order or next_default[s.step_order]
        elif s.step_type == 'create_task':
            trace.append({
                'step_order': s.step_order, 'step_type': s.step_type, 'label': s.label or 'Create Task',
                'preview': {'task_title': cfg.get('task_title') or f'Follow up {prospect.full_name}'},
            })
            curr_order = s.next_step_order or next_default[s.step_order]
        elif s.step_type == 'notify_owner':
            trace.append({
                'step_order': s.step_order, 'step_type': s.step_type, 'label': s.label or 'Notify Owner',
                'preview': {'message': cfg.get('message') or f'Review {prospect.full_name}'},
            })
            curr_order = s.next_step_order or next_default[s.step_order]
        elif s.step_type == 'condition_branch':
            matched = evaluate_branch_condition(prospect, cfg)
            nxt = cfg.get('if_true_step_order') if matched else cfg.get('if_false_step_order')
            nxt = int(nxt) if nxt not in (None, '') else next_default[s.step_order]
            trace.append({
                'step_order': s.step_order, 'step_type': s.step_type, 'label': s.label or 'Condition / Branch',
                'branch_result': matched, 'next_step_order': nxt,
            })
            curr_order = nxt
        elif s.step_type == 'end':
            trace.append({'step_order': s.step_order, 'step_type': s.step_type, 'label': s.label or 'End'})
            break
        else:
            break

    return {'dry_run': True, 'prospect_id': prospect.id, 'steps_simulated': trace, 'halted_reason': halted_reason}


def enroll_prospect_in_sequence(sequence, prospect, actor='System'):
    """Validate enrollment rules and safely enroll a prospect (idempotent)."""
    if not sequence.is_active:
        raise SequenceConflictError('Sequence is disabled and cannot accept new enrollments.')
    if is_email_suppressed(prospect.email_normalized):
        raise SequenceConflictError('Prospect is globally suppressed and cannot be enrolled.')
    canon = canonicalize_stage(prospect.stage) or prospect.stage
    if prospect.delivery_blocked or canon in ('Unsubscribed', 'Bounced', 'Invalid Address'):
        raise SequenceConflictError(f"Prospect delivery is blocked ({canon}) and cannot be enrolled.")
    if prospect.is_archived or canon in INELIGIBLE_STAGES:
        raise SequenceConflictError(f"Prospect stage '{canon}' is ineligible for enrollment.")

    rules = sequence.enrollment_rules if isinstance(sequence.enrollment_rules, dict) else {}
    allowed_stages = rules.get('allowed_stages')
    if isinstance(allowed_stages, list) and allowed_stages:
        canon_allowed = {canonicalize_stage(s) or s for s in allowed_stages}
        if canon not in canon_allowed:
            raise SequenceConflictError(f"Prospect stage '{canon}' is not allowed by sequence enrollment rules.")

    existing = OutreachSequenceEnrollment.objects.filter(sequence=sequence, prospect=prospect).first()
    if existing:
        return existing, False

    first_step = sequence.steps.filter(is_active=True).order_by('step_order').first()
    if not first_step:
        raise SequenceError('Add at least one step before enrolling prospects.')

    enr = OutreachSequenceEnrollment.objects.create(
        sequence=sequence,
        campaign=sequence.campaign,
        prospect=prospect,
        current_step_order=first_step.step_order,
        status='Active',
        sequence_version=sequence.version,
        next_send_at=timezone.now(),
        enrolled_by=actor,
    )
    OutreachSequenceExecutionLog.objects.create(
        sequence=sequence, enrollment=enr, step=first_step, prospect=prospect,
        step_order=first_step.step_order, step_type=first_step.step_type,
        outcome='enrolled', detail=f"Enrolled by {actor} (v{sequence.version}).", actor=actor,
    )
    return enr, True


def execute_enrollment_step(enrollment_id, actor='Worker', sender_adapter=None, now=None):
    """
    Atomically execute the next due step of an enrollment with:
      - Duplicate-worker safety (select_for_update + unique execution log idempotency_key)
      - Pause/stop on reply during wait, unsubscribe, hard bounce, invalid address, ineligible
      - Immediate suppression recheck before every send
      - Infinite loop ceiling (max_steps_per_run)
      - Temporary provider outage retry backoff up to sequence.max_retries
    """
    now = now or timezone.now()
    with transaction.atomic():
        enr = OutreachSequenceEnrollment.objects.select_for_update().filter(pk=enrollment_id).first()
        if not enr:
            return {'executed': False, 'reason': 'Enrollment not found.'}
        if enr.status not in ('Active', 'Pending'):
            return {'executed': False, 'reason': f"Enrollment status is '{enr.status}'."}

        seq = OutreachSequence.objects.get(pk=enr.sequence_id)
        if not seq.is_active:
            return {'executed': False, 'reason': 'Sequence is disabled.'}

        prospect = OutreachProspect.objects.get(pk=enr.prospect_id)
        canon = canonicalize_stage(prospect.stage) or prospect.stage

        # Guard 1: Check stop/pause conditions BEFORE executing anything (including during Wait!)
        stop_status = None
        stop_reason = ''
        if seq.stop_on_unsubscribe and (is_email_suppressed(prospect.email_normalized) or canon == 'Unsubscribed'):
            stop_status, stop_reason = 'Unsubscribed', 'Stopped: recipient is unsubscribed/suppressed.'
        elif seq.stop_on_bounce and canon == 'Bounced':
            stop_status, stop_reason = 'Bounced', 'Stopped: recipient hard-bounced.'
        elif seq.stop_on_invalid and (canon == 'Invalid Address' or prospect.delivery_blocked):
            stop_status, stop_reason = 'Stopped', f'Stopped: invalid/delivery-blocked ({canon}).'
        elif prospect.is_archived or canon in INELIGIBLE_STAGES:
            stop_status, stop_reason = 'Stopped', f'Stopped: prospect became ineligible ({canon}).'
        elif seq.stop_on_reply and (
            canon == 'Reply Received' or OutreachEmailThread.objects.filter(prospect=prospect, has_reply=True).exists()
        ):
            stop_status, stop_reason = 'Paused', 'Paused: reply received during sequence.'

        if stop_status:
            enr.status = stop_status
            enr.stopped_reason = stop_reason
            enr.save(update_fields=['status', 'stopped_reason', 'updated_at'])
            OutreachSequenceExecutionLog.objects.create(
                sequence=seq, enrollment=enr, prospect=prospect,
                step_order=enr.current_step_order, outcome='paused' if stop_status == 'Paused' else 'stopped',
                detail=stop_reason, actor=actor,
            )
            return {'executed': False, 'status': stop_status, 'reason': stop_reason}

        # Guard 2: Respect wait/delay timing
        if enr.next_send_at and enr.next_send_at > now:
            return {'executed': False, 'reason': 'Waiting for scheduled next_send_at.'}

        # Guard 3: Infinite loop runtime ceiling
        if enr.execution_count >= seq.max_steps_per_run:
            enr.status = 'Stopped'
            enr.stopped_reason = 'Infinite loop guard triggered (max_steps_per_run reached).'
            enr.save(update_fields=['status', 'stopped_reason', 'updated_at'])
            return {'executed': False, 'status': 'Stopped', 'reason': enr.stopped_reason}

        steps = list(seq.steps.filter(is_active=True).order_by('step_order'))
        by_order = {s.step_order: s for s in steps}
        ordered_keys = [s.step_order for s in steps]
        next_default = {ordered_keys[i]: (ordered_keys[i + 1] if i + 1 < len(ordered_keys) else None) for i in range(len(ordered_keys))}

        step = by_order.get(enr.current_step_order) or (steps[0] if steps and enr.current_step_order == 0 else None)
        if not step:
            enr.status = 'Completed'
            enr.save(update_fields=['status', 'updated_at'])
            return {'executed': False, 'status': 'Completed', 'reason': 'No remaining steps.'}

        # Guard 4: Idempotency key per (enrollment, step, version, retry_count)
        idem_key = f"seq-{enr.id}-s{step.step_order}-v{enr.sequence_version}-r{enr.retry_count}"
        if OutreachSequenceExecutionLog.objects.filter(idempotency_key=idem_key).exists():
            return {'executed': False, 'duplicate': True, 'reason': 'Step already executed (idempotent guard).'}

        cfg = step.config if isinstance(step.config, dict) else {}
        nxt_order = step.next_step_order or next_default.get(step.step_order)
        outcome = 'executed'
        detail = ''

        if step.step_type == 'send_email':
            if is_email_suppressed(prospect.email_normalized):
                enr.status = 'Unsubscribed'
                enr.stopped_reason = 'Suppressed immediately before send.'
                enr.save(update_fields=['status', 'stopped_reason', 'updated_at'])
                return {'executed': False, 'status': 'Unsubscribed', 'reason': enr.stopped_reason}

            subj, body = render_campaign_template(step.subject_template, step.body_template, _prospect_ctx(prospect))
            msg, _ = create_draft_message({
                'recipient_email': prospect.email_normalized,
                'subject': subj or f'Follow-up for {prospect.company_name or prospect.full_name}',
                'body_text': body or 'Hi there,',
                'prospect_id': prospect.id,
                'campaign_id': seq.campaign_id,
                'enrollment_id': enr.id,
                'step_id': step.id,
                'idempotency_key': idem_key,
            }, actor=actor)
            send_res = send_outbox_message(
                msg_id=msg.id, actor=actor, confirm_real_send=True, test_mode=False, sender_adapter=sender_adapter,
            )
            m_out = send_res['message']
            if m_out.delivery_status == 'bounced':
                enr.status = 'Bounced'
                enr.stopped_reason = m_out.error_message[:200] or 'Hard bounce on send.'
                enr.last_error = m_out.error_message
                outcome, detail = 'failed_permanent', enr.stopped_reason
                nxt_order = None
            elif m_out.delivery_status == 'failed' and m_out.failure_type == 'temporary':
                enr.retry_count += 1
                enr.last_error = m_out.error_message
                if enr.retry_count >= seq.max_retries:
                    enr.status = 'Stopped'
                    enr.stopped_reason = f'Retry ceiling reached ({enr.retry_count}/{seq.max_retries}): {m_out.error_message[:150]}'
                    outcome, detail = 'failed_permanent', enr.stopped_reason
                    nxt_order = None
                else:
                    enr.next_send_at = now + timedelta(minutes=15 * enr.retry_count)
                    enr.execution_count += 1
                    enr.save()
                    OutreachSequenceExecutionLog.objects.create(
                        sequence=seq, enrollment=enr, step=step, prospect=prospect,
                        step_order=step.step_order, step_type=step.step_type,
                        outcome='failed_retryable', detail=f"Temporary outage — retry {enr.retry_count}/{seq.max_retries} scheduled.",
                        idempotency_key=idem_key, actor=actor,
                    )
                    return {'executed': False, 'retry_scheduled': True, 'retry_count': enr.retry_count, 'next_send_at': enr.next_send_at.isoformat()}
            else:
                enr.retry_count = 0
                enr.last_step_sent_at = now
                outcome, detail = 'executed', f"Outbound status: {m_out.delivery_status}"

        elif step.step_type == 'wait_delay':
            enr.next_send_at = compute_next_window_time(
                now, step.delay_days, step.delay_hours, seq.timezone,
                seq.send_window_start, seq.send_window_end, seq.sending_days,
            )
            outcome, detail = 'waited', f"Delayed until {enr.next_send_at.isoformat()} ({seq.timezone})."

        elif step.step_type == 'create_task':
            title = str(cfg.get('task_title') or f'Outreach follow-up: {prospect.full_name}')[:255]
            CRMTask.objects.create(
                title=title,
                description=f"Auto-created by Sequence '{seq.name}' step {step.step_order}.",
                priority=cfg.get('task_priority') or 'Medium',
                due_at=now + timedelta(hours=int(cfg.get('due_offset_hours') or 24)),
                assignee=seq.owner,
                outreach_prospect=prospect,
                outreach_campaign=seq.campaign,
                created_by=seq.owner,
            )
            outcome, detail = 'executed', f"Created task '{title}'."

        elif step.step_type == 'notify_owner':
            if seq.owner_id:
                note = str(cfg.get('message') or f"Review outreach prospect {prospect.full_name} in '{seq.name}'.")[:255]
                CRMNotification.objects.get_or_create(
                    recipient=seq.owner,
                    dedupe_key=idem_key,
                    defaults={
                        'event_type': 'approaching_task_deadline',
                        'title': f"Sequence alert: {seq.name}"[:200],
                        'message': note,
                    },
                )
                outcome, detail = 'executed', f"Notified {seq.owner.username}."
            else:
                outcome, detail = 'executed', 'Skipped notification (no owner set).'

        elif step.step_type == 'condition_branch':
            matched = evaluate_branch_condition(prospect, cfg)
            target = cfg.get('if_true_step_order') if matched else cfg.get('if_false_step_order')
            nxt_order = int(target) if target not in (None, '') else next_default.get(step.step_order)
            outcome, detail = 'branched', f"Condition evaluated to {matched} -> step {nxt_order}."

        elif step.step_type == 'end':
            enr.status = 'Completed'
            nxt_order = None
            outcome, detail = 'completed', 'Reached End step.'

        enr.execution_count += 1
        if enr.status == 'Active':
            if nxt_order is None:
                enr.status = 'Completed'
            else:
                enr.current_step_order = nxt_order
                if step.step_type != 'wait_delay':
                    enr.next_send_at = now
        enr.save()

        try:
            OutreachSequenceExecutionLog.objects.create(
                sequence=seq, enrollment=enr, step=step, prospect=prospect,
                step_order=step.step_order, step_type=step.step_type,
                outcome=outcome, detail=detail, idempotency_key=idem_key, actor=actor,
            )
        except IntegrityError:
            return {'executed': False, 'duplicate': True, 'reason': 'Duplicate worker prevented.'}

        return {'executed': True, 'outcome': outcome, 'detail': detail, 'status': enr.status, 'next_step_order': enr.current_step_order}
