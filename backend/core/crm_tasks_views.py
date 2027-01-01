"""
Tasks & Reminders + In-App Notifications API views.
- Tasks power CRM section 'follow-ups' with server-side ownership & RBAC enforcement.
- 'Overdue' is computed dynamically in the project timezone (settings.TIME_ZONE).
- Notifications are strictly recipient-scoped (users can ONLY view/mark their own).
- Never generates fake notifications for unimplemented events.
"""

import uuid
from datetime import datetime, time, timedelta
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasCRMSectionAccess, IsCRMUser, resolve_crm_role
from .crm_views import _get_client_ip
from .models import AuditLog, CRMNotification, CRMTask
from .notifications_service import (
    check_approaching_task_deadlines,
    check_overdue_tasks,
    create_notification_safe,
    get_user_notification_prefs,
    notify_task_reassigned,
    set_user_notification_prefs,
)
from .serializers import CRMNotificationSerializer, CRMTaskSerializer

TASK_ALLOWED_SORTS = {
    'due_at': 'due_at',
    '-due_at': '-due_at',
    'created_at': 'created_at',
    '-created_at': '-created_at',
    'priority': 'priority',
    'status': 'status',
}

NOTIFICATION_EVENT_STATUS = {
    'new_inquiry': {'live': True, 'note': 'Triggered automatically when a public website inquiry is saved.'},
    'approaching_task_deadline': {'live': True, 'note': 'Triggered for open assigned tasks due within 24 hours.'},
    'automation_failure': {'live': True, 'note': 'Triggered when a real outbound email dispatch fails.'},
    'payment_received': {'live': True, 'note': 'Triggered when an authorized manual payment is recorded against an invoice.'},
    'overdue_invoice': {'live': True, 'note': 'Triggered via approved overdue scan (POST /api/crm/invoices/check-overdue/).'},
    'consultation_booked': {'live': False, 'note': 'Awaiting Cal.com webhook integration (no fake events emitted).'},
    'incoming_email': {'live': False, 'note': 'Awaiting inbound mailbox provider/API approval (no fake events emitted).'},
    'new_reply': {'live': True, 'note': 'Emitted when verified inbound reply is ingested.'},
    'needs_attention': {'live': True, 'note': 'Emitted when a prospect is flagged Needs Attention.'},
    'delivery_failure': {'live': True, 'note': 'Emitted on hard bounce or send failure.'},
    'sequence_paused': {'live': True, 'note': 'Emitted when a sequence pauses automatically or manually.'},
    'meeting_booked': {'live': False, 'note': 'Awaiting Cal.com webhook integration.'},
    'task_overdue': {'live': True, 'note': 'Triggered via overdue scan (POST /api/crm/notifications/check-overdue/).'},
}


def _scope_tasks_queryset(user):
    qs = CRMTask.objects.select_related('assignee', 'created_by', 'lead', 'client', 'deal')
    role = resolve_crm_role(user)
    if role == 'admin':
        return qs
    if role == 'sales':
        return qs.filter(
            Q(assignee=user)
            | Q(created_by=user)
            | Q(lead__isnull=False)
            | Q(client__isnull=False)
            | Q(deal__isnull=False)
            | Q(outreach_prospect__isnull=False)
            | Q(outreach_campaign__isnull=False)
        )
    if role == 'delivery':
        return qs.filter(
            Q(assignee=user)
            | Q(created_by=user)
            | Q(client__isnull=False)
        )
    if role == 'viewer':
        # Viewer can only read tasks explicitly assigned to themselves
        return qs.filter(assignee=user)
    return qs.none()


def _local_day_bounds_utc(target_date):
    tz = timezone.get_current_timezone()
    start_local = timezone.make_aware(datetime.combine(target_date, time.min), tz)
    end_local = start_local + timedelta(days=1)
    return start_local, end_local


class CRMTaskAssigneesView(APIView):
    crm_section = 'follow-ups'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        users = User.objects.filter(is_active=True).filter(
            Q(is_staff=True) | Q(is_superuser=True)
        ).order_by('username')
        return Response([{'id': u.id, 'username': u.username, 'email': u.email} for u in users])


class CRMTaskListView(APIView):
    crm_section = 'follow-ups'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        base_qs = _scope_tasks_queryset(request.user)
        qs = base_qs
        params = request.query_params
        now = timezone.now()
        local_today = timezone.localtime(now).date()
        today_start, today_end = _local_day_bounds_utc(local_today)

        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(project_ref__icontains=search)
                | Q(lead__name__icontains=search)
                | Q(client__company_name__icontains=search)
                | Q(deal__title__icontains=search)
            )

        assignee = (params.get('assignee') or '').strip()
        if assignee and assignee.lower() != 'all':
            if assignee.lower() == 'me':
                qs = qs.filter(assignee=request.user)
            elif assignee.lower() == 'unassigned':
                qs = qs.filter(assignee__isnull=True)
            else:
                try:
                    qs = qs.filter(assignee_id=int(assignee))
                except (TypeError, ValueError):
                    qs = qs.none()

        status_filter = (params.get('status') or '').strip().lower()
        if status_filter and status_filter != 'all':
            if status_filter == 'overdue':
                qs = qs.filter(status__in=['Pending', 'In Progress'], due_at__lt=now)
            elif status_filter == 'pending':
                qs = qs.filter(status='Pending')
            elif status_filter in ('in progress', 'in_progress'):
                qs = qs.filter(status='In Progress')
            elif status_filter == 'completed':
                qs = qs.filter(status='Completed')

        priority = (params.get('priority') or '').strip()
        if priority and priority.lower() != 'all':
            qs = qs.filter(priority__iexact=priority)

        due_filter = (params.get('due') or '').strip().lower()
        if due_filter == 'today':
            # Matches summary['due_today'] (open tasks due within project local day)
            qs = qs.filter(status__in=['Pending', 'In Progress'], due_at__gte=today_start, due_at__lt=today_end)
        elif due_filter == 'overdue':
            qs = qs.filter(status__in=['Pending', 'In Progress'], due_at__lt=now)
        elif due_filter == 'upcoming':
            qs = qs.filter(status__in=['Pending', 'In Progress'], due_at__gte=today_end)
        elif due_filter == 'none':
            qs = qs.filter(due_at__isnull=True)

        due_from = parse_date((params.get('due_from') or '').strip())
        if due_from:
            s_from, _ = _local_day_bounds_utc(due_from)
            qs = qs.filter(due_at__gte=s_from)
        due_to = parse_date((params.get('due_to') or '').strip())
        if due_to:
            _, e_to = _local_day_bounds_utc(due_to)
            qs = qs.filter(due_at__lt=e_to)

        target_type = (params.get('target_type') or '').strip().lower()
        target_id = (params.get('target_id') or '').strip()
        if target_type == 'lead':
            qs = qs.filter(lead_id=target_id) if target_id else qs.filter(lead__isnull=False)
        elif target_type == 'client':
            qs = qs.filter(client_id=target_id) if target_id else qs.filter(client__isnull=False)
        elif target_type == 'deal':
            qs = qs.filter(deal_id=target_id) if target_id else qs.filter(deal__isnull=False)
        elif target_type == 'project':
            qs = qs.filter(project_ref=target_id) if target_id else qs.exclude(project_ref='')

        sort_key = (params.get('sort') or 'due_at').strip()
        qs = qs.order_by(TASK_ALLOWED_SORTS.get(sort_key, 'due_at'), '-created_at')

        summary = {
            'total': base_qs.count(),
            'pending': base_qs.filter(status='Pending').count(),
            'in_progress': base_qs.filter(status='In Progress').count(),
            'completed': base_qs.filter(status='Completed').count(),
            'overdue': base_qs.filter(status__in=['Pending', 'In Progress'], due_at__lt=now).count(),
            'due_today': base_qs.filter(status__in=['Pending', 'In Progress'], due_at__gte=today_start, due_at__lt=today_end).count(),
            'timezone': settings.TIME_ZONE,
        }

        try:
            page = max(1, int(params.get('page') or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(params.get('page_size') or 20)))
        except (TypeError, ValueError):
            page_size = 20

        total_count = qs.count()
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * page_size
        items = qs[offset:offset + page_size]

        return Response({
            'count': total_count,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'summary': summary,
            'results': CRMTaskSerializer(items, many=True).data,
        })

    def post(self, request):
        role = resolve_crm_role(request.user)
        if role == 'delivery' and (request.data.get('lead') or request.data.get('deal')):
            return Response(
                {'detail': 'Delivery role cannot link tasks to sales leads or deals.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = CRMTaskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            task_status = serializer.validated_data.get('status', 'Pending')
            assignee = serializer.validated_data.get('assignee') or request.user
            task = serializer.save(
                id=f"tsk-{uuid.uuid4().hex[:8]}",
                created_by=request.user,
                assignee=assignee,
                completed_at=timezone.now() if task_status == 'Completed' else None,
            )
            AuditLog.objects.create(
                action='CRM Task Created',
                details=f"Task #{task.id} created (priority={task.priority}, status={task.status}).",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        # Immediately trigger deadline check if the newly created task is already within 24h
        check_approaching_task_deadlines(window_hours=24, recipient_only=task.assignee)

        task = _scope_tasks_queryset(request.user).filter(pk=task.id).first() or task
        return Response(CRMTaskSerializer(task).data, status=status.HTTP_201_CREATED)


class CRMTaskDetailView(APIView):
    crm_section = 'follow-ups'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, task_id):
        task = _scope_tasks_queryset(request.user).filter(pk=task_id).first()
        if not task:
            return Response({'detail': 'Task not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMTaskSerializer(task).data)

    def patch(self, request, task_id):
        task = _scope_tasks_queryset(request.user).filter(pk=task_id).first()
        if not task:
            return Response({'detail': 'Task not found.'}, status=status.HTTP_404_NOT_FOUND)

        role = resolve_crm_role(request.user)
        if role == 'delivery' and (request.data.get('lead') or request.data.get('deal')):
            return Response(
                {'detail': 'Delivery role cannot link tasks to sales leads or deals.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        old_due = task.due_at
        old_status = task.status
        old_assignee = task.assignee
        serializer = CRMTaskSerializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            extra = {}
            new_status = serializer.validated_data.get('status', old_status)
            if new_status == 'Completed' and old_status != 'Completed':
                extra['completed_at'] = timezone.now()
            elif new_status != 'Completed' and old_status == 'Completed':
                extra['completed_at'] = None
            new_due = serializer.validated_data.get('due_at', old_due)
            if new_due != old_due:
                extra['reminder_notified_at'] = None
            task = serializer.save(**extra)
            AuditLog.objects.create(
                action='CRM Task Updated',
                details=f"Task #{task.id} updated (status={task.status}).",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        if task.assignee_id != (old_assignee.id if old_assignee else None):
            notify_task_reassigned(task, old_assignee, task.assignee, actor=request.user.username)

        if task.status != 'Completed' and task.assignee:
            check_approaching_task_deadlines(window_hours=24, recipient_only=task.assignee)

        task = _scope_tasks_queryset(request.user).filter(pk=task.id).first() or task
        return Response(CRMTaskSerializer(task).data)

    def delete(self, request, task_id):
        task = _scope_tasks_queryset(request.user).filter(pk=task_id).first()
        if not task:
            return Response({'detail': 'Task not found.'}, status=status.HTTP_404_NOT_FOUND)
        role = resolve_crm_role(request.user)
        if role != 'admin' and task.created_by_id != request.user.id and task.assignee_id != request.user.id:
            return Response({'detail': 'Only an admin, creator, or assignee can delete this task.'}, status=status.HTTP_403_FORBIDDEN)
        tid = task.id
        task.delete()
        AuditLog.objects.create(
            action='CRM Task Deleted',
            details=f"Task #{tid} deleted.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({'detail': 'Task deleted.'}, status=status.HTTP_200_OK)


class CRMNotificationListView(APIView):
    """Strictly recipient-scoped in-app notifications for the authenticated CRM user."""

    permission_classes = [IsCRMUser]

    def get(self, request):
        # Opportunistically check approaching deadlines ONLY for the current user's tasks
        check_approaching_task_deadlines(window_hours=24, recipient_only=request.user)

        base_qs = CRMNotification.objects.filter(recipient=request.user)
        qs = base_qs
        params = request.query_params

        unread_only = (params.get('unread') or '').strip().lower()
        if unread_only in ('true', '1'):
            qs = qs.filter(is_read=False)

        event_type = (params.get('event_type') or '').strip()
        if event_type and event_type.lower() != 'all':
            qs = qs.filter(event_type=event_type)

        unread_count = base_qs.filter(is_read=False).count()
        try:
            page = max(1, int(params.get('page') or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(params.get('page_size') or 20)))
        except (TypeError, ValueError):
            page_size = 20

        total_count = qs.count()
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * page_size
        items = qs.order_by('-created_at')[offset:offset + page_size]

        return Response({
            'unread_count': unread_count,
            'count': total_count,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'timezone': settings.TIME_ZONE,
            'event_status': NOTIFICATION_EVENT_STATUS,
            'results': CRMNotificationSerializer(items, many=True).data,
        })


class CRMNotificationUnreadCountView(APIView):
    permission_classes = [IsCRMUser]

    def get(self, request):
        # Ensure approaching deadlines for the current user are reflected in the header badge
        check_approaching_task_deadlines(window_hours=24, recipient_only=request.user)
        count = CRMNotification.objects.filter(recipient=request.user, is_read=False).count()
        return Response({'unread_count': count})


class CRMNotificationMarkReadView(APIView):
    permission_classes = [IsCRMUser]

    def post(self, request, notif_id):
        notif = CRMNotification.objects.filter(pk=notif_id, recipient=request.user).first()
        if not notif:
            return Response({'detail': 'Notification not found.'}, status=status.HTTP_404_NOT_FOUND)
        if not notif.is_read:
            notif.is_read = True
            notif.read_at = timezone.now()
            notif.save(update_fields=['is_read', 'read_at'])
        unread = CRMNotification.objects.filter(recipient=request.user, is_read=False).count()
        return Response({
            'notification': CRMNotificationSerializer(notif).data,
            'unread_count': unread,
        })


class CRMNotificationMarkAllReadView(APIView):
    permission_classes = [IsCRMUser]

    def post(self, request):
        now = timezone.now()
        updated = CRMNotification.objects.filter(recipient=request.user, is_read=False).update(
            is_read=True, read_at=now
        )
        return Response({'marked_read': updated, 'unread_count': 0})


class CRMNotificationCheckDeadlinesView(APIView):
    permission_classes = [IsCRMUser]

    def post(self, request):
        role = resolve_crm_role(request.user)
        try:
            window_hours = int(request.data.get('window_hours', 24))
        except (TypeError, ValueError):
            window_hours = 24
        window_hours = max(1, min(168, window_hours))

        # Only admins can scan deadlines for all staff; others scan only their own
        recipient_scope = None if role == 'admin' else request.user
        created = check_approaching_task_deadlines(window_hours=window_hours, recipient_only=recipient_scope)
        unread = CRMNotification.objects.filter(recipient=request.user, is_read=False).count()
        return Response({'created_count': created, 'unread_count': unread, 'window_hours': window_hours})


class CRMNotificationCheckOverdueView(APIView):
    permission_classes = [IsCRMUser]

    def post(self, request):
        role = resolve_crm_role(request.user)
        scope = None if role == 'admin' else request.user
        created = check_overdue_tasks(recipient_only=scope)
        unread = CRMNotification.objects.filter(recipient=request.user, is_read=False).count()
        return Response({'created_count': created, 'unread_count': unread})


class CRMNotificationPreferencesView(APIView):
    permission_classes = [IsCRMUser]

    def get(self, request):
        return Response({'preferences': get_user_notification_prefs(request.user)})

    def put(self, request):
        updated = set_user_notification_prefs(request.user, request.data if isinstance(request.data, dict) else {})
        return Response({'preferences': updated})
