"""
In-app CRM notification helpers with atomic duplicate prevention.
- Never generates fake notifications for unimplemented events.
- Strictly validates relative internal link_path values (/admin...).
- Uses project timezone (settings.TIME_ZONE) for approaching task deadlines.
"""

import uuid
from datetime import timedelta
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .crm_permissions import resolve_crm_role
from .models import CRMNotification, CRMTask, SiteSetting

PREFS_SETTING_KEY = 'crm_notification_prefs'
VALID_EVENT_TYPES = {c[0] for c in CRMNotification.EVENT_TYPE_CHOICES}
VALID_SEVERITIES = {c[0] for c in CRMNotification.SEVERITY_CHOICES}


def get_user_notification_prefs(user):
    """Return per-user opt-out preferences (all live events enabled by default)."""
    if not user or not getattr(user, 'id', None):
        return {evt: True for evt in sorted(VALID_EVENT_TYPES)}
    row = SiteSetting.objects.filter(pk=PREFS_SETTING_KEY).first()
    store = row.value if (row and isinstance(row.value, dict)) else {}
    user_prefs = store.get(str(user.id)) if isinstance(store.get(str(user.id)), dict) else {}
    return {evt: bool(user_prefs.get(evt, True)) for evt in sorted(VALID_EVENT_TYPES)}


def set_user_notification_prefs(user, updates):
    """Save validated per-user notification preferences safely."""
    row = SiteSetting.objects.filter(pk=PREFS_SETTING_KEY).first()
    store = dict(row.value) if (row and isinstance(row.value, dict)) else {}
    current = dict(store.get(str(user.id)) or {})
    if isinstance(updates, dict):
        for k, v in updates.items():
            if k in VALID_EVENT_TYPES:
                current[k] = bool(v)
    store[str(user.id)] = current
    SiteSetting.objects.update_or_create(
        key=PREFS_SETTING_KEY,
        defaults={'value': store, 'description': 'Per-user CRM & Outreach in-app notification preferences.'},
    )
    return get_user_notification_prefs(user)


def _safe_admin_link(path):
    raw = str(path or '').strip()
    if raw.startswith('/admin') and not raw.startswith('//'):
        return raw[:255]
    return ''


def create_notification_safe(
    recipient,
    event_type,
    title,
    message='',
    severity='info',
    related_type='',
    related_id='',
    link_path='',
    dedupe_key=None,
):
    """
    Creates a single in-app notification for `recipient`.
    Returns (notification_obj, created: bool).
    Duplicate (recipient, dedupe_key) returns (existing, False) without raising.
    """
    if not recipient or not getattr(recipient, 'is_active', False):
        return None, False
    if event_type not in VALID_EVENT_TYPES:
        raise ValueError(f"Unsupported notification event_type: {event_type}")
    # Respect user preferences (default enabled)
    prefs = get_user_notification_prefs(recipient)
    if not prefs.get(event_type, True):
        return None, False
    safe_severity = severity if severity in VALID_SEVERITIES else 'info'
    safe_key = str(dedupe_key).strip()[:160] if dedupe_key else None

    defaults = {
        'id': f"ntf-{uuid.uuid4().hex[:8]}",
        'event_type': event_type,
        'title': str(title or '')[:200],
        'message': str(message or '')[:2000],
        'severity': safe_severity,
        'related_type': str(related_type or '')[:32],
        'related_id': str(related_id or '')[:64],
        'link_path': _safe_admin_link(link_path),
    }

    if safe_key is None:
        obj = CRMNotification.objects.create(recipient=recipient, dedupe_key=None, **defaults)
        return obj, True

    existing = CRMNotification.objects.filter(recipient=recipient, dedupe_key=safe_key).first()
    if existing:
        return existing, False

    try:
        with transaction.atomic():
            obj, created = CRMNotification.objects.get_or_create(
                recipient=recipient,
                dedupe_key=safe_key,
                defaults=defaults,
            )
            return obj, created
    except IntegrityError:
        existing = CRMNotification.objects.filter(recipient=recipient, dedupe_key=safe_key).first()
        return existing, False


def notify_role_users(
    roles,
    event_type,
    title,
    message='',
    severity='info',
    related_type='',
    related_id='',
    link_path='',
    dedupe_key=None,
):
    """Notifies all active staff/superuser accounts whose CRM role is in `roles`."""
    role_set = set(roles)
    users = User.objects.filter(is_active=True).filter(Q(is_staff=True) | Q(is_superuser=True))
    created_count = 0
    for user in users:
        if resolve_crm_role(user) in role_set:
            _, created = create_notification_safe(
                recipient=user,
                event_type=event_type,
                title=title,
                message=message,
                severity=severity,
                related_type=related_type,
                related_id=related_id,
                link_path=link_path,
                dedupe_key=dedupe_key,
            )
            if created:
                created_count += 1
    return created_count


def check_approaching_task_deadlines(window_hours=24, recipient_only=None):
    """
    Creates deduplicated 'approaching_task_deadline' notifications for REAL open tasks
    whose due_at falls within [now, now + window_hours].
    """
    now = timezone.now()
    horizon = now + timedelta(hours=max(1, min(168, int(window_hours))))
    qs = CRMTask.objects.filter(
        status__in=['Pending', 'In Progress'],
        assignee__isnull=False,
        assignee__is_active=True,
        due_at__gte=now,
        due_at__lte=horizon,
    ).select_related('assignee')

    if recipient_only is not None:
        qs = qs.filter(assignee=recipient_only)

    created_count = 0
    for task in qs:
        local_due = timezone.localtime(task.due_at).strftime('%Y-%m-%d %H:%M %Z')
        dedupe = f"task_deadline:{task.id}:{task.due_at.isoformat()}"
        _, created = create_notification_safe(
            recipient=task.assignee,
            event_type='approaching_task_deadline',
            title=f"Upcoming deadline: {task.title}",
            message=f"Task '{task.title}' is due {local_due}.",
            severity='warning' if task.priority in ('High', 'Urgent') else 'info',
            related_type='task',
            related_id=task.id,
            link_path=f"/admin/crm/follow-ups?task={task.id}",
            dedupe_key=dedupe,
        )
        if created:
            created_count += 1
            if not task.reminder_notified_at or task.reminder_notified_at < now:
                task.reminder_notified_at = now
                task.save(update_fields=['reminder_notified_at', 'updated_at'])
        from .automation_engine import enqueue_automation_event
        enqueue_automation_event(
            'task_approaching_deadline', 'task', task.id,
            payload={
                'title': task.title, 'priority': task.priority,
                'status': task.status, 'has_assignee': bool(task.assignee_id),
            },
            dedupe_suffix=task.due_at.isoformat(),
            origin='deadline_check',
        )

    return created_count


def check_overdue_tasks(now=None, recipient_only=None):
    """
    Create deduplicated 'task_overdue' alerts for open tasks strictly past due_at (due_at < now).
    Respects user preferences and never duplicates for the same (task, due_at).
    """
    now = now or timezone.now()
    qs = CRMTask.objects.filter(
        status__in=['Pending', 'In Progress'],
        assignee__isnull=False,
        assignee__is_active=True,
        due_at__lt=now,
    ).select_related('assignee')
    if recipient_only is not None:
        qs = qs.filter(assignee=recipient_only)

    created_count = 0
    for task in qs:
        dedupe = f"task_overdue:{task.id}:{task.due_at.isoformat()}"
        _, created = create_notification_safe(
            recipient=task.assignee,
            event_type='task_overdue',
            title=f"Overdue task: {task.title}"[:200],
            message=f"Task '{task.title}' passed its due time ({task.due_at.isoformat()}).",
            severity='error' if task.priority in ('High', 'Urgent') else 'warning',
            related_type='task',
            related_id=task.id,
            link_path=f"/admin/crm/follow-ups?task={task.id}",
            dedupe_key=dedupe,
        )
        if created:
            created_count += 1
            task.overdue_notified_at = now
            task.save(update_fields=['overdue_notified_at', 'updated_at'])
    return created_count


def notify_task_reassigned(task, old_assignee, new_assignee, actor='System'):
    """Notify new assignee cleanly on ownership transfer (deduped, preference-aware)."""
    if not new_assignee or (old_assignee and old_assignee.id == new_assignee.id):
        return False
    _, created = create_notification_safe(
        recipient=new_assignee,
        event_type='approaching_task_deadline',
        title=f"Task assigned to you: {task.title}"[:200],
        message=f"{actor} assigned task '{task.title}' to you.",
        severity='info',
        related_type='task',
        related_id=task.id,
        link_path=f"/admin/crm/follow-ups?task={task.id}",
        dedupe_key=f"task_assigned:{task.id}:{new_assignee.id}:{timezone.now().date().isoformat()}",
    )
    return created

