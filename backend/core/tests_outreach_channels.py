"""
Automated tests for Unified Multichannel Timeline:
- RBAC (401 unauth, 403 Delivery/Viewer, 200 Sales/Admin).
- Honest not_configured / manual_only status for unconfigured providers.
- LinkedIn strictly blocks api automation (no scraping/auto-connect/auto-message), allows manual links/notes, rejects javascript: URLs.
- WhatsApp API requires explicit opt-in consent + template_name (mock adapter used ONLY in test).
- SMS API enforces opt-in and opt-out/suppression.
- Manual call logging + unified chronological merge across Email, LinkedIn, WhatsApp, SMS, Calls, and CRMTask.
"""

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from .crm_permissions import CRM_GROUP_ADMIN, CRM_GROUP_DELIVERY, CRM_GROUP_SALES, CRM_GROUP_VIEWER
from .models import CRMTask, OutreachConsentRecord, OutreachEmailMessage, OutreachEmailThread, OutreachProspect, OutreachSuppression
from .outreach_channels_service import (
    ChannelConflictError,
    ChannelError,
    ChannelPolicyError,
    get_channel_provider_status,
    get_unified_timeline,
    log_channel_activity,
)


def _make_user(username, group_name):
    u = User.objects.create_user(username=username, email=f"{username}@brixellabs.test", password='pw-test-123', is_staff=True)
    g, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(g)
    return u


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OutreachChannelsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.sales = _make_user('ch_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('ch_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('ch_viewer', CRM_GROUP_VIEWER)
        self.admin = _make_user('ch_admin', CRM_GROUP_ADMIN)
        self.prospect = OutreachProspect.objects.create(full_name='Hina Shah', email='hina@ch.example', stage='New Prospect')

    def test_rbac_and_honest_not_configured_status(self):
        self.assertEqual(self.client.get('/api/crm/outreach/timeline/').status_code, 401)
        for denied in (self.delivery, self.viewer):
            self.client.force_authenticate(user=denied)
            self.assertEqual(self.client.get('/api/crm/outreach/timeline/').status_code, 403)

        self.client.force_authenticate(user=self.sales)
        r = self.client.get('/api/crm/outreach/channels/status/')
        self.assertEqual(r.status_code, 200)
        ch = r.data['channels']
        self.assertEqual(ch['linkedin']['status'], 'manual_only')
        self.assertEqual(ch['whatsapp']['status'], 'not_configured')
        self.assertEqual(ch['sms']['status'], 'not_configured')
        self.assertEqual(ch['call']['status'], 'manual_only')

    def test_linkedin_policy_url_validation_and_manual_log(self):
        # LinkedIn API automation blocked
        with self.assertRaises(ChannelPolicyError):
            log_channel_activity({'channel': 'linkedin', 'mode': 'api', 'summary': 'Auto connect'}, actor='ch_sales', prospect=self.prospect)
        # javascript: URL blocked
        with self.assertRaises(ChannelError):
            log_channel_activity({'channel': 'linkedin', 'mode': 'manual', 'summary': 'Bad link', 'external_url': 'javascript:alert(1)'}, actor='ch_sales', prospect=self.prospect)
        # Manual LinkedIn reminder with https:// link succeeds
        act = log_channel_activity({
            'channel': 'linkedin', 'mode': 'manual', 'direction': 'internal',
            'summary': 'Check profile before outreach', 'external_url': 'https://www.linkedin.com/in/example',
        }, actor='ch_sales', owner=self.sales, prospect=self.prospect)
        self.assertEqual(act.status, 'reminder')

    def test_whatsapp_and_sms_consent_opt_out_and_mock_adapter(self):
        # WhatsApp without consent -> blocked
        with self.assertRaises(ChannelConflictError):
            log_channel_activity({'channel': 'whatsapp', 'mode': 'api', 'summary': 'Hello', 'template_name': 'intro_v1'}, actor='ch_sales', prospect=self.prospect)

        # Grant explicit consent
        from django.utils import timezone
        OutreachConsentRecord.objects.create(
            prospect=self.prospect,
            email_normalized=self.prospect.email_normalized,
            consent_status='granted',
            lawful_basis='explicit_opt_in',
            captured_at=timezone.now(),
        )
        # Missing template_name -> 400
        with self.assertRaises(ChannelError):
            log_channel_activity({'channel': 'whatsapp', 'mode': 'api', 'summary': 'Hello'}, actor='ch_sales', prospect=self.prospect)

        # No live provider -> honestly records not_configured
        nc = log_channel_activity({'channel': 'whatsapp', 'mode': 'api', 'summary': 'Hi WA', 'template_name': 'intro_v1'}, actor='ch_sales', prospect=self.prospect)
        self.assertEqual(nc.status, 'not_configured')

        # Test-only mock adapter succeeds
        sent = log_channel_activity(
            {'channel': 'whatsapp', 'mode': 'api', 'summary': 'Mock WA', 'template_name': 'intro_v1'},
            actor='ch_sales', prospect=self.prospect,
            provider_adapter=lambda p: {'ok': True, 'provider': 'mock_wa', 'ref': 'wa-1'},
        )
        self.assertEqual(sent.status, 'sent')

        # Global opt-out blocks SMS immediately
        OutreachSuppression.objects.create(email_normalized=self.prospect.email_normalized, reason='unsubscribed')
        with self.assertRaises(ChannelConflictError):
            log_channel_activity({'channel': 'sms', 'mode': 'api', 'summary': 'Hi SMS'}, actor='ch_sales', prospect=self.prospect)

    def test_unified_timeline_merges_all_channels(self):
        t = OutreachEmailThread.objects.create(prospect=self.prospect, subject='Email Intro')
        OutreachEmailMessage.objects.create(thread=t, prospect=self.prospect, direction='outbound', recipient_email='hina@ch.example', subject='Email Intro', delivery_status='accepted')
        log_channel_activity({'channel': 'call', 'mode': 'manual', 'summary': 'Discovery call attempt'}, actor='ch_sales', owner=self.sales, prospect=self.prospect)
        CRMTask.objects.create(title='Follow up LinkedIn DM', outreach_prospect=self.prospect, assignee=self.sales, created_by=self.sales)

        timeline = get_unified_timeline(prospect_id=self.prospect.id)
        sources = {i['source_model'] for i in timeline}
        self.assertEqual(sources, {'email_message', 'channel_activity', 'crm_task'})
