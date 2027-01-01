"""
Comprehensive automated tests for Outreach Global Settings, Safeguards, DNS Verification,
Webhook Health, Retention/Export Controls, and Audit History.
"""

from unittest import mock

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from rest_framework.test import APITestCase

from .crm_permissions import CRM_GROUP_ADMIN, CRM_GROUP_DELIVERY, CRM_GROUP_SALES, CRM_GROUP_VIEWER
from .models import AuditLog, OutreachAuditEvent, OutreachWebhookEvent
from .outreach_settings_service import SettingsValidationError, run_dns_auth_check


def _make_user(username, group_name):
    u = User.objects.create_user(
        username=username,
        email=f'{username}@brixellabs.test',
        password='pw-test-123',
        is_staff=True,
    )
    g, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(g)
    return u


class OutreachSettingsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('set_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('set_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('set_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('set_viewer', CRM_GROUP_VIEWER)

    def test_rbac_admin_only(self):
        for url, method in (
            ('/api/crm/outreach/settings/', 'get'),
            ('/api/crm/outreach/settings/', 'patch'),
            ('/api/crm/outreach/settings/check-dns/', 'post'),
            ('/api/crm/outreach/settings/audit/', 'get'),
        ):
            self.client.force_authenticate(user=None)
            self.assertEqual(getattr(self.client, method)(url).status_code, 401)
            for denied in (self.sales, self.delivery, self.viewer):
                self.client.force_authenticate(user=denied)
                self.assertEqual(getattr(self.client, method)(url).status_code, 403)

    def test_safe_defaults(self):
        self.client.force_authenticate(user=self.admin)
        r = self.client.get('/api/crm/outreach/settings/')
        self.assertEqual(r.status_code, 200)
        s = r.data['settings']
        self.assertTrue(r.data['credentials_masked'])
        self.assertFalse(s['tracking']['track_opens'])
        self.assertFalse(s['tracking']['track_clicks'])
        self.assertTrue(s['stop_defaults']['stop_on_reply'])
        self.assertTrue(s['campaign_approvals']['require_campaign_approval'])
        self.assertFalse(s['campaign_approvals']['allow_self_approval'])
        self.assertFalse(s['retention_export']['export_include_pii_emails'])
        self.assertEqual(s['rate_limits']['daily_send_cap'], 25)
        self.assertEqual(s['rate_limits']['per_minute_cap'], 5)
        for rec in ('spf', 'dkim', 'dmarc'):
            self.assertEqual(s['dns_verification'][rec]['status'], 'not_checked')
            self.assertFalse(s['dns_verification'][rec]['verified'])

    def test_validation_safeguards_and_secret_rejection(self):
        self.client.force_authenticate(user=self.admin)

        bad_payloads = [
            # Secret keys
            {'api_key': 're_live_123'},
            {'rate_limits': {'client_secret': 'nope'}},
            {'webhook_secret': 'whsec_123'},
            # Sending window / TZ
            {'sending_window': {'timezone': 'Mars/Olympus'}},
            {'sending_window': {'start_hour': 18, 'end_hour': 9}},
            {'sending_window': {'sending_days': []}},
            {'sending_window': {'sending_days': [7]}},
            # Bypassing hard rate caps
            {'rate_limits': {'daily_send_cap': 5000}},
            {'rate_limits': {'per_minute_cap': 100}},
            {'rate_limits': {'min_gap_seconds': 2}},
            {'rate_limits': {'max_retries': 20}},
            # Turning off locked anti-spam safeguards
            {'stop_defaults': {'stop_on_unsubscribe': False}},
            {'stop_defaults': {'stop_on_hard_bounce': False}},
            {'stop_defaults': {'stop_on_complaint': False}},
            {'suppression': {'auto_suppress_unsubscribe': False}},
            {'suppression': {'include_unsubscribe_header': False}},
            {'bounce_handling': {'hard_bounce_auto_block': False}},
            {'bounce_handling': {'complaint_auto_suppress': False}},
            {'retention_export': {'export_require_audit_log': False}},
            # Retention & export controls
            {'retention_export': {'retention_days_audit_logs': 30}},
            {'retention_export': {'retention_days_webhook_events': 3}},
            {'retention_export': {'export_allowed_roles': ['viewer']}},
            # Manual DNS verification spoofing blocked
            {'dns_verification': {'spf': {'status': 'verified', 'verified': True}}},
        ]
        for payload in bad_payloads:
            resp = self.client.patch('/api/crm/outreach/settings/', payload, format='json')
            self.assertEqual(resp.status_code, 400, f'Expected 400 for payload: {payload}')

    def test_valid_update_audits_and_export_role_enforcement(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.patch('/api/crm/outreach/settings/', {
            'sending_window': {'timezone': 'UTC', 'start_hour': 8, 'end_hour': 17, 'sending_days': [0, 1, 2, 3, 4]},
            'rate_limits': {'daily_send_cap': 40, 'per_minute_cap': 8, 'min_gap_seconds': 30},
            'retention_export': {'export_allowed_roles': ['admin']},
        }, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['settings']['sending_window']['timezone'], 'UTC')
        self.assertEqual(resp.data['settings']['rate_limits']['daily_send_cap'], 40)
        self.assertTrue(OutreachAuditEvent.objects.filter(action='settings_updated').exists())
        self.assertTrue(AuditLog.objects.filter(action='Outreach Settings Updated').exists())

        # Audit endpoint returns recorded change
        aud = self.client.get('/api/crm/outreach/settings/audit/')
        self.assertEqual(aud.status_code, 200)
        self.assertGreaterEqual(len(aud.data['results']), 1)

        # Restricting export_allowed_roles to ['admin'] immediately blocks Sales from CSV export!
        self.client.force_authenticate(user=self.sales)
        self.assertEqual(self.client.get('/api/crm/outreach/reports/export/').status_code, 403)
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.get('/api/crm/outreach/reports/export/').status_code, 200)

    def test_dns_verification_truthful_with_mocked_resolver(self):
        # 1. Valid records -> verified=True
        def valid_resolver(host):
            if host == 'mail.brixellabs.com':
                return ['v=spf1 include:_spf.resend.com ~all'], None
            if host == 'resend._domainkey.mail.brixellabs.com':
                return ['v=DKIM1; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8A'], None
            if host == '_dmarc.mail.brixellabs.com':
                return ['v=DMARC1; p=quarantine; rua=mailto:dmarc@brixellabs.com'], None
            return [], None

        res = run_dns_auth_check('mail.brixellabs.com', dkim_selector='resend', actor='set_admin', dns_resolver=valid_resolver)
        self.assertTrue(res['spf']['verified'])
        self.assertTrue(res['dkim']['verified'])
        self.assertTrue(res['dmarc']['verified'])
        self.assertTrue(OutreachAuditEvent.objects.filter(action='dns_auth_checked').exists())

        # 2. Bad SPF (+all), revoked DKIM (empty p=), missing DMARC -> verified=False
        def bad_resolver(host):
            if host == 'bad.example.com':
                return ['v=spf1 +all'], None
            if host == 'default._domainkey.bad.example.com':
                return ['v=DKIM1; p='], None
            return [], None

        bad = run_dns_auth_check('bad.example.com', dns_resolver=bad_resolver)
        self.assertEqual(bad['spf']['status'], 'invalid')
        self.assertFalse(bad['spf']['verified'])
        self.assertEqual(bad['dkim']['status'], 'invalid')
        self.assertFalse(bad['dkim']['verified'])
        self.assertEqual(bad['dmarc']['status'], 'missing')
        self.assertFalse(bad['dmarc']['verified'])

        # 3. Lookup failure / unavailable -> NEVER fakes verified!
        def fail_resolver(_host):
            return [], 'lookup_failed'

        failed = run_dns_auth_check('timeout.example.com', dns_resolver=fail_resolver)
        self.assertEqual(failed['spf']['status'], 'lookup_failed')
        self.assertFalse(failed['spf']['verified'])

        # 4. Invalid domain / selector rejected
        with self.assertRaises(SettingsValidationError):
            run_dns_auth_check('not a domain', dns_resolver=valid_resolver)
        with self.assertRaises(SettingsValidationError):
            run_dns_auth_check('mail.brixellabs.com', dkim_selector='bad selector!', dns_resolver=valid_resolver)

    def test_dns_check_api_endpoint_mocked(self):
        self.client.force_authenticate(user=self.admin)
        with mock.patch('core.outreach_settings_service._default_dns_txt_resolver', return_value=([], 'lookup_failed')):
            r = self.client.post('/api/crm/outreach/settings/check-dns/', {'domain': 'mail.brixellabs.com'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data['dns_verification']['spf']['verified'])
        self.assertEqual(r.data['dns_verification']['spf']['status'], 'lookup_failed')
        self.assertTrue(AuditLog.objects.filter(action='Outreach DNS Auth Checked').exists())

    def test_webhook_health_summary(self):
        OutreachWebhookEvent.objects.create(provider='cal.com', event_id='wh-1', event_type='BOOKING_CREATED', signature_verified=True, processing_status='processed')
        OutreachWebhookEvent.objects.create(provider='cal.com', event_id='wh-2', event_type='BOOKING_CREATED', signature_verified=True, processing_status='ignored_duplicate')
        OutreachWebhookEvent.objects.create(provider='resend', event_id='wh-3', event_type='email.bounced', signature_verified=False, processing_status='rejected_signature', error_message='Bad HMAC')

        self.client.force_authenticate(user=self.admin)
        r = self.client.get('/api/crm/outreach/settings/')
        self.assertEqual(r.status_code, 200)
        wh = r.data['webhook_health']
        self.assertTrue(wh['credentials_masked'])
        by_prov = {p['provider']: p for p in wh['providers']}
        self.assertEqual(by_prov['cal.com']['status'], 'healthy')
        self.assertEqual(by_prov['cal.com']['processed'], 1)
        self.assertEqual(by_prov['cal.com']['ignored_duplicate'], 1)
        self.assertEqual(by_prov['resend']['status'], 'degraded')
        self.assertEqual(by_prov['resend']['rejected_signature'], 1)
        self.assertEqual(len(wh['recent_failures']), 1)

