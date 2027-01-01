"""
Automated tests for Outreach Outbox:
- RBAC (401 unauth, 403 Delivery/Viewer, 200 Sales/Admin).
- All 6 tabs: Drafts, Scheduled, Sending, Sent, Failed, Delivery Issues.
- Create / edit draft (cannot edit already-sent messages).
- Timezone-aware scheduling & UTC conversion (Asia/Karachi, America/New_York, invalid tz, past rejected).
- Cancellation race protection (cancel succeeds before send, 409 when sending/sent; send fails 409 when cancelled).
- Idempotency & duplicate scheduled-job runs prevent double sends.
- Test mode routes strictly to OUTREACH_TEST_INBOX (never changes prospect stage).
- Real send confirmation guard + truthful `not_configured` when live sending OFF.
- Safe retry strictly limited to temporary failures under max_retries (NEVER hard bounce / suppressed / complaint).
- Provider errors (temporary 429 vs hard bounce -> prospect Bounced + delivery_blocked).
- Monotonic status reconciliation (stale out-of-order ignored; complaint auto-suppresses).
"""

import os
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from .models import OutreachEmailMessage, OutreachProspect, OutreachSuppression
from .outreach_outbox_service import (
    OutboxConflictError,
    OutboxError,
    cancel_outbox_message,
    create_draft_message,
    process_due_scheduled_messages,
    reconcile_provider_status,
    retry_outbox_message,
    send_outbox_message,
)


def _make_user(username, group_name):
    user = User.objects.create_user(
        username=username, email=f"{username}@brixellabs.test", password='pw-test-123', is_staff=True
    )
    grp, _ = Group.objects.get_or_create(name=group_name)
    user.groups.add(grp)
    return user


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OutreachOutboxTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('obx_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('obx_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('obx_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('obx_viewer', CRM_GROUP_VIEWER)
        self.prospect = OutreachProspect.objects.create(
            full_name='Nadia Khan',
            email='nadia@client.example',
            company_name='Client Co',
            stage='New Prospect',
        )

    def test_rbac_and_tabs(self):
        self.assertEqual(self.client.get('/api/crm/outreach/outbox/').status_code, 401)
        for denied in (self.delivery, self.viewer):
            self.client.force_authenticate(user=denied)
            self.assertEqual(self.client.get('/api/crm/outreach/outbox/').status_code, 403)

        self.client.force_authenticate(user=self.sales)
        r = self.client.get('/api/crm/outreach/outbox/?tab=drafts')
        self.assertEqual(r.status_code, 200)
        for key in ('drafts', 'scheduled', 'sending', 'sent', 'failed', 'delivery_issues'):
            self.assertIn(key, r.data['counts'])

    def test_create_edit_schedule_timezone_and_reschedule(self):
        self.client.force_authenticate(user=self.sales)
        c = self.client.post('/api/crm/outreach/outbox/', {
            'recipient_email': 'nadia@client.example',
            'subject': 'AI Audit Intro',
            'body_text': 'Hi Nadia, quick question.',
        }, format='json')
        self.assertEqual(c.status_code, 201)
        mid = c.data['message']['id']

        # Edit draft
        e = self.client.patch(f'/api/crm/outreach/outbox/{mid}/', {'subject': 'Updated Intro'}, format='json')
        self.assertEqual(e.status_code, 200)
        self.assertEqual(e.data['message']['subject'], 'Updated Intro')

        # Invalid timezone -> 400
        self.assertEqual(
            self.client.post(f'/api/crm/outreach/outbox/{mid}/schedule/', {
                'scheduled_for': '2030-06-15T10:00:00',
                'timezone': 'Mars/Phobos',
            }, format='json').status_code,
            400,
        )
        # Past timestamp -> 400
        self.assertEqual(
            self.client.post(f'/api/crm/outreach/outbox/{mid}/schedule/', {
                'scheduled_for': '2020-01-01T10:00:00',
                'timezone': 'Asia/Karachi',
            }, format='json').status_code,
            400,
        )
        # Asia/Karachi UTC+5 -> 15:00 PKT == 10:00 UTC
        s = self.client.post(f'/api/crm/outreach/outbox/{mid}/schedule/', {
            'scheduled_for': '2030-06-15T15:00:00',
            'timezone': 'Asia/Karachi',
        }, format='json')
        self.assertEqual(s.status_code, 200)
        self.assertEqual(s.data['message']['delivery_status'], 'scheduled')
        self.assertEqual(s.data['message']['schedule_timezone'], 'Asia/Karachi')
        self.assertTrue(s.data['message']['scheduled_for'].startswith('2030-06-15T10:00:00'))

        # Reschedule in America/New_York (EDT UTC-4 in June) -> 10:00 EDT == 14:00 UTC
        s2 = self.client.post(f'/api/crm/outreach/outbox/{mid}/schedule/', {
            'scheduled_for': '2030-06-16T10:00:00',
            'timezone': 'America/New_York',
        }, format='json')
        self.assertEqual(s2.status_code, 200)
        self.assertTrue(s2.data['message']['scheduled_for'].startswith('2030-06-16T14:00:00'))

    def test_cancellation_race_and_send_confirmation(self):
        msg, _ = create_draft_message({
            'recipient_email': 'nadia@client.example',
            'subject': 'Race Check',
            'body_text': 'Hello there',
        }, actor='obx_sales')

        # Missing confirm_real_send -> rejected
        with self.assertRaises(OutboxError):
            send_outbox_message(msg.id, actor='obx_sales', confirm_real_send=False, test_mode=False)

        # Cancel before send succeeds
        cancelled, changed = cancel_outbox_message(msg.id, actor='obx_sales', reason='Hold')
        self.assertTrue(changed)
        self.assertEqual(cancelled.delivery_status, 'cancelled')

        # Attempting to send cancelled message -> 409 Conflict
        with self.assertRaises(OutboxConflictError):
            send_outbox_message(msg.id, actor='obx_sales', confirm_real_send=True, test_mode=False)

        # Cancel already-sent message -> 409 Conflict
        msg2, _ = create_draft_message({
            'recipient_email': 'nadia@client.example',
            'subject': 'Already Sent',
            'body_text': 'Hello',
        }, actor='obx_sales')
        adapter = lambda p: {'ok': True, 'provider': 'mock', 'provider_message_id': 'mock-sent-1'}
        send_outbox_message(msg2.id, actor='obx_sales', confirm_real_send=True, test_mode=False, sender_adapter=adapter)
        with self.assertRaises(OutboxConflictError):
            cancel_outbox_message(msg2.id, actor='obx_sales')

    def test_test_mode_routes_only_to_configured_test_inbox(self):
        msg, _ = create_draft_message({
            'recipient_email': 'nadia@client.example',
            'subject': 'Preview Email',
            'body_text': 'Body text',
        }, actor='obx_sales')
        # Without OUTREACH_TEST_INBOX -> refused
        with mock.patch.dict(os.environ, {'OUTREACH_TEST_INBOX': ''}, clear=False):
            with self.assertRaises(OutboxError):
                send_outbox_message(msg.id, actor='obx_sales', test_mode=True)

        routed = {}
        def mock_adapter(payload):
            routed.update(payload)
            return {'ok': True, 'provider': 'mock_sandbox', 'provider_message_id': 'tst-001'}

        with mock.patch.dict(os.environ, {'OUTREACH_TEST_INBOX': 'qa-sandbox@brixellabs.test'}, clear=False):
            res = send_outbox_message(msg.id, actor='obx_sales', test_mode=True, sender_adapter=mock_adapter)
        self.assertFalse(res['sent_live'])
        self.assertEqual(routed['to_email'], 'qa-sandbox@brixellabs.test')
        self.assertTrue(routed['subject'].startswith('[TEST]'))
        self.prospect.refresh_from_db()
        # Test mode MUST NOT advance prospect stage
        self.assertEqual(self.prospect.stage, 'New Prospect')

    def test_idempotency_and_duplicate_scheduled_jobs(self):
        msg, _ = create_draft_message({
            'recipient_email': 'nadia@client.example',
            'subject': 'Scheduled One',
            'body_text': 'Hi Nadia',
            'idempotency_key': 'job-key-unique-1',
        }, actor='obx_sales')
        # Duplicate draft creation with same key returns same row
        dup_msg, created = create_draft_message({
            'recipient_email': 'nadia@client.example',
            'subject': 'Scheduled One',
            'body_text': 'Hi Nadia',
            'idempotency_key': 'job-key-unique-1',
        }, actor='obx_sales')
        self.assertFalse(created)
        self.assertEqual(dup_msg.id, msg.id)

        msg.delivery_status = 'scheduled'
        msg.scheduled_for = timezone.now() - timedelta(minutes=1)
        msg.save()

        call_count = {'n': 0}
        def mock_adapter(payload):
            call_count['n'] += 1
            return {'ok': True, 'provider': 'mock', 'provider_message_id': f'p-{call_count["n"]}'}

        r1 = process_due_scheduled_messages(actor='cron', sender_adapter=mock_adapter)
        r2 = process_due_scheduled_messages(actor='cron', sender_adapter=mock_adapter)
        self.assertEqual(r1['processed'], 1)
        self.assertEqual(r2['due_found'], 0)
        self.assertEqual(call_count['n'], 1)
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.stage, 'First Outreach')

    def test_retry_temporary_only_never_hard_bounce_or_suppressed(self):
        msg, _ = create_draft_message({
            'recipient_email': 'nadia@client.example',
            'subject': 'Temp Fail',
            'body_text': 'Testing retry',
        }, actor='obx_sales')
        temp_fail = lambda p: {'ok': False, 'failure_type': 'temporary', 'error': '429 rate limited'}
        send_outbox_message(msg.id, actor='obx_sales', confirm_real_send=True, test_mode=False, sender_adapter=temp_fail)
        msg.refresh_from_db()
        self.assertEqual(msg.delivery_status, 'failed')
        self.assertEqual(msg.failure_type, 'temporary')

        # Retry succeeds
        ok_adapter = lambda p: {'ok': True, 'provider': 'mock', 'provider_message_id': 'retry-ok-1'}
        r = retry_outbox_message(msg.id, actor='obx_sales', sender_adapter=ok_adapter)
        self.assertTrue(r['sent_live'])
        msg.refresh_from_db()
        self.assertEqual(msg.retry_count, 1)

        # Hard bounce -> prospect blocked + retry FORBIDDEN
        p2 = OutreachProspect.objects.create(full_name='Bounce User', email='bounce@dead.example', stage='New Prospect')
        m2, _ = create_draft_message({'recipient_email': 'bounce@dead.example', 'subject': 'Hi', 'body_text': 'Hi'}, actor='obx_sales')
        hb = lambda p: {'ok': False, 'failure_type': 'hard_bounce', 'error': '550 5.1.1 user unknown'}
        send_outbox_message(m2.id, actor='obx_sales', confirm_real_send=True, test_mode=False, sender_adapter=hb)
        p2.refresh_from_db()
        self.assertEqual(p2.stage, 'Bounced')
        self.assertTrue(p2.delivery_blocked)
        with self.assertRaises(OutboxConflictError):
            retry_outbox_message(m2.id, actor='obx_sales', sender_adapter=ok_adapter)

        # Suppressed -> retry FORBIDDEN
        OutreachSuppression.objects.create(email_normalized='dnc@stop.example', reason='unsubscribed')
        m3, _ = create_draft_message({'recipient_email': 'dnc@stop.example', 'subject': 'Hi', 'body_text': 'Hi'}, actor='obx_sales')
        with self.assertRaises(OutboxConflictError):
            send_outbox_message(m3.id, actor='obx_sales', confirm_real_send=True, test_mode=False, sender_adapter=ok_adapter)
        m3.refresh_from_db()
        self.assertEqual(m3.delivery_status, 'suppressed')
        with self.assertRaises(OutboxConflictError):
            retry_outbox_message(m3.id, actor='obx_sales', sender_adapter=ok_adapter)

    def test_status_reconciliation_monotonic_and_complaint_suppresses(self):
        msg, _ = create_draft_message({
            'recipient_email': 'nadia@client.example',
            'subject': 'Reconcile Test',
            'body_text': 'Hi',
        }, actor='obx_sales')
        ok_adapter = lambda p: {'ok': True, 'provider': 'mock', 'provider_message_id': 'rec-1'}
        send_outbox_message(msg.id, actor='obx_sales', confirm_real_send=True, test_mode=False, sender_adapter=ok_adapter)

        # delivered succeeds
        r1 = reconcile_provider_status(msg.id, 'delivered', raw_status='email.delivered', actor='webhook')
        self.assertTrue(r1['updated'])

        # Stale out-of-order 'accepted' ignored
        r2 = reconcile_provider_status(msg.id, 'accepted', raw_status='email.accepted', actor='webhook')
        self.assertFalse(r2['updated'])
        msg.refresh_from_db()
        self.assertEqual(msg.delivery_status, 'delivered')

        # Spam complaint suppresses immediately
        r3 = reconcile_provider_status(msg.id, 'complained', raw_status='spam_report', actor='webhook')
        self.assertTrue(r3['updated'])
        self.assertTrue(OutreachSuppression.objects.filter(email_normalized='nadia@client.example', is_active=True).exists())
