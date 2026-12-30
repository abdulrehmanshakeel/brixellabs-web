"""
Comprehensive tests for the Messages & Inquiries module:
- Public submission, anti-spam honeypot, sanitization, privilege-escalation guard
- List, detail, search, filters, sorting (with allowlist), pagination
- Read/unread, archive/unarchive, safe soft-delete & restore
- WhatsApp phone normalization
- Honest email status, unconfigured 503 guard, configured real send & failure handling
- Convert to Lead with DB-enforced duplicate prevention & original inquiry preservation
- CSV formula-injection neutralization
- Server-side CRM RBAC (anonymous, non-staff, delivery, viewer, sales, admin)

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from unittest.mock import patch
from django.contrib.auth.models import Group, User
from django.core import mail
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
from core.emails import get_email_integration_status, send_mail_universal
from core.models import AuditLog, CRMLead, Inquiry, InquiryReply
from core.phone_utils import build_whatsapp_url, normalize_phone_digits


class PhoneAndEmailUnitTests(TestCase):
    def test_whatsapp_normalization_valid_and_invalid(self):
        self.assertEqual(normalize_phone_digits('+92 344-9254864'), '923449254864')
        self.assertEqual(normalize_phone_digits('0044 7911 123456'), '447911123456')
        self.assertEqual(normalize_phone_digits('+1 (415) 555-2671'), '14155552671')
        self.assertIsNone(normalize_phone_digits(''))
        self.assertIsNone(normalize_phone_digits('12345'))  # too short
        self.assertIsNone(normalize_phone_digits('1234567890123456'))  # too long
        self.assertIsNone(normalize_phone_digits('call me +923001234567'))  # letters
        self.assertIsNone(normalize_phone_digits('++923001234567'))  # double +
        self.assertIsNone(normalize_phone_digits('92+3001234567'))  # mid-string +
        self.assertIsNone(build_whatsapp_url('invalid-phone', 'Alice'))

        url = build_whatsapp_url('+92 344 9254864', 'Alice Smith')
        self.assertTrue(url.startswith('https://wa.me/923449254864?text='))
        self.assertIn('Alice%20Smith', url)

    @override_settings(
        RESEND_API_KEY='',
        BREVO_API_KEY='',
        EMAIL_HOST_USER='',
        EMAIL_HOST_PASSWORD='',
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    )
    def test_send_mail_universal_is_not_dead_code(self):
        """Regression test: previously mask_recipients() was nested inside send_mail_universal."""
        status_info = get_email_integration_status()
        self.assertFalse(status_info['configured'])

        ok = send_mail_universal(
            subject='Test\r\nSubject',
            message='Hello from unit test',
            recipient_list=['client@example.test'],
        )
        self.assertTrue(ok)
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn('\r', mail.outbox[0].subject)
        self.assertNotIn('\n', mail.outbox[0].subject)

    @override_settings(
        RESEND_API_KEY='re_test_dummy_key',
        BREVO_API_KEY='',
    )
    def test_email_status_detects_resend_without_leaking_key(self):
        info = get_email_integration_status()
        self.assertTrue(info['configured'])
        self.assertEqual(info['provider'], 'resend')
        self.assertNotIn('re_test_dummy_key', str(info))


class MessagesAndInquiriesModuleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(
            username='inq_nonstaff', email='nonstaff@example.test', password='Pw!1234567890', is_staff=False
        )
        self.admin_user = User.objects.create_user(
            username='inq_admin', email='admin@example.test', password='Pw!1234567890', is_staff=True
        )
        self.admin_user.groups.add(admin_grp)

        self.sales_user = User.objects.create_user(
            username='inq_sales', email='sales@example.test', password='Pw!1234567890', is_staff=True
        )
        self.sales_user.groups.add(sales_grp)

        self.delivery_user = User.objects.create_user(
            username='inq_delivery', email='delivery@example.test', password='Pw!1234567890', is_staff=True
        )
        self.delivery_user.groups.add(delivery_grp)

        self.viewer_user = User.objects.create_user(
            username='inq_viewer', email='viewer@example.test', password='Pw!1234567890', is_staff=True
        )
        self.viewer_user.groups.add(viewer_grp)

        self.inq1 = Inquiry.objects.create(
            id='inq-alpha',
            name='Alice Carter',
            email='alice@acme.test',
            phone='+1 415 555 0101',
            company='Acme Corp',
            country='United States',
            service='AI Agents & AI Automations',
            budget='$5,000 - $15,000',
            project_brief='Need an autonomous lead triage workflow.',
            status='New',
            priority='High',
            source='Contact Page Form',
            is_read=False,
        )
        self.inq2 = Inquiry.objects.create(
            id='inq-beta',
            name='Bilal Khan',
            email='bilal@textiles.test',
            phone='not-a-phone',
            company='Khan Textiles',
            country='Pakistan',
            service='Computer Vision & Camera AI',
            budget='$15,000+',
            project_brief='Defect detection on looms.',
            status='In Review',
            priority='Urgent',
            source='Direct Referral',
            is_read=True,
        )
        self.inq3 = Inquiry.objects.create(
            id='inq-gamma',
            name='=SUM(1,1)',
            email='claire@nordic.test',
            phone='',
            company='Nordic Retail',
            country='Sweden',
            service='Shopify Store Development',
            budget='$1,000 - $2,500',
            project_brief='Custom theme optimization.',
            status='Archived',
            priority='Low',
            source='Contact Page Form',
            is_read=True,
        )

    @patch('core.views.send_inquiry_emails_async')
    def test_public_submission_stores_country_budget_and_blocks_escalation(self, mock_email):
        payload = {
            'name': 'Zara Ahmed',
            'email': 'zara@startup.test',
            'phone': '+92 300 1234567',
            'company': 'Startup Labs',
            'country': 'Pakistan',
            'budget': '$2,500 - $5,000',
            'service': 'Web Development',
            'project_brief': 'Build a SaaS dashboard.',
            'source': 'Contact Page Form',
            '_hp_check': '',
            # Attempt privilege escalation
            'status': 'Closed / Won',
            'priority': 'Urgent',
            'is_read': True,
            'is_deleted': True,
        }
        resp = self.client.post('/api/inquiries/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        created = Inquiry.objects.get(email='zara@startup.test')
        self.assertEqual(created.country, 'Pakistan')
        self.assertEqual(created.budget, '$2,500 - $5,000')
        self.assertEqual(created.status, 'New')
        self.assertEqual(created.priority, 'Medium')
        self.assertFalse(created.is_read)
        self.assertFalse(created.is_deleted)
        self.assertTrue(created.id.startswith('inq-'))
        mock_email.assert_called_once()

    def test_honeypot_spam_submission_rejected_without_saving(self):
        before = Inquiry.objects.count()
        resp = self.client.post(
            '/api/inquiries/',
            {
                'name': 'Spam Bot',
                'email': 'bot@spam.test',
                'project_brief': 'Buy links now',
                '_hp_check': 'http://spam.example',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Inquiry.objects.count(), before)
        self.assertTrue(AuditLog.objects.filter(action='Spam Inquiry Blocked').exists())

    def test_malformed_and_missing_input_rejected(self):
        resp_empty = self.client.post('/api/inquiries/', {}, format='json')
        self.assertEqual(resp_empty.status_code, status.HTTP_400_BAD_REQUEST)

        resp_bad_email = self.client.post(
            '/api/inquiries/',
            {'name': 'Valid Name', 'email': 'not-an-email', 'project_brief': 'Test'},
            format='json',
        )
        self.assertEqual(resp_bad_email.status_code, status.HTTP_400_BAD_REQUEST)
        email_err = resp_bad_email.data.get('error', resp_bad_email.data)
        self.assertIn('email', email_err)

        resp_short_name = self.client.post(
            '/api/inquiries/',
            {'name': 'X', 'email': 'ok@example.test', 'project_brief': 'Test'},
            format='json',
        )
        self.assertEqual(resp_short_name.status_code, status.HTTP_400_BAD_REQUEST)
        name_err = resp_short_name.data.get('error', resp_short_name.data)
        self.assertIn('name', name_err)

    def test_search_filter_sort_pagination_and_detail(self):
        self.client.force_authenticate(user=self.admin_user)

        # Search by country
        r_search = self.client.get('/api/inquiries/?q=Pakistan&page=1&page_size=10')
        self.assertEqual(r_search.status_code, status.HTTP_200_OK)
        self.assertEqual(r_search.data['count'], 1)
        self.assertEqual(r_search.data['results'][0]['id'], 'inq-beta')
        self.assertIsNone(r_search.data['results'][0]['whatsapp_url'])

        # Filter by unread
        r_unread = self.client.get('/api/inquiries/?read=unread&page=1&page_size=10')
        self.assertEqual(r_unread.data['count'], 1)
        self.assertEqual(r_unread.data['results'][0]['id'], 'inq-alpha')
        self.assertTrue(r_unread.data['results'][0]['whatsapp_url'].startswith('https://wa.me/14155550101'))

        # Filter by archived
        r_arch = self.client.get('/api/inquiries/?archived=true&page=1&page_size=10')
        self.assertEqual(r_arch.data['count'], 1)
        self.assertEqual(r_arch.data['results'][0]['id'], 'inq-gamma')

        # Pagination (page_size=2 over 3 rows -> 2 pages)
        p1 = self.client.get('/api/inquiries/?sort=name&page=1&page_size=2')
        self.assertEqual(p1.data['count'], 3)
        self.assertEqual(p1.data['total_pages'], 2)
        self.assertEqual(len(p1.data['results']), 2)
        self.assertEqual(p1.data['next'], 2)
        p2 = self.client.get('/api/inquiries/?sort=name&page=2&page_size=2')
        self.assertEqual(len(p2.data['results']), 1)
        self.assertIsNone(p2.data['next'])

        # Invalid sort parameter falls back safely without 500
        bad_sort = self.client.get('/api/inquiries/?sort=__invalid__;DROP&page=1&page_size=5')
        self.assertEqual(bad_sort.status_code, status.HTTP_200_OK)

        # Detail includes replies & converted_lead keys
        detail = self.client.get('/api/inquiries/inq-alpha/')
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data['country'], 'United States')
        self.assertIn('replies', detail.data)
        self.assertIn('converted_lead', detail.data)

    def test_read_unread_archive_soft_delete_and_restore(self):
        self.client.force_authenticate(user=self.admin_user)

        # Mark read & unread
        r_read = self.client.post('/api/inquiries/inq-alpha/read/')
        self.assertEqual(r_read.status_code, status.HTTP_200_OK)
        self.assertTrue(r_read.data['is_read'])
        self.assertIsNotNone(r_read.data['read_at'])

        r_unread = self.client.post('/api/inquiries/inq-alpha/unread/')
        self.assertEqual(r_unread.status_code, status.HTTP_200_OK)
        self.assertFalse(r_unread.data['is_read'])

        # Archive & unarchive
        r_arch = self.client.post('/api/inquiries/inq-alpha/archive/')
        self.assertEqual(r_arch.status_code, status.HTTP_200_OK)
        self.assertEqual(r_arch.data['status'], 'Archived')
        self.assertIsNotNone(r_arch.data['archived_at'])

        r_unarch = self.client.post('/api/inquiries/inq-alpha/unarchive/')
        self.assertEqual(r_unarch.status_code, status.HTTP_200_OK)
        self.assertEqual(r_unarch.data['status'], 'In Review')
        self.assertIsNone(r_unarch.data['archived_at'])

        # Safe soft delete hides from default list but retains DB record
        r_del = self.client.delete('/api/inquiries/inq-alpha/')
        self.assertEqual(r_del.status_code, status.HTTP_200_OK)
        self.assertTrue(Inquiry.objects.get(pk='inq-alpha').is_deleted)

        active_list = self.client.get('/api/inquiries/?page=1&page_size=10')
        self.assertEqual(active_list.data['count'], 2)
        trash_list = self.client.get('/api/inquiries/?deleted=true&page=1&page_size=10')
        self.assertEqual(trash_list.data['count'], 1)
        self.assertEqual(trash_list.data['results'][0]['id'], 'inq-alpha')

        # Admin stats exclude soft-deleted inquiries
        stats = self.client.get('/api/admin/stats/')
        self.assertEqual(stats.data['kpis']['totalInquiries'], 2)

        # Restore brings it back
        r_restore = self.client.post('/api/inquiries/inq-alpha/restore/')
        self.assertEqual(r_restore.status_code, status.HTTP_200_OK)
        self.assertFalse(r_restore.data['is_deleted'])

    def test_convert_to_lead_prevents_duplicates_and_preserves_original_inquiry(self):
        self.client.force_authenticate(user=self.sales_user)

        first = self.client.post('/api/inquiries/inq-alpha/convert-to-lead/')
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertTrue(first.data['created'])
        self.assertFalse(first.data['duplicate'])
        lead_id = first.data['lead']['id']
        self.assertEqual(first.data['lead']['source_inquiry_id'], 'inq-alpha')

        # Second click MUST NOT create a duplicate
        second = self.client.post('/api/inquiries/inq-alpha/convert-to-lead/')
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertFalse(second.data['created'])
        self.assertTrue(second.data['duplicate'])
        self.assertEqual(second.data['lead']['id'], lead_id)
        self.assertEqual(CRMLead.objects.count(), 1)

        # Updating the CRM lead must leave original Inquiry untouched
        patch_lead = self.client.patch(
            f'/api/crm/leads/{lead_id}/',
            {'stage': 'Qualified', 'company': 'Acme Renamed LLC'},
            format='json',
        )
        self.assertEqual(patch_lead.status_code, status.HTTP_200_OK)
        orig = Inquiry.objects.get(pk='inq-alpha')
        self.assertEqual(orig.company, 'Acme Corp')
        self.assertEqual(orig.project_brief, 'Need an autonomous lead triage workflow.')
        self.assertEqual(orig.status, 'New')

        # CRM leads list exposes traceable source_inquiry_id
        leads_list = self.client.get('/api/crm/leads/')
        self.assertEqual(leads_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(leads_list.data), 1)
        self.assertEqual(leads_list.data[0]['source_inquiry_id'], 'inq-alpha')

    @override_settings(
        RESEND_API_KEY='',
        BREVO_API_KEY='',
        EMAIL_HOST_USER='',
        EMAIL_HOST_PASSWORD='',
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    )
    def test_reply_when_email_not_configured_returns_503_and_does_not_fake_send(self):
        self.client.force_authenticate(user=self.sales_user)

        status_resp = self.client.get('/api/inquiries/email-status/')
        self.assertEqual(status_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(status_resp.data['configured'])

        reply_resp = self.client.post(
            '/api/inquiries/inq-alpha/reply/',
            {'subject': 'Hello Alice', 'body': 'Following up on your inquiry.'},
            format='json',
        )
        self.assertEqual(reply_resp.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(InquiryReply.objects.count(), 0)
        self.inq1.refresh_from_db()
        self.assertEqual(self.inq1.status, 'New')

    @override_settings(
        RESEND_API_KEY='re_test_key',
        BREVO_API_KEY='',
    )
    @patch('core.emails.send_mail_universal', return_value=True)
    def test_reply_when_configured_sends_and_logs_history(self, mock_send):
        self.client.force_authenticate(user=self.sales_user)

        resp = self.client.post(
            '/api/inquiries/inq-alpha/reply/',
            {'subject': 'Next Steps\r\nBcc:evil@x.test', 'body': 'We reviewed your scope and can start next week.'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        mock_send.assert_called_once()
        # Subject CRLF stripped
        reply_obj = InquiryReply.objects.get(inquiry=self.inq1)
        self.assertEqual(reply_obj.status, 'sent')
        self.assertEqual(reply_obj.provider, 'resend')
        self.assertNotIn('\r', reply_obj.subject)
        self.assertNotIn('\n', reply_obj.subject)

        self.inq1.refresh_from_db()
        self.assertEqual(self.inq1.status, 'Contacted')
        self.assertTrue(self.inq1.is_read)

    @override_settings(
        RESEND_API_KEY='re_test_key',
        BREVO_API_KEY='',
    )
    @patch('core.emails.send_mail_universal', return_value=False)
    def test_reply_provider_failure_returns_502_and_preserves_new_status(self, mock_send):
        self.client.force_authenticate(user=self.sales_user)
        resp = self.client.post(
            '/api/inquiries/inq-alpha/reply/',
            {'subject': 'Next Steps', 'body': 'We reviewed your scope.'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_502_BAD_GATEWAY)
        reply_obj = InquiryReply.objects.get(inquiry=self.inq1)
        self.assertEqual(reply_obj.status, 'failed')
        self.inq1.refresh_from_db()
        self.assertEqual(self.inq1.status, 'New')

    def test_csv_export_neutralizes_formula_injection(self):
        self.client.force_authenticate(user=self.admin_user)
        resp = self.client.get('/api/inquiries/export-csv/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        body = resp.content.decode('utf-8')
        self.assertIn("'=SUM(1,1)", body)

    def test_rbac_enforcement_across_all_roles(self):
        # Anonymous & non-staff cannot view or mutate
        for user in (None, self.non_staff, self.delivery_user):
            self.client.force_authenticate(user=user)
            expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
            for url in (
                '/api/inquiries/',
                '/api/inquiries/inq-alpha/',
                '/api/inquiries/email-status/',
                '/api/inquiries/export-csv/',
                '/api/crm/leads/',
            ):
                resp = self.client.get(url)
                self.assertIn(resp.status_code, expected, f'{user} unexpectedly got {resp.status_code} on GET {url}')

        # Viewer can read, cannot alter or delete
        self.client.force_authenticate(user=self.viewer_user)
        self.assertEqual(self.client.get('/api/inquiries/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/api/crm/leads/').status_code, status.HTTP_200_OK)
        for method, url in (
            ('patch', '/api/inquiries/inq-alpha/'),
            ('post', '/api/inquiries/inq-alpha/read/'),
            ('post', '/api/inquiries/inq-alpha/archive/'),
            ('post', '/api/inquiries/inq-alpha/reply/'),
            ('post', '/api/inquiries/inq-alpha/convert-to-lead/'),
            ('delete', '/api/inquiries/inq-alpha/'),
            ('post', '/api/inquiries/inq-alpha/restore/'),
        ):
            r = getattr(self.client, method)(url, {'status': 'In Review'}, format='json')
            self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN, f'Viewer unexpectedly allowed {method.upper()} {url}')

        # Sales can triage & convert, CANNOT soft-delete/restore
        self.client.force_authenticate(user=self.sales_user)
        self.assertEqual(self.client.post('/api/inquiries/inq-alpha/read/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.delete('/api/inquiries/inq-alpha/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.post('/api/inquiries/inq-alpha/restore/').status_code, status.HTTP_403_FORBIDDEN)

    @override_settings(DEBUG=False)
    @patch.dict('os.environ', {'CLOUDFLARE_TURNSTILE_SECRET_KEY': 'test-cf-secret'}, clear=False)
    @patch('core.views.urllib.request.urlopen', side_effect=OSError('network down'))
    def test_turnstile_blocks_cf_prefix_bypass_and_fails_closed(self, mock_urlopen):
        """Regression test: fake cf-* tokens must not bypass Turnstile when secret is set."""
        for bad_token in ('', 'cf-fallback-token', 'cf-offline-token', 'cf-bypass-anything'):
            resp = self.client.post(
                '/api/inquiries/',
                {
                    'name': 'Bot User',
                    'email': 'bot@example.test',
                    'project_brief': 'Spam attempt',
                    'turnstile_token': bad_token,
                },
                format='json',
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, f'token={bad_token}')

        # Non-placeholder token when Cloudflare is unreachable must fail closed (503) in prod
        outage_resp = self.client.post(
            '/api/inquiries/',
            {
                'name': 'Real User',
                'email': 'real@example.test',
                'project_brief': 'Legit message during outage',
                'turnstile_token': 'real-looking-token-xyz',
            },
            format='json',
        )
        self.assertEqual(outage_resp.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_triage_patch_preserves_original_fields_and_blocks_deleted(self):
        """Regression test: PATCH cannot rewrite original inquiry submission or mutate trash."""
        self.client.force_authenticate(user=self.admin_user)
        resp = self.client.patch(
            '/api/inquiries/inq-alpha/',
            {
                'name': 'Tampered Name',
                'email': 'tampered@evil.test',
                'project_brief': 'Rewritten brief',
                'status': 'In Review',
                'priority': 'Urgent',
                'notes': 'Triaged by admin',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.inq1.refresh_from_db()
        self.assertEqual(self.inq1.name, 'Alice Carter')
        self.assertEqual(self.inq1.email, 'alice@acme.test')
        self.assertEqual(self.inq1.project_brief, 'Need an autonomous lead triage workflow.')
        self.assertEqual(self.inq1.status, 'In Review')
        self.assertEqual(self.inq1.priority, 'Urgent')
        self.assertEqual(self.inq1.notes, 'Triaged by admin')

        # Soft-delete blocks PATCH, read, unread, archive, unarchive until restored
        self.client.delete('/api/inquiries/inq-alpha/')
        self.assertEqual(
            self.client.patch('/api/inquiries/inq-alpha/', {'status': 'New'}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        for action in ('read', 'unread', 'archive', 'unarchive', 'convert-to-lead', 'reply'):
            r = self.client.post(f'/api/inquiries/inq-alpha/{action}/', {'subject': 'Hi', 'body': 'Hello there'}, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Action {action} allowed on soft-deleted row')

    def test_csv_export_neutralizes_leading_whitespace_formula(self):
        """Regression test: leading spaces before '=' must still be neutralized."""
        Inquiry.objects.create(
            id='inq-ws-formula',
            name='  =cmd|"/c calc"!A0',
            email='formula@example.test',
            project_brief='Testing whitespace formula',
        )
        self.client.force_authenticate(user=self.admin_user)
        resp = self.client.get('/api/inquiries/export-csv/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("'=cmd", resp.content.decode('utf-8').replace("'  =cmd", "'=cmd"))

    def test_crm_lead_patch_sanitizes_xss_and_null_bytes(self):
        """Regression test: CRMLead PATCH rejects null bytes and escapes HTML/control chars."""
        self.client.force_authenticate(user=self.sales_user)
        conv = self.client.post('/api/inquiries/inq-alpha/convert-to-lead/')
        lead_id = conv.data['lead']['id']

        # DRF rejects raw null bytes with 400 before persistence
        null_resp = self.client.patch(
            f'/api/crm/leads/{lead_id}/',
            {'notes': 'Bad\x00Input'},
            format='json',
        )
        self.assertEqual(null_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # HTML tags and ASCII control chars are escaped / stripped on save
        resp = self.client.patch(
            f'/api/crm/leads/{lead_id}/',
            {'notes': '<script>alert(1)</script>\x08Safe', 'company': 'Acme <b>Co</b>'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        lead = CRMLead.objects.get(pk=lead_id)
        self.assertNotIn('<script>', lead.notes)
        self.assertIn('&lt;script&gt;', lead.notes)
        self.assertNotIn('\x08', lead.notes)
        self.assertIn('&lt;b&gt;Co&lt;/b&gt;', lead.company)
