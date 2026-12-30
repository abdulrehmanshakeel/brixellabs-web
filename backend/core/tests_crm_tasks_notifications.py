"""
Comprehensive tests for CRM Tasks & Reminders and In-App Notifications:
- Task creation, validation, assignment, completion toggle (completed_at), and optional links (lead/client/deal/project_ref)
- Dynamic overdue calculation (Completed tasks with past due_at are NEVER overdue)
- Timezone correctness in project timezone (Asia/Karachi, UTC+5), including local day boundary for due=today
- Filters for assignee, status (incl. overdue), due date, priority, linked record
- Real notifications ONLY for real events: new_inquiry, approaching_task_deadline, automation_failure
- Duplicate prevention via UniqueConstraint(recipient, dedupe_key)
- Unread count, mark read, mark all read, safe admin link validation
- Strict RBAC: users cannot view/mark-read other users' notifications; viewer read-only own tasks;
  delivery cannot link/view sales lead/deal tasks; sales cannot see admin's private unlinked tasks

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from datetime import datetime, timedelta, timezone as dt_tz
from unittest.mock import patch
from zoneinfo import ZoneInfo
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.models import (
    CRMClient,
    CRMDeal,
    CRMLead,
    CRMNotification,
    CRMTask,
)
from core.notifications_service import (
    check_approaching_task_deadlines,
    create_notification_safe,
)


class CRMTasksAndNotificationsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(
            username='tn_nonstaff', email='nonstaff@example.test', password='Pw!1234567890', is_staff=False
        )
        self.admin_user = User.objects.create_user(
            username='tn_admin', email='admin@example.test', password='Pw!1234567890', is_staff=True
        )
        self.admin_user.groups.add(admin_grp)

        self.sales_user = User.objects.create_user(
            username='tn_sales', email='sales@example.test', password='Pw!1234567890', is_staff=True
        )
        self.sales_user.groups.add(sales_grp)

        self.delivery_user = User.objects.create_user(
            username='tn_delivery', email='delivery@example.test', password='Pw!1234567890', is_staff=True
        )
        self.delivery_user.groups.add(delivery_grp)

        self.viewer_user = User.objects.create_user(
            username='tn_viewer', email='viewer@example.test', password='Pw!1234567890', is_staff=True
        )
        self.viewer_user.groups.add(viewer_grp)

        self.lead = CRMLead.objects.create(
            id='lead-tn-1', name='Amina Khan', email='amina@example.test',
            service='Web Development', owner=self.sales_user,
        )
        self.crm_client = CRMClient.objects.create(
            id='cli-tn-1', company_name='Orbit Co', contact_name='Zain',
            email='zain@orbit.test', owner=self.sales_user,
        )
        self.deal = CRMDeal.objects.create(
            id='deal-tn-1', client=self.crm_client, title='Orbit Redesign',
            estimated_value='5000.00', currency='USD', owner=self.sales_user,
        )

    def test_task_lifecycle_overdue_calculation_and_filters(self):
        self.client.force_authenticate(user=self.sales_user)

        past_due = (timezone.now() - timedelta(hours=3)).isoformat()
        soon_due = (timezone.now() + timedelta(hours=6)).isoformat()

        # Past-due open task -> overdue=True
        t1 = self.client.post(
            '/api/crm/tasks/',
            {
                'title': 'Send revised scope',
                'description': 'Include timeline breakdown',
                'due_at': past_due,
                'priority': 'High',
                'status': 'Pending',
                'lead': self.lead.id,
            },
            format='json',
        )
        self.assertEqual(t1.status_code, status.HTTP_201_CREATED)
        self.assertTrue(t1.data['is_overdue'])
        self.assertEqual(t1.data['effective_status'], 'Overdue')
        tid1 = t1.data['id']

        # Approaching deadline task linked to client -> triggers notification once
        t2 = self.client.post(
            '/api/crm/tasks/',
            {
                'title': 'Client kickoff call',
                'due_at': soon_due,
                'priority': 'Urgent',
                'assignee': self.sales_user.id,
                'client': self.crm_client.id,
            },
            format='json',
        )
        self.assertEqual(t2.status_code, status.HTTP_201_CREATED)
        self.assertFalse(t2.data['is_overdue'])

        # Filters: status=overdue, target_type=lead, assignee=me
        ov = self.client.get('/api/crm/tasks/?status=overdue')
        self.assertEqual([r['id'] for r in ov.data['results']], [tid1])
        ld = self.client.get(f'/api/crm/tasks/?target_type=lead&target_id={self.lead.id}')
        self.assertEqual([r['id'] for r in ld.data['results']], [tid1])
        me = self.client.get('/api/crm/tasks/?assignee=me')
        self.assertEqual(me.data['count'], 2)

        # Completing past-due task sets completed_at and clears overdue
        done = self.client.patch(f'/api/crm/tasks/{tid1}/', {'status': 'Completed'}, format='json')
        self.assertEqual(done.status_code, status.HTTP_200_OK)
        self.assertFalse(done.data['is_overdue'])
        self.assertEqual(done.data['effective_status'], 'Completed')
        self.assertIsNotNone(done.data['completed_at'])

    def test_timezone_asia_karachi_due_today_boundary(self):
        """
        Verify Asia/Karachi (UTC+5) boundary handling:
        2026-12-30 19:30 UTC is 2026-12-31 00:30 PKT (next local day!).
        2026-12-30 10:00 UTC is 2026-12-30 15:00 PKT (same local day).
        """
        pkt = ZoneInfo('Asia/Karachi')
        fake_now = datetime(2026, 12, 30, 8, 0, tzinfo=dt_tz.utc)  # 13:00 PKT on Dec 30
        same_pkt_day = datetime(2026, 12, 30, 18, 30, tzinfo=dt_tz.utc)  # 23:30 PKT on Dec 30
        next_pkt_day = datetime(2026, 12, 30, 19, 30, tzinfo=dt_tz.utc)  # 00:30 PKT on Dec 31

        t_today = CRMTask.objects.create(
            id='tsk-tz-today', title='Due late PKT Dec 30',
            due_at=same_pkt_day, assignee=self.sales_user, created_by=self.sales_user,
        )
        t_tomorrow = CRMTask.objects.create(
            id='tsk-tz-next', title='Due early PKT Dec 31',
            due_at=next_pkt_day, assignee=self.sales_user, created_by=self.sales_user,
        )

        self.client.force_authenticate(user=self.sales_user)
        with patch('core.crm_tasks_views.timezone.now', return_value=fake_now):
            r_today = self.client.get('/api/crm/tasks/?due=today')
            self.assertEqual([r['id'] for r in r_today.data['results']], [t_today.id])
            self.assertEqual(r_today.data['summary']['timezone'], 'Asia/Karachi')
            self.assertTrue(r_today.data['results'][0]['due_at_local'].endswith('+05:00'))
            self.assertEqual(
                datetime.fromisoformat(r_today.data['results'][0]['due_at_local']).astimezone(pkt).date().isoformat(),
                '2026-12-30',
            )
            r_up = self.client.get('/api/crm/tasks/?due=upcoming')
            self.assertEqual([r['id'] for r in r_up.data['results']], [t_tomorrow.id])

    def test_notifications_real_events_dedupe_mark_read_and_safe_links(self):
        # 1) Real public inquiry creates new_inquiry notification ONLY for admin/sales (NOT delivery/viewer)
        with override_settings(DEBUG=True):
            pub = self.client.post(
                '/api/inquiries/',
                {
                    'name': 'Bilal Ahmed',
                    'email': 'bilal@acme.test',
                    'service': 'AI Chatbots',
                    'project_brief': 'Need support chatbot',
                    'source': 'Contact Page Form',
                },
                format='json',
            )
        self.assertEqual(pub.status_code, status.HTTP_201_CREATED)
        inq_id = pub.data['id']
        self.assertTrue(CRMNotification.objects.filter(recipient=self.admin_user, event_type='new_inquiry', related_id=inq_id).exists())
        self.assertTrue(CRMNotification.objects.filter(recipient=self.sales_user, event_type='new_inquiry', related_id=inq_id).exists())
        self.assertFalse(CRMNotification.objects.filter(recipient=self.delivery_user, event_type='new_inquiry').exists())
        self.assertFalse(CRMNotification.objects.filter(recipient=self.viewer_user, event_type='new_inquiry').exists())

        # 2) Duplicate prevention on repeated event delivery
        _, created_dup = create_notification_safe(
            recipient=self.sales_user,
            event_type='new_inquiry',
            title='Duplicate inquiry alert',
            dedupe_key=f'new_inquiry:{inq_id}',
        )
        self.assertFalse(created_dup)

        # Unsafe external/javascript link_path is sanitized to empty string
        bad_link_n, _ = create_notification_safe(
            recipient=self.sales_user,
            event_type='automation_failure',
            title='Bad link test',
            link_path='javascript:alert(1)',
        )
        self.assertEqual(bad_link_n.link_path, '')

        # 3) Approaching task deadline deduplicates across repeated scans
        due_soon = timezone.now() + timedelta(hours=4)
        task = CRMTask.objects.create(
            id='tsk-dl-1', title='Send quote', due_at=due_soon, assignee=self.sales_user, created_by=self.sales_user,
        )
        c1 = check_approaching_task_deadlines(window_hours=24, recipient_only=self.sales_user)
        c2 = check_approaching_task_deadlines(window_hours=24, recipient_only=self.sales_user)
        self.assertEqual(c1, 1)
        self.assertEqual(c2, 0)

        # 4) Unread count, mark single read, mark all read
        self.client.force_authenticate(user=self.sales_user)
        cnt = self.client.get('/api/crm/notifications/unread-count/')
        self.assertEqual(cnt.data['unread_count'], 3)  # new_inquiry + bad_link_n + approaching_task_deadline

        lst = self.client.get('/api/crm/notifications/')
        self.assertFalse(lst.data['event_status']['consultation_booked']['live'])
        self.assertFalse(lst.data['event_status']['incoming_email']['live'])
        nid = lst.data['results'][0]['id']
        mr = self.client.post(f'/api/crm/notifications/{nid}/read/')
        self.assertEqual(mr.status_code, status.HTTP_200_OK)
        self.assertEqual(mr.data['unread_count'], 2)
        ma = self.client.post('/api/crm/notifications/mark-all-read/')
        self.assertEqual(ma.data['unread_count'], 0)

        # 5) Real outbound email failure triggers automation_failure notification
        with override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY=''):
            with patch('core.emails.urllib.request.urlopen', side_effect=RuntimeError('boom')):
                fail = self.client.post(
                    '/api/crm/emails/send/',
                    {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'Test fail', 'body': 'Testing real failure.'},
                    format='json',
                )
        self.assertEqual(fail.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertTrue(CRMNotification.objects.filter(recipient=self.sales_user, event_type='automation_failure', related_id=fail.data['email_log']['id']).exists())

    def test_strict_rbac_isolation_for_tasks_and_notifications(self):
        admin_private_task = CRMTask.objects.create(
            id='tsk-admin-priv', title='Admin private task', assignee=self.admin_user, created_by=self.admin_user,
        )
        sales_lead_task = CRMTask.objects.create(
            id='tsk-sales-lead', title='Lead call', lead=self.lead, assignee=self.sales_user, created_by=self.sales_user,
        )
        viewer_own_task = CRMTask.objects.create(
            id='tsk-viewer-own', title='Viewer review', assignee=self.viewer_user, created_by=self.admin_user,
        )
        admin_notif, _ = create_notification_safe(
            recipient=self.admin_user, event_type='automation_failure', title='Admin only alert',
        )

        # Anonymous & non-staff blocked on both
        for user in (None, self.non_staff):
            self.client.force_authenticate(user=user)
            expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
            self.assertIn(self.client.get('/api/crm/tasks/').status_code, expected)
            self.assertIn(self.client.get('/api/crm/notifications/').status_code, expected)

        # Sales cannot read/modify admin's private unlinked task or admin's notification
        self.client.force_authenticate(user=self.sales_user)
        self.assertEqual(self.client.get(f'/api/crm/tasks/{admin_private_task.id}/').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(f'/api/crm/notifications/{admin_notif.id}/read/').status_code, status.HTTP_404_NOT_FOUND)

        # Delivery cannot view sales lead task or link new tasks to lead/deal
        self.client.force_authenticate(user=self.delivery_user)
        self.assertEqual(self.client.get(f'/api/crm/tasks/{sales_lead_task.id}/').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.post('/api/crm/tasks/', {'title': 'Forbidden link', 'lead': self.lead.id}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Viewer reads ONLY tasks assigned to self and cannot create/edit/delete
        self.client.force_authenticate(user=self.viewer_user)
        v_list = self.client.get('/api/crm/tasks/')
        self.assertEqual([t['id'] for t in v_list.data['results']], [viewer_own_task.id])
        self.assertEqual(self.client.post('/api/crm/tasks/', {'title': 'Nope'}, format='json').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(f'/api/crm/tasks/{viewer_own_task.id}/', {'status': 'Completed'}, format='json').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(f'/api/crm/tasks/{viewer_own_task.id}/').status_code, status.HTTP_403_FORBIDDEN)

    def test_due_today_matches_summary_and_unread_count_checks_deadlines(self):
        now = timezone.now()
        local_today = timezone.localtime(now).date()
        # Use noon PKT (07:00 UTC) so both open & completed tasks are clearly inside today PKT
        pkt = ZoneInfo('Asia/Karachi')
        noon_pkt = datetime(local_today.year, local_today.month, local_today.day, 12, 0, tzinfo=pkt)
        soon_utc = now + timedelta(hours=2)

        t_open = CRMTask.objects.create(
            id='tsk-dt-open', title='Open today', due_at=soon_utc,
            status='Pending', assignee=self.sales_user, created_by=self.sales_user,
        )
        CRMTask.objects.create(
            id='tsk-dt-done', title='Done today', due_at=noon_pkt,
            status='Completed', completed_at=now, assignee=self.sales_user, created_by=self.sales_user,
        )

        self.client.force_authenticate(user=self.sales_user)
        r_today = self.client.get('/api/crm/tasks/?due=today')
        if timezone.localtime(soon_utc).date() == local_today:
            self.assertEqual(r_today.data['count'], r_today.data['summary']['due_today'])
            self.assertNotIn('tsk-dt-done', [r['id'] for r in r_today.data['results']])

        # unread-count triggers approaching deadline alert immediately and deduplicates
        c1 = self.client.get('/api/crm/notifications/unread-count/')
        c2 = self.client.get('/api/crm/notifications/unread-count/')
        self.assertGreaterEqual(c1.data['unread_count'], 1)
        self.assertEqual(c1.data['unread_count'], c2.data['unread_count'])
        self.assertTrue(
            CRMNotification.objects.filter(
                recipient=self.sales_user, event_type='approaching_task_deadline', related_id=t_open.id
            ).exists()
        )

    def test_rescheduling_task_due_at_emits_new_deadline_notification(self):
        self.client.force_authenticate(user=self.sales_user)
        due_1 = timezone.now() + timedelta(hours=5)
        due_2 = timezone.now() + timedelta(hours=9)
        t = self.client.post(
            '/api/crm/tasks/',
            {'title': 'Rescheduled task', 'due_at': due_1.isoformat(), 'assignee': self.sales_user.id},
            format='json',
        )
        tid = t.data['id']
        self.assertEqual(
            CRMNotification.objects.filter(recipient=self.sales_user, event_type='approaching_task_deadline', related_id=tid).count(),
            1,
        )
        # Reschedule to a new deadline within 24h -> emits 1 new alert for the new due_at
        self.assertEqual(
            self.client.patch(f'/api/crm/tasks/{tid}/', {'due_at': due_2.isoformat()}, format='json').status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            CRMNotification.objects.filter(recipient=self.sales_user, event_type='approaching_task_deadline', related_id=tid).count(),
            2,
        )
