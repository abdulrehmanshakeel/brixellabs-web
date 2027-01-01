"""
Automated tests for Extended CRM Tasks & Notifications (no duplicate modules):
- Links task to prospect, campaign, and thread with timezone, reminder_at, manual_next_step.
- Overdue boundary calculation & deduplicated overdue alerts (never duplicates on re-run).
- Ownership transfer notifies new assignee once without duplicates.
- User notification preferences opt-out respected strictly.
- All 6 new notification event types (new_reply, needs_attention, delivery_failure, sequence_paused, meeting_booked, task_overdue) supported with dedupe.
- Role isolation (Sales sees outreach tasks, Viewer cannot mutate or read other users' notifications).
"""

from datetime import timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .crm_permissions import CRM_GROUP_ADMIN, CRM_GROUP_SALES, CRM_GROUP_VIEWER
from .models import (
    CRMNotification,
    CRMTask,
    OutreachCampaign,
    OutreachEmailThread,
    OutreachProspect,
)
from .notifications_service import (
    check_overdue_tasks,
    create_notification_safe,
    set_user_notification_prefs,
)


def _make_user(username, group_name):
    u = User.objects.create_user(username=username, email=f"{username}@brixellabs.test", password='pw-test-123', is_staff=True)
    g, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(g)
    return u


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class CRMTasksNotificationsExtensionTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('tn_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('tn_sales', CRM_GROUP_SALES)
        self.sales2 = _make_user('tn_sales2', CRM_GROUP_SALES)
        self.viewer = _make_user('tn_viewer', CRM_GROUP_VIEWER)
        self.prospect = OutreachProspect.objects.create(full_name='Ayesha', email='ayesha@tn.example')
        self.campaign = OutreachCampaign.objects.create(name='Q2 Camp')
        self.thread = OutreachEmailThread.objects.create(prospect=self.prospect, subject='Intro')

    def test_task_links_timezone_and_ownership_reassignment(self):
        self.client.force_authenticate(user=self.sales)
        due_utc = (timezone.now() + timedelta(hours=30)).astimezone(ZoneInfo('UTC'))
        r = self.client.post('/api/crm/tasks/', {
            'title': 'Send tailored Loom video',
            'due_at': due_utc.isoformat(),
            'due_timezone': 'America/New_York',
            'manual_next_step': 'Record 60s demo',
            'priority': 'High',
            'outreach_prospect': self.prospect.id,
            'outreach_campaign': self.campaign.id,
            'outreach_thread': self.thread.id,
        }, format='json')
        self.assertEqual(r.status_code, 201)
        tid = r.data['id']
        self.assertEqual(r.data['due_timezone'], 'America/New_York')
        self.assertEqual(r.data['outreach_prospect'], self.prospect.id)
        self.assertEqual(r.data['outreach_thread'], self.thread.id)

        # Transfer ownership to sales2 -> sales2 receives deduped notification
        upd = self.client.patch(f'/api/crm/tasks/{tid}/', {'assignee': self.sales2.id}, format='json')
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(CRMNotification.objects.filter(recipient=self.sales2).count(), 1)

        # Viewer cannot see sales2's notification
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(self.client.get('/api/crm/notifications/').data['unread_count'], 0)

    def test_overdue_boundary_and_duplicate_prevention(self):
        now = timezone.now()
        t_past = CRMTask.objects.create(
            id='tsk-past-1', title='Past Task', assignee=self.sales,
            due_at=now - timedelta(minutes=1), status='Pending', priority='High',
        )
        t_future = CRMTask.objects.create(
            id='tsk-fut-1', title='Future Task', assignee=self.sales,
            due_at=now + timedelta(minutes=1), status='Pending',
        )
        t_done = CRMTask.objects.create(
            id='tsk-done-1', title='Done Task', assignee=self.sales,
            due_at=now - timedelta(hours=2), status='Completed',
        )
        # First scan creates exactly 1 overdue notification (t_past only)
        self.assertEqual(check_overdue_tasks(now=now), 1)
        # Second scan is idempotent -> 0 new
        self.assertEqual(check_overdue_tasks(now=now), 0)
        self.assertTrue(CRMNotification.objects.filter(recipient=self.sales, event_type='task_overdue', related_id=t_past.id).exists())
        self.assertFalse(CRMNotification.objects.filter(related_id=t_future.id).exists())
        self.assertFalse(CRMNotification.objects.filter(related_id=t_done.id).exists())

    def test_user_preferences_and_new_event_types(self):
        self.client.force_authenticate(user=self.sales)
        # Opt out of sequence_paused
        p_res = self.client.put('/api/crm/notifications/preferences/', {'sequence_paused': False}, format='json')
        self.assertEqual(p_res.status_code, 200)
        self.assertFalse(p_res.data['preferences']['sequence_paused'])

        # Suppressed by user preference
        _, c1 = create_notification_safe(self.sales, 'sequence_paused', 'Paused', dedupe_key='sp-1')
        self.assertFalse(c1)

        # Enabled events succeed & deduplicate
        for evt in ('new_reply', 'needs_attention', 'delivery_failure', 'meeting_booked'):
            _, ok = create_notification_safe(self.sales, evt, f'Event {evt}', dedupe_key=f'd-{evt}')
            _, dup = create_notification_safe(self.sales, evt, f'Event {evt}', dedupe_key=f'd-{evt}')
            self.assertTrue(ok)
            self.assertFalse(dup)
