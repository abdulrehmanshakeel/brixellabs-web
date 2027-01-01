"""
Regression tests for Security, Reliability & Privacy Audit fixes:
- Send-time campaign kill-switch & paused/stopped/archived enforcement in send_outbox_message().
- Cal.com webhook strips non-http(s) meeting_url schemes (prevents stored javascript:/data: XSS).
- GDPR DataDeletionRequestView anonymizes OutreachProspect PII, blocks delivery, creates
  gdpr_erasure OutreachSuppression, and uses privacy_request throttle scope.
- UnsubscribeView uses privacy_request throttle scope.
"""

import hashlib
import hmac
import json
import os
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import (
    Consultation,
    OutreachCampaign,
    OutreachEmailMessage,
    OutreachProspect,
    OutreachSuppression,
)
from .outreach_outbox_service import OutboxConflictError, create_draft_message, send_outbox_message
from .views import DataDeletionRequestView, UnsubscribeView


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OutreachSecurityAuditRegressionTests(APITestCase):
    def setUp(self):
        cache.clear()

    def test_outbox_blocks_send_when_campaign_kill_switch_or_paused(self):
        p = OutreachProspect.objects.create(full_name='Kill Test', email='kill@sec.example', stage='New Prospect')
        camp = OutreachCampaign.objects.create(name='Kill Camp', status='Active', kill_switch_active=True)
        draft, _ = create_draft_message({
            'recipient_email': 'kill@sec.example',
            'sender_email': 'ops@brixellabs.test',
            'subject': 'Queued msg',
            'body_text': 'Should never send',
            'prospect_id': p.id,
            'campaign_id': camp.id,
        }, actor='sec_tester')

        adapter_called = {'n': 0}
        def _fake_adapter(_payload):
            adapter_called['n'] += 1
            return {'ok': True, 'provider': 'mock'}

        with self.assertRaises(OutboxConflictError):
            send_outbox_message(draft.id, actor='sec_tester', confirm_real_send=True, sender_adapter=_fake_adapter)

        self.assertEqual(adapter_called['n'], 0)
        draft.refresh_from_db()
        self.assertEqual(draft.delivery_status, 'suppressed')
        self.assertIn('kill switch', draft.status_evidence.lower())

        # Also block when campaign is Paused (even with kill_switch_active=False)
        camp.kill_switch_active = False
        camp.status = 'Paused'
        camp.save()
        draft2, _ = create_draft_message({
            'recipient_email': 'kill@sec.example',
            'sender_email': 'ops@brixellabs.test',
            'subject': 'Queued msg 2',
            'body_text': 'Should never send',
            'prospect_id': p.id,
            'campaign_id': camp.id,
        }, actor='sec_tester')
        with self.assertRaises(OutboxConflictError):
            send_outbox_message(draft2.id, actor='sec_tester', confirm_real_send=True, sender_adapter=_fake_adapter)
        self.assertEqual(adapter_called['n'], 0)
        draft2.refresh_from_db()
        self.assertEqual(draft2.delivery_status, 'suppressed')

    def test_calcom_webhook_sanitizes_javascript_meeting_url(self):
        secret = 'sec-cal-secret-test'
        for bad_url, expected in (
            ('javascript:alert(1)', ''),
            ('data:text/html,<script>alert(1)</script>', ''),
            ('https://meet.example.com/room-123', 'https://meet.example.com/room-123'),
        ):
            payload = {
                'triggerEvent': 'BOOKING_CREATED',
                'createdAt': timezone.now().isoformat(),
                'payload': {
                    'uid': f'cal-sec-{abs(hash(bad_url))}',
                    'title': 'Security Call',
                    'startTime': (timezone.now() + timedelta(days=1)).isoformat(),
                    'endTime': (timezone.now() + timedelta(days=1, minutes=30)).isoformat(),
                    'attendees': [{'name': 'Guest', 'email': 'guest@sec.example', 'timeZone': 'UTC'}],
                    'metadata': {'videoCallUrl': bad_url},
                },
            }
            raw = json.dumps(payload).encode('utf-8')
            sig = hmac.new(secret.encode('utf-8'), raw, hashlib.sha256).hexdigest()
            with mock.patch.dict(os.environ, {'CALCOM_WEBHOOK_SECRET': secret}, clear=False):
                r = self.client.post(
                    '/api/webhooks/calcom/',
                    data=raw,
                    content_type='application/json',
                    HTTP_X_CAL_SIGNATURE_256=sig,
                    HTTP_X_CAL_EVENT_ID=f'evt-sec-{abs(hash(bad_url))}',
                )
            self.assertEqual(r.status_code, 200)
            c = Consultation.objects.get(pk=r.data['consultation_id'])
            self.assertEqual(c.meeting_url, expected)

    def test_gdpr_erasure_anonymizes_outreach_prospect_and_suppresses(self):
        p = OutreachProspect.objects.create(
            first_name='Tariq',
            last_name='Secret',
            full_name='Tariq Secret',
            role_title='CTO',
            phone='+923001234567',
            linkedin_url='https://linkedin.com/in/tariq-secret',
            notes='Private prospect note',
            email='erase@sec.example',
            stage='New Prospect',
        )
        r = self.client.post('/api/privacy/data-deletion/', {'email': 'erase@sec.example'}, format='json')
        self.assertEqual(r.status_code, 200)

        p.refresh_from_db()
        self.assertEqual(p.first_name, '')
        self.assertEqual(p.last_name, '')
        self.assertEqual(p.phone, '')
        self.assertEqual(p.linkedin_url, '')
        self.assertEqual(p.notes, '')
        self.assertIn('Redacted', p.full_name)
        self.assertTrue(p.delivery_blocked)
        self.assertTrue(p.is_archived)
        self.assertEqual(p.stage, 'Unsubscribed')
        self.assertTrue(OutreachSuppression.objects.filter(email_normalized='erase@sec.example', reason='gdpr_erasure', is_active=True).exists())

    def test_privacy_endpoints_have_throttle_scope(self):
        self.assertEqual(DataDeletionRequestView.throttle_scope, 'privacy_request')
        self.assertEqual(UnsubscribeView.throttle_scope, 'privacy_request')

