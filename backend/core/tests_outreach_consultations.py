"""
Automated tests for Cal.com Consultation Integration:
- Honest not-configured status when env secrets absent.
- Signed webhook verification (HMAC-SHA256) rejects missing/bad signatures (401).
- Sandbox booking links to prospect + lead + client, creates follow-up CRMTask & meeting_booked notification.
- Duplicate webhook ignored safely (zero duplicate consultations).
- Out-of-order stale webhook ignored safely.
- Reschedule & Cancel transitions + timezone conversion to UTC.
- Attended / no_show / outcome manual updates.
- Private calendar fields protected by RBAC (401 unauth, 403 Delivery/Viewer).
"""

import hashlib
import hmac
import json
import os
from unittest import mock

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from .crm_permissions import CRM_GROUP_ADMIN, CRM_GROUP_DELIVERY, CRM_GROUP_SALES, CRM_GROUP_VIEWER
from .models import CRMClient, CRMLead, CRMNotification, CRMTask, Consultation, OutreachProspect


def _make_user(username, group_name):
    u = User.objects.create_user(username=username, email=f"{username}@brixellabs.test", password='pw-test-123', is_staff=True)
    g, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(g)
    return u


def _sign(body_bytes, secret):
    return hmac.new(secret.encode('utf-8'), body_bytes, hashlib.sha256).hexdigest()


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class CalcomConsultationsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('cal_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('cal_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('cal_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('cal_viewer', CRM_GROUP_VIEWER)
        self.prospect = OutreachProspect.objects.create(full_name='Zoya Khan', email='zoya@cal.example', owner=self.sales)
        self.lead = CRMLead.objects.create(id='lead-cal-1', name='Zoya Khan', email='zoya@cal.example', owner=self.sales)
        self.client_rec = CRMClient.objects.create(id='cli-cal-1', contact_name='Zoya Khan', company_name='CalCo', email='zoya@cal.example', owner=self.sales)

    def test_rbac_and_honest_status(self):
        self.assertEqual(self.client.get('/api/crm/outreach/consultations/').status_code, 401)
        for denied in (self.delivery, self.viewer):
            self.client.force_authenticate(user=denied)
            self.assertEqual(self.client.get('/api/crm/outreach/consultations/').status_code, 403)
        self.client.force_authenticate(user=self.sales)
        r = self.client.get('/api/crm/outreach/consultations/')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data['integration']['live_webhook_ready'])

    def test_signed_webhook_booking_duplicate_out_of_order_reschedule_cancel(self):
        secret = 'test-cal-secret-0000'
        booked_payload = {
            'triggerEvent': 'BOOKING_CREATED',
            'createdAt': '2027-01-10T10:00:00Z',
            'payload': {
                'uid': 'cal-uid-999',
                'title': 'AI Discovery Call',
                'startTime': '2027-01-15T15:00:00',  # Asia/Karachi UTC+5 -> 10:00 UTC
                'endTime': '2027-01-15T15:30:00',
                'attendees': [{'name': 'Zoya Khan', 'email': 'zoya@cal.example', 'timeZone': 'Asia/Karachi'}],
                'metadata': {'videoCallUrl': 'https://meet.example/private-room'},
            },
        }
        raw = json.dumps(booked_payload).encode('utf-8')

        with mock.patch.dict(os.environ, {'CALCOM_WEBHOOK_SECRET': secret}, clear=False):
            # Missing / invalid signature -> 401
            self.assertEqual(self.client.post('/api/webhooks/calcom/', data=raw, content_type='application/json').status_code, 401)
            self.assertEqual(self.client.post('/api/webhooks/calcom/', data=raw, content_type='application/json', HTTP_X_CAL_SIGNATURE_256='bad').status_code, 401)

            # Valid booking
            r1 = self.client.post('/api/webhooks/calcom/', data=raw, content_type='application/json', HTTP_X_CAL_SIGNATURE_256=_sign(raw, secret), HTTP_X_CAL_EVENT_ID='evt-1')
            self.assertEqual(r1.status_code, 200)
            self.assertFalse(r1.data['duplicate'])
            c = Consultation.objects.get(provider_booking_id='cal-uid-999')
            self.assertEqual(c.status, 'booked')
            self.assertEqual(c.start_at.hour, 10)  # Converted PKT -> UTC
            self.assertEqual(c.prospect_id, self.prospect.id)
            self.assertEqual(c.lead_id, self.lead.id)
            self.assertEqual(c.client_id, self.client_rec.id)
            self.assertIsNotNone(c.followup_task_id)
            self.assertTrue(CRMNotification.objects.filter(recipient=self.sales, event_type='meeting_booked').exists())

            # Duplicate event ignored
            r_dup = self.client.post('/api/webhooks/calcom/', data=raw, content_type='application/json', HTTP_X_CAL_SIGNATURE_256=_sign(raw, secret), HTTP_X_CAL_EVENT_ID='evt-1')
            self.assertTrue(r_dup.data['duplicate'])
            self.assertEqual(Consultation.objects.count(), 1)

            # Reschedule (newer timestamp)
            resch = {**booked_payload, 'triggerEvent': 'BOOKING_RESCHEDULED', 'createdAt': '2027-01-11T10:00:00Z'}
            raw_r = json.dumps(resch).encode('utf-8')
            self.client.post('/api/webhooks/calcom/', data=raw_r, content_type='application/json', HTTP_X_CAL_SIGNATURE_256=_sign(raw_r, secret), HTTP_X_CAL_EVENT_ID='evt-2')
            c.refresh_from_db()
            self.assertEqual(c.status, 'rescheduled')

            # Out-of-order older cancel event -> ignored!
            stale_cancel = {**booked_payload, 'triggerEvent': 'BOOKING_CANCELLED', 'createdAt': '2027-01-09T10:00:00Z'}
            raw_s = json.dumps(stale_cancel).encode('utf-8')
            rs = self.client.post('/api/webhooks/calcom/', data=raw_s, content_type='application/json', HTTP_X_CAL_SIGNATURE_256=_sign(raw_s, secret), HTTP_X_CAL_EVENT_ID='evt-stale')
            self.assertTrue(rs.data['ignored_out_of_order'])
            c.refresh_from_db()
            self.assertEqual(c.status, 'rescheduled')

            # Valid newer cancel
            real_cancel = {**booked_payload, 'triggerEvent': 'BOOKING_CANCELLED', 'createdAt': '2027-01-12T10:00:00Z'}
            raw_c = json.dumps(real_cancel).encode('utf-8')
            self.client.post('/api/webhooks/calcom/', data=raw_c, content_type='application/json', HTTP_X_CAL_SIGNATURE_256=_sign(raw_c, secret), HTTP_X_CAL_EVENT_ID='evt-3')
            c.refresh_from_db()
            self.assertEqual(c.status, 'cancelled')

            # Update outcome & attended status
            self.client.force_authenticate(user=self.sales)
            upd = self.client.patch(f'/api/crm/outreach/consultations/{c.id}/', {'status': 'attended', 'outcome': 'Scoped Phase 1 proposal'}, format='json')
            self.assertEqual(upd.status_code, 200)
            self.assertEqual(upd.data['outcome'], 'Scoped Phase 1 proposal')
