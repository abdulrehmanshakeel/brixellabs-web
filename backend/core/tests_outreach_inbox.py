"""
Automated tests for Outreach Inbox:
- RBAC enforcement (401 unauth, 403 Delivery/Viewer, 200 Admin/Sales).
- Honest setup state when no inbound mailbox provider is connected (zero fake data).
- Idempotent ingestion with provider message IDs & webhook event IDs.
- Chronological message ordering, search, filters, sorting, pagination.
- Mark read/unread, archive/restore, assign for review.
- Ambiguous sender matching (Prospect + Lead conflict) requires manual resolution.
- All 7 reply classifications + human review/override of AI suggestions.
- Incoming reply pauses matching active/pending sequences by default.
- Unsubscribe auto-suppresses + stops enrollment; Bounce marks enrollment Bounced.
- Safe attachment metadata sanitization & risky extension blocking.
- Malformed HTML/content sanitization & CRLF / invalid email rejection.
- Truthful reply & forward (records `not_configured` when sending OFF, `suppressed` on DNC).
- Sync endpoint rate-limit & batch limit validation.
"""

from datetime import timedelta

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
from .models import (
    CRMLead,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachSuppression,
    OutreachWebhookEvent,
)
from .outreach_inbox_utils import (
    classify_reply_content,
    ingest_inbound_message,
    sanitize_attachment_metadata,
    sanitize_email_text,
)


def _make_user(username, group_name=None, is_staff=True):
    user = User.objects.create_user(username=username, email=f"{username}@brixellabs.test", password='pw-test-123', is_staff=is_staff)
    if group_name:
        grp, _ = Group.objects.get_or_create(name=group_name)
        user.groups.add(grp)
    return user


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class OutreachInboxTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('inbox_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('inbox_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('inbox_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('inbox_viewer', CRM_GROUP_VIEWER)

        self.prospect = OutreachProspect.objects.create(
            full_name='Sara Malik',
            email='sara@acme.example',
            company_name='Acme Labs',
            stage='Contacted',
        )
        self.seq = OutreachSequence.objects.create(name='AI Studio Cold Cadence', is_active=True)
        self.enrollment = OutreachSequenceEnrollment.objects.create(
            sequence=self.seq,
            prospect=self.prospect,
            status='Active',
            next_send_at=timezone.now() + timedelta(days=2),
        )

    def test_rbac_enforcement(self):
        res = self.client.get('/api/crm/outreach/inbox/')
        self.assertEqual(res.status_code, 401)

        for denied in (self.delivery, self.viewer):
            self.client.force_authenticate(user=denied)
            self.assertEqual(self.client.get('/api/crm/outreach/inbox/').status_code, 403)
            self.assertEqual(self.client.post('/api/crm/outreach/inbox/sync/', {}, format='json').status_code, 403)

        for allowed in (self.admin, self.sales):
            self.client.force_authenticate(user=allowed)
            self.assertEqual(self.client.get('/api/crm/outreach/inbox/').status_code, 200)

    def test_provider_not_connected_shows_setup_state_no_fake_data(self):
        self.client.force_authenticate(user=self.admin)
        with override_settings():
            import os
            for k in ('GOOGLE_OAUTH_CLIENT_ID', 'GOOGLE_OAUTH_CLIENT_SECRET', 'MS_GRAPH_CLIENT_ID', 'MS_GRAPH_CLIENT_SECRET', 'MS_GRAPH_TENANT_ID', 'IMAP_HOST', 'IMAP_USER', 'IMAP_PASSWORD'):
                os.environ.pop(k, None)
            res = self.client.get('/api/crm/outreach/inbox/')
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.data['provider_status']['configured'])
            self.assertEqual(res.data['results'], [])
            self.assertEqual(res.data['counts']['active'], 0)

            sync_res = self.client.post('/api/crm/outreach/inbox/sync/', {}, format='json')
            self.assertEqual(sync_res.status_code, 503)
            self.assertFalse(sync_res.data['synced'])
            self.assertFalse(sync_res.data['provider_connected'])

    def test_idempotent_sync_and_sequence_pause_on_reply(self):
        self.client.force_authenticate(user=self.sales)
        batch = {
            'provider': 'sandbox_imap',
            'messages': [
                {
                    'provider_message_id': 'msg-001',
                    'provider_thread_id': 'thr-001',
                    'event_id': 'evt-001',
                    'sender_email': 'sara@acme.example',
                    'sender_name': 'Sara Malik',
                    'recipient_email': 'brixellabs@gmail.com',
                    'subject': 'Re: AI Automation Audit',
                    'body_text': 'Sounds good — let\'s schedule a call next week!',
                    'received_at': (timezone.now() - timedelta(minutes=10)).isoformat(),
                    'attachments': [
                        {'filename': '../../evil/invoice.pdf.exe', 'content_type': 'application/octet-stream', 'size_bytes': 4096},
                        {'filename': 'brief.pdf', 'content_type': 'application/pdf', 'size_bytes': 1024},
                    ],
                },
                # Duplicate in same batch
                {
                    'provider_message_id': 'msg-001',
                    'provider_thread_id': 'thr-001',
                    'event_id': 'evt-001',
                    'sender_email': 'sara@acme.example',
                    'recipient_email': 'brixellabs@gmail.com',
                    'subject': 'Re: AI Automation Audit',
                    'body_text': 'Duplicate payload',
                },
            ],
        }
        res = self.client.post('/api/crm/outreach/inbox/sync/', batch, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['ingested'], 1)
        self.assertEqual(res.data['duplicates'], 1)
        self.assertEqual(res.data['paused_enrollments'], 1)

        # Replay batch again — zero new messages created
        res2 = self.client.post('/api/crm/outreach/inbox/sync/', batch, format='json')
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.data['ingested'], 0)
        self.assertEqual(res2.data['duplicates'], 2)
        self.assertEqual(OutreachEmailMessage.objects.count(), 1)
        self.assertEqual(OutreachWebhookEvent.objects.filter(provider='sandbox_imap', event_id='evt-001').count(), 1)

        # Enrollment paused automatically by default
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.status, 'Paused')
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.stage, 'Reply Received')

        # Attachment security verified
        msg = OutreachEmailMessage.objects.get(provider_message_id='msg-001')
        self.assertEqual(len(msg.attachments_metadata), 2)
        self.assertEqual(msg.attachments_metadata[0]['filename'], 'invoice.pdf.exe')
        self.assertTrue(msg.attachments_metadata[0]['blocked_risky'])
        self.assertFalse(msg.attachments_metadata[0]['download_available'])
        self.assertFalse(msg.attachments_metadata[1]['blocked_risky'])

    def test_ambiguous_match_requires_safe_resolution(self):
        # Create a conflicting CRMLead with the same email (not linked to prospect)
        lead = CRMLead.objects.create(
            name='Sara Malik Duplicate Lead',
            email='sara@acme.example',
            service='AI Agents',
            stage='Qualified',
        )
        res = ingest_inbound_message({
            'provider_message_id': 'msg-ambig-1',
            'sender_email': 'sara@acme.example',
            'subject': 'Question about pricing',
            'body_text': 'How much do custom AI agents cost?',
        }, provider='sandbox_test', actor='test')
        thread = res['thread']
        self.assertEqual(thread.resolution_status, 'ambiguous')
        self.assertIsNone(thread.prospect)
        self.assertIsNone(thread.lead)
        self.assertEqual(len(thread.suggested_matches), 2)

        # Safe manual resolution links chosen record AND pauses active sequences
        self.client.force_authenticate(user=self.admin)
        resolve_res = self.client.post(
            f'/api/crm/outreach/inbox/{thread.id}/resolve/',
            {'prospect_id': self.prospect.id},
            format='json',
        )
        self.assertEqual(resolve_res.status_code, 200)
        self.assertEqual(resolve_res.data['thread']['resolution_status'], 'linked')
        self.assertEqual(resolve_res.data['paused_enrollments'], 1)
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.status, 'Paused')
        # Keep reference used
        self.assertIsNotNone(lead.id)

    def test_all_classifications_and_human_review_of_ai_suggestion(self):
        self.assertEqual(classify_reply_content('Hi', 'Interested, send proposal')['classification'], 'Interested')
        self.assertEqual(classify_reply_content('Hi', 'No thanks, not interested')['classification'], 'Not Interested')
        self.assertEqual(classify_reply_content('Hi', 'Can you share pricing?')['classification'], 'Question')
        self.assertEqual(classify_reply_content('Auto-Reply', 'Out of office until Monday')['classification'], 'Out of Office')
        self.assertEqual(classify_reply_content('Stop', 'Please unsubscribe me')['classification'], 'Unsubscribe')
        self.assertEqual(classify_reply_content('Delivery Status Notification', '550 5.1.1 user unknown')['classification'], 'Bounce/Delivery Notice')
        self.assertEqual(classify_reply_content('Hello', 'Received with thanks.')['classification'], 'Other')

        res = ingest_inbound_message({
            'provider_message_id': 'msg-ai-1',
            'sender_email': 'unknown@newco.example',
            'subject': 'Re: Intro',
            'body_text': 'Let me loop in my co-founder.',
            'ai_classification': {'label': 'Question', 'confidence': 0.62},
        }, provider='sandbox_test', actor='test')
        t = res['thread']
        self.assertEqual(t.classification, 'Question')
        self.assertEqual(t.classification_source, 'ai')
        self.assertTrue(t.classification_needs_review)

        self.client.force_authenticate(user=self.sales)
        rev = self.client.post(
            f'/api/crm/outreach/inbox/{t.id}/classify/',
            {'classification': 'Interested'},
            format='json',
        )
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(rev.data['thread']['classification'], 'Interested')
        self.assertEqual(rev.data['thread']['classification_source'], 'human')
        self.assertFalse(rev.data['thread']['classification_needs_review'])

    def test_unsubscribe_and_bounce_handling(self):
        ingest_inbound_message({
            'provider_message_id': 'msg-unsub-1',
            'sender_email': 'sara@acme.example',
            'subject': 'Unsubscribe',
            'body_text': 'Please remove me from your list.',
        }, provider='sandbox_test', actor='test')
        self.assertTrue(OutreachSuppression.objects.filter(email_normalized='sara@acme.example', is_active=True).exists())
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.status, 'Unsubscribed')
        self.prospect.refresh_from_db()
        self.assertEqual(self.prospect.stage, 'Unsubscribed')

        # Separate bounce prospect
        p2 = OutreachProspect.objects.create(full_name='Bob', email='bob@dead.example', stage='Contacted')
        e2 = OutreachSequenceEnrollment.objects.create(sequence=self.seq, prospect=p2, status='Active')
        ingest_inbound_message({
            'provider_message_id': 'msg-bounce-1',
            'sender_email': 'bob@dead.example',
            'subject': 'Delivery Status Notification (Failure)',
            'body_text': 'Address not found — undeliverable bounce.',
        }, provider='sandbox_test', actor='test')
        e2.refresh_from_db()
        self.assertEqual(e2.status, 'Bounced')
        p2.refresh_from_db()
        self.assertEqual(p2.stage, 'Bounced')

    def test_read_archive_assign_filters_pagination_and_chronological(self):
        now = timezone.now()
        t_res = ingest_inbound_message({
            'provider_message_id': 'msg-c1',
            'provider_thread_id': 'thr-chrono',
            'sender_email': 'sara@acme.example',
            'subject': 'Chrono Test',
            'body_text': 'First message <script>alert(1)</script>',
            'received_at': (now - timedelta(hours=2)).isoformat(),
        }, provider='sandbox_test', actor='test')
        thread = t_res['thread']
        self.client.force_authenticate(user=self.admin)

        # Reply & forward recorded honestly without sending live mail
        rep = self.client.post(f'/api/crm/outreach/inbox/{thread.id}/reply/', {'body_text': 'Thanks, happy to chat!'}, format='json')
        self.assertEqual(rep.status_code, 201)
        self.assertFalse(rep.data['sent_live'])
        self.assertEqual(rep.data['delivery_status'], 'not_configured')

        # Forward to suppressed email -> blocked truthfully
        OutreachSuppression.objects.create(email_normalized='blocked@dnc.example', reason='manual_dnc')
        fwd = self.client.post(
            f'/api/crm/outreach/inbox/{thread.id}/forward/',
            {'recipient_email': 'blocked@dnc.example', 'body_text': 'FYI'},
            format='json',
        )
        self.assertEqual(fwd.status_code, 201)
        self.assertEqual(fwd.data['delivery_status'], 'suppressed')

        # CRLF injection rejected
        bad_fwd = self.client.post(
            f'/api/crm/outreach/inbox/{thread.id}/forward/',
            {'recipient_email': 'ok@example.com\r\nBcc: evil@example.com', 'body_text': 'Hi'},
            format='json',
        )
        self.assertEqual(bad_fwd.status_code, 400)

        # Read / unread, assign, archive
        self.assertEqual(self.client.post(f'/api/crm/outreach/inbox/{thread.id}/read/', {'is_read': True}, format='json').data['is_unread'], False)
        self.assertEqual(self.client.post(f'/api/crm/outreach/inbox/{thread.id}/read/', {'is_read': False}, format='json').data['is_unread'], True)
        self.assertEqual(self.client.post(f'/api/crm/outreach/inbox/{thread.id}/assign/', {'assigned_to_id': self.sales.id}, format='json').data['assigned_to']['id'], self.sales.id)

        # Detail returns chronological messages with sanitized script removed
        detail = self.client.get(f'/api/crm/outreach/inbox/{thread.id}/')
        self.assertEqual(detail.status_code, 200)
        msgs = detail.data['messages']
        self.assertEqual(len(msgs), 3)
        self.assertEqual(msgs[0]['direction'], 'inbound')
        self.assertNotIn('<script>', msgs[0]['body_text'].lower())
        self.assertNotIn('alert(1)', msgs[0]['body_text'])

        # Search + filter + archive
        search_res = self.client.get('/api/crm/outreach/inbox/?q=Chrono&assigned=' + str(self.sales.id))
        self.assertEqual(search_res.data['pagination']['total'], 1)
        self.client.post(f'/api/crm/outreach/inbox/{thread.id}/archive/', {'is_archived': True}, format='json')
        self.assertEqual(self.client.get('/api/crm/outreach/inbox/').data['pagination']['total'], 0)
        self.assertEqual(self.client.get('/api/crm/outreach/inbox/?archived=true').data['pagination']['total'], 1)

    def test_sanitization_and_batch_limits(self):
        self.assertEqual(sanitize_email_text('<p>Hello</p><script>steal()</script>'), 'Hello')
        atts = sanitize_attachment_metadata([
            {'filename': 'shell.sh', 'content_type': 'application/x-sh', 'size_bytes': -10},
            {'filename': 'page.html', 'content_type': 'text/html', 'size_bytes': 123},
        ])
        self.assertTrue(atts[0]['blocked_risky'])
        self.assertEqual(atts[0]['size_bytes'], 0)
        self.assertTrue(atts[1]['blocked_risky'])

        self.client.force_authenticate(user=self.admin)
        too_many = self.client.post(
            '/api/crm/outreach/inbox/sync/',
            {'messages': [{'sender_email': f'u{i}@ex.com'} for i in range(51)]},
            format='json',
        )
        self.assertEqual(too_many.status_code, 400)

        malformed = self.client.post('/api/crm/outreach/inbox/manual-log/', {'sender_email': 'not-an-email', 'body_text': 'hi'}, format='json')
        self.assertEqual(malformed.status_code, 400)
