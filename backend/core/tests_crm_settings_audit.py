"""
Comprehensive tests for CRM Activity Logs (append-only, masked, filterable) & CRM Settings:
- Audit logs generated, filterable by category/actor/search/date (Asia/Karachi)
- Sensitive credentials (Bearer tokens, passwords, DB URLs, card numbers) redacted in output
- Strictly immutable: POST/PATCH/DELETE return 405; model .delete() raises PermissionError
- CRM Settings preserves legacy SiteSetting keys
- Validation blocks bad hex colors, non-cal.com URLs, javascript: URLs, invalid emails/timezones, non-bool notifications
- Secret/password/API key fields strictly rejected (400) from DB storage
- Masked integration status NEVER reveals env secret values
- Security posture sanity assertions (HttpOnly cookies, X-Frame-Options, CORS allowlist, log redaction filter)
- Strict RBAC: Admin only (sales, delivery, viewer, non-staff, anonymous blocked)

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.models import AuditLog, SiteSetting


class CRMSettingsAndAuditLogsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(username='sa_ns', email='ns@ex.test', password='Pw!1234567890', is_staff=False)
        self.admin_user = User.objects.create_user(username='sa_admin', email='ad@ex.test', password='Pw!1234567890', is_staff=True)
        self.admin_user.groups.add(admin_grp)
        self.sales_user = User.objects.create_user(username='sa_sales', email='sl@ex.test', password='Pw!1234567890', is_staff=True)
        self.sales_user.groups.add(sales_grp)
        self.delivery_user = User.objects.create_user(username='sa_deliv', email='dl@ex.test', password='Pw!1234567890', is_staff=True)
        self.delivery_user.groups.add(delivery_grp)
        self.viewer_user = User.objects.create_user(username='sa_viewer', email='vw@ex.test', password='Pw!1234567890', is_staff=True)
        self.viewer_user.groups.add(viewer_grp)

    def test_audit_logs_filters_redaction_and_immutability(self):
        l1 = AuditLog.objects.create(
            action='CRM Invoice Created',
            details='Bearer eyJhbGciOiJIUzI1NiJ9.supersecret.token password="mysecretpassword" card 4111-1111-1111-1111',
            user='sa_admin',
        )
        AuditLog.objects.create(action='CRM Lead Stage Changed', details='New -> Won', user='sa_sales')

        # Model-level immutability
        with self.assertRaises(PermissionError):
            l1.delete()

        self.client.force_authenticate(user=self.admin_user)
        # Write methods blocked (405 Method Not Allowed)
        self.assertEqual(self.client.post('/api/crm/audit-logs/', {'action': 'x'}, format='json').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.delete('/api/crm/audit-logs/').status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

        # Redaction masks tokens, passwords, and cards in API output
        inv_logs = self.client.get('/api/crm/audit-logs/?category=invoices&actor=sa_admin')
        self.assertEqual(inv_logs.status_code, status.HTTP_200_OK)
        self.assertTrue(inv_logs.data['append_only'])
        self.assertEqual(inv_logs.data['count'], 1)
        details = inv_logs.data['results'][0]['details']
        self.assertNotIn('supersecret', details)
        self.assertNotIn('mysecretpassword', details)
        self.assertNotIn('4111-1111-1111-1111', details)
        self.assertIn('[REDACTED', details)

        # Category filter matches Leads only
        lead_logs = self.client.get('/api/crm/audit-logs/?category=leads')
        self.assertEqual(lead_logs.data['count'], 1)
        self.assertEqual(lead_logs.data['results'][0]['user'], 'sa_sales')

    def test_qa_regressions_unquoted_secrets_api_keys_url_ctrl_and_date_order(self):
        """Regression tests for QA-discovered security & validation defects."""
        AuditLog.objects.create(
            action='CRM Email Failed',
            details='password=unquoted_pw123 key=re_abcd1234567890 other=xkeysib-1234567890abcd',
            user='sa_admin',
        )
        self.client.force_authenticate(user=self.admin_user)

        # Unquoted passwords & Resend/Brevo keys must be redacted
        resp = self.client.get('/api/crm/audit-logs/?category=emails')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        det = resp.data['results'][0]['details']
        self.assertNotIn('unquoted_pw123', det)
        self.assertNotIn('re_abcd1234567890', det)
        self.assertNotIn('xkeysib-1234567890abcd', det)
        self.assertIn('[REDACTED_API_KEY]', det)

        # Inverted date range on audit logs must return 400
        bad_range = self.client.get('/api/crm/audit-logs/?date_from=2026-12-30&date_to=2026-12-01')
        self.assertEqual(bad_range.status_code, status.HTTP_400_BAD_REQUEST)

        # Variant secret key names & control chars in URLs must be rejected
        for bad, label in (
            ({'company': {'smtp_password_backup': 'abc'}}, 'variant secret key'),
            ({'company': {'auth_token': 'xyz'}}, 'auth_token key'),
            ({'branding': {'logo_url': '/logo.webp\r\nHeader: inject'}}, 'CRLF in logo_url'),
        ):
            r = self.client.patch('/api/crm/settings/', bad, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}')

    def test_settings_validation_secret_rejection_masking_and_legacy_preservation(self):
        # Legacy public setting MUST remain untouched
        SiteSetting.objects.create(key='company_public_meta', value={'name': 'Legacy'})

        self.client.force_authenticate(user=self.admin_user)
        with override_settings(RESEND_API_KEY='re_ULTRA_SECRET_DO_NOT_LEAK'):
            g = self.client.get('/api/crm/settings/')
        self.assertEqual(g.status_code, status.HTTP_200_OK)
        self.assertNotIn('re_ULTRA_SECRET_DO_NOT_LEAK', str(g.data))
        self.assertTrue(g.data['integrations']['email_provider']['configured'])
        self.assertTrue(g.data['integrations']['email_provider']['credentials_masked'])

        # Reject invalid values & secret storage attempts
        for bad, label in (
            ({'branding': {'primary_color': 'not-hex'}}, 'bad hex'),
            ({'branding': {'logo_url': 'javascript:alert(1)'}}, 'javascript logo url'),
            ({'calcom': {'booking_url': 'https://evil.com/book'}}, 'non-cal.com url'),
            ({'company': {'email': 'bad-email'}}, 'bad email'),
            ({'company': {'timezone': 'Mars/Olympus'}}, 'bad tz'),
            ({'notifications': {'new_inquiry': 'yes'}}, 'non-bool notification'),
            ({'company': {'api_key': 'secret123'}}, 'secret key in db'),
            ({'calcom': {'webhook_secret': 'whsec_123'}}, 'webhook secret in db'),
        ):
            r = self.client.patch('/api/crm/settings/', bad, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}')

        # Valid update persists, creates AuditLog, preserves legacy setting key
        ok = self.client.patch('/api/crm/settings/', {
            'company': {'name': 'BrixelLabs Studio', 'timezone': 'Asia/Karachi'},
            'branding': {'accent_color': '#2dd8c9'},
            'calcom': {'booking_url': 'https://cal.com/brixellabs-mqdv2z', 'default_event_slug': 'intro-call'},
            'notifications': {'overdue_invoice': False},
        }, format='json')
        self.assertEqual(ok.status_code, status.HTTP_200_OK)
        self.assertEqual(ok.data['config']['company']['name'], 'BrixelLabs Studio')
        self.assertEqual(ok.data['config']['branding']['accent_color'], '#2DD8C9')
        self.assertFalse(ok.data['config']['notifications']['overdue_invoice'])
        self.assertTrue(SiteSetting.objects.filter(pk='company_public_meta').exists())
        self.assertTrue(AuditLog.objects.filter(action='CRM Settings Updated', user=self.admin_user.username).exists())

    def test_security_posture_and_admin_only_rbac(self):
        # Security hardening checks (must never be weakened)
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertTrue(settings.CSRF_COOKIE_HTTPONLY)
        self.assertEqual(settings.X_FRAME_OPTIONS, 'DENY')
        self.assertFalse(settings.CORS_ALLOW_ALL_ORIGINS)
        self.assertIn('mask_sensitive_data', settings.LOGGING.get('filters', {}))

        # RBAC: strictly admin only
        for user in (None, self.non_staff, self.sales_user, self.delivery_user, self.viewer_user):
            self.client.force_authenticate(user=user)
            expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
            for method, url in (
                ('get', '/api/crm/audit-logs/'),
                ('get', '/api/crm/settings/'),
                ('patch', '/api/crm/settings/'),
            ):
                r = getattr(self.client, method)(url, {}, format='json')
                self.assertIn(r.status_code, expected, f'{user} got {r.status_code} on {method.upper()} {url}')
