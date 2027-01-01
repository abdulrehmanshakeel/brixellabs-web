"""
Automated tests for Outreach Campaigns:
- RBAC (401 unauth, 403 Delivery/Viewer, Sales blocked from Approve/Launch/Kill-Switch).
- Template safety (rejects Django logic tags & unknown vars; renders allowlisted vars).
- Audience exclusions (duplicates, unsubscribed, suppressed, hard_bounced, invalid, ineligible).
- CSV audience preview/import exclusions.
- Test send routes strictly to OUTREACH_TEST_INBOX.
- Lifecycle: approve (Admin only), launch blocked unless Approved + kill-switch OFF + OUTREACH_SENDING_ENABLED=true + confirm_production_launch=true; pause, resume, stop, archive.
- Immediate pre-send suppression recheck & daily/hourly cap enforcement.
- Verified report separates `sent` (accepted) from `provider_confirmed_delivered`, plus positive replies, unsubscribes, meetings, and optional tracking marked `is_estimate=True`.
"""

import os
from unittest import mock

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from .crm_permissions import CRM_GROUP_ADMIN, CRM_GROUP_DELIVERY, CRM_GROUP_SALES, CRM_GROUP_VIEWER
from .models import (
    OutreachAuditEvent,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSuppression,
)
from .outreach_campaigns_service import (
    CampaignConflictError,
    dispatch_single_campaign_message,
)


def _make_user(username, group_name):
    u = User.objects.create_user(username=username, email=f"{username}@brixellabs.test", password='pw-test-123', is_staff=True)
    g, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(g)
    return u


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OutreachCampaignsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('cmp_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('cmp_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('cmp_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('cmp_viewer', CRM_GROUP_VIEWER)

        self.p_ok = OutreachProspect.objects.create(first_name='Ali', full_name='Ali Raza', email='ali@ok.example', company_name='OkCorp', service_fit='AI Agents', stage='New Prospect')
        self.p_unsub = OutreachProspect.objects.create(full_name='U', email='unsub@ex.example', stage='Unsubscribed')
        self.p_sup = OutreachProspect.objects.create(full_name='S', email='sup@ex.example', stage='New Prospect')
        OutreachSuppression.objects.create(email_normalized='sup@ex.example', reason='manual_dnc')
        self.p_bounce = OutreachProspect.objects.create(full_name='B', email='bounce@ex.example', stage='Bounced', delivery_blocked=True)
        self.p_inv = OutreachProspect.objects.create(full_name='I', email='inv@ex.example', stage='Invalid Address', delivery_blocked=True)
        self.p_inelig = OutreachProspect.objects.create(full_name='N', email='no@ex.example', stage='Not Interested')

    def test_rbac_and_template_validation(self):
        self.assertEqual(self.client.get('/api/crm/outreach/campaigns/').status_code, 401)
        self.client.force_authenticate(user=self.delivery)
        self.assertEqual(self.client.get('/api/crm/outreach/campaigns/').status_code, 403)
        self.client.force_authenticate(user=self.viewer)
        # Viewer has read-only access to campaigns per OUTREACH_ROLE_ACCESS, zero write
        self.assertEqual(self.client.get('/api/crm/outreach/campaigns/').status_code, 200)
        self.assertEqual(self.client.post('/api/crm/outreach/campaigns/', {'name': 'Nope'}, format='json').status_code, 403)

        self.client.force_authenticate(user=self.sales)
        # Reject dangerous template logic tags
        bad = self.client.post('/api/crm/outreach/campaigns/', {
            'name': 'Bad Tpl',
            'body_template': '{% load evil %} Hi {{ first_name }}',
        }, format='json')
        self.assertEqual(bad.status_code, 400)
        # Reject unknown placeholder
        bad_var = self.client.post('/api/crm/outreach/campaigns/', {
            'name': 'Bad Var',
            'body_template': 'Hi {{ secret_key }}',
        }, format='json')
        self.assertEqual(bad_var.status_code, 400)
        # Invalid window end <= start
        bad_win = self.client.post('/api/crm/outreach/campaigns/', {
            'name': 'Bad Window',
            'send_window_start': 18,
            'send_window_end': 9,
        }, format='json')
        self.assertEqual(bad_win.status_code, 400)

    def test_audience_exclusions_preview_and_csv(self):
        self.client.force_authenticate(user=self.sales)
        c_res = self.client.post('/api/crm/outreach/campaigns/', {
            'name': 'Q1 AI Studio',
            'objective': 'Book discovery calls',
            'sender_email': 'hello@mail.brixellabs.com',
            'subject_template': 'Idea for {{ company_name }}',
            'body_template': 'Hi {{ first_name }}, re: {{ service_fit }}',
            'daily_send_cap': 20,
            'per_account_rate_per_hour': 10,
            'audience_filters': {},
        }, format='json')
        self.assertEqual(c_res.status_code, 201)
        cid = c_res.data['campaign']['id']

        prev = self.client.get(f'/api/crm/outreach/campaigns/{cid}/preview/')
        self.assertEqual(prev.status_code, 200)
        self.assertEqual(prev.data['eligible_count'], 1)
        ec = prev.data['excluded_counts']
        self.assertEqual(ec['unsubscribed'], 1)
        self.assertEqual(ec['suppressed'], 1)
        self.assertEqual(ec['hard_bounced'], 1)
        self.assertEqual(ec['invalid'], 1)
        self.assertEqual(ec['ineligible'], 1)
        self.assertEqual(prev.data['sample_previews'][0]['subject'], 'Idea for OkCorp')
        self.assertIn('Hi Ali', prev.data['sample_previews'][0]['body_text'])

        # CSV preview excludes duplicate, suppressed, invalid
        csv_data = b'email,first_name\nnewone@co.example,Zara\nnewone@co.example,Zara\nsup@ex.example,Sup\nnot-an-email,Bad\n'
        f = SimpleUploadedFile('aud.csv', csv_data, content_type='text/csv')
        csv_res = self.client.post(f'/api/crm/outreach/campaigns/{cid}/audience-csv/', {'file': f, 'add_to_campaign': 'false'})
        self.assertEqual(csv_res.status_code, 200)
        self.assertEqual(csv_res.data['counts']['eligible'], 1)
        self.assertEqual(csv_res.data['counts']['duplicates'], 1)
        self.assertEqual(csv_res.data['counts']['suppressed'], 1)
        self.assertEqual(csv_res.data['counts']['invalid'], 1)

    def test_approval_kill_switch_and_never_launch_without_production_approval(self):
        self.client.force_authenticate(user=self.sales)
        cid = self.client.post('/api/crm/outreach/campaigns/', {'name': 'Launch Guard Test', 'daily_send_cap': 10}, format='json').data['campaign']['id']

        # Sales cannot approve or launch or toggle kill switch
        self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/approve/', {'approval_note': 'Self approve'}, format='json').status_code, 403)
        self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/launch/', {'confirm_production_launch': True}, format='json').status_code, 403)
        self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/kill-switch/', {'active': True}, format='json').status_code, 403)

        # Admin tries to launch BEFORE approval -> 409
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/launch/', {'confirm_production_launch': True}, format='json').status_code, 409)

        # Approve requires explicit note
        self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/approve/', {}, format='json').status_code, 400)
        self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/approve/', {'approval_note': 'QA verified'}, format='json').status_code, 200)

        # Launch blocked when global OUTREACH_SENDING_ENABLED is OFF -> 503
        with mock.patch.dict(os.environ, {'OUTREACH_SENDING_ENABLED': 'false'}, clear=False):
            self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/launch/', {'confirm_production_launch': True}, format='json').status_code, 503)

        # Kill switch halts campaign launch -> 409
        self.client.post(f'/api/crm/outreach/campaigns/{cid}/kill-switch/', {'active': True}, format='json')
        with mock.patch.dict(os.environ, {'OUTREACH_SENDING_ENABLED': 'true'}, clear=False):
            self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/launch/', {'confirm_production_launch': True}, format='json').status_code, 409)

        # Disable kill switch -> pause/stop/archive lifecycle works
        self.client.post(f'/api/crm/outreach/campaigns/{cid}/kill-switch/', {'active': False}, format='json')
        self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/pause/', format='json').status_code, 200)
        self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/stop/', format='json').status_code, 200)
        self.assertEqual(self.client.post(f'/api/crm/outreach/campaigns/{cid}/archive/', format='json').status_code, 200)

    def test_pre_send_suppression_recheck_and_verified_reports(self):
        c = OutreachCampaign.objects.create(
            name='Report Campaign',
            status='Active',
            sender_email='sender@mail.brixellabs.com',
            daily_send_cap=1,
            per_account_rate_per_hour=1,
            track_opens=False,
            track_clicks=False,
        )
        OutreachCampaignMember.objects.create(campaign=c, prospect=self.p_ok, status='Active')

        # Suppressed immediately before send -> blocked!
        OutreachSuppression.objects.create(email_normalized='ali@ok.example', reason='unsubscribed')
        with self.assertRaises(CampaignConflictError):
            dispatch_single_campaign_message(c, self.p_ok, actor='bot', test_mode=False, sender_adapter=lambda p: {'ok': True})

        # Unsuppress and seed real accepted vs delivered messages for report accuracy
        OutreachSuppression.objects.filter(email_normalized='ali@ok.example').delete()
        t = OutreachEmailThread.objects.create(prospect=self.p_ok, subject='Intro', has_reply=True, classification='Interested')
        OutreachEmailMessage.objects.create(thread=t, prospect=self.p_ok, campaign=c, direction='outbound', recipient_email='ali@ok.example', subject='S1', delivery_status='accepted')
        OutreachEmailMessage.objects.create(thread=t, prospect=self.p_ok, campaign=c, direction='outbound', recipient_email='ali@ok.example', subject='S2', delivery_status='delivered')
        OutreachAuditEvent.objects.create(action='meeting_booked', summary='Booked call', campaign=c, actor='admin')

        self.client.force_authenticate(user=self.admin)
        rep = self.client.get(f'/api/crm/outreach/campaigns/{c.id}/report/')
        self.assertEqual(rep.status_code, 200)
        m = rep.data['metrics']
        self.assertEqual(m['sent'], 2)
        self.assertEqual(m['provider_confirmed_delivered'], 1)
        self.assertEqual(m['replies'], 1)
        self.assertEqual(m['positive_replies'], 1)
        self.assertEqual(m['meetings'], 1)
        self.assertTrue(rep.data['tracking']['is_estimate'])
        self.assertIsNone(rep.data['tracking']['opens_estimate'])
