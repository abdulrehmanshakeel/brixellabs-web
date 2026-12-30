"""
Comprehensive tests for CRM Outgoing Email, Safe Templates & Sent History:
- Truthful provider status without leaking secrets/credentials
- Safe template engine: allowlisted variables, syntax blocking, missing/unknown detection
- Preview never leaks CRMPrivateNote content
- Send validation: invalid recipient, CRLF injection, missing/unknown variables, unconfigured (503)
- Send semantics: Resend API returns 'queued' with provider_message_id (NOT 'delivered');
  SMTP returns 'accepted' (NOT 'delivered'); failures log 'failed' and never leak secrets
- Unified history links to inquiry, lead, client, proposal (including mirrored inquiry replies & proposal sends)
- Strict RBAC: delivery scoped to client-only; viewer/non-staff/anon blocked
- Rate limiting ('crm_email_send') enforced

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

import io
import json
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
from core.models import (
    CRMClient,
    CRMDeal,
    CRMEmailLog,
    CRMEmailTemplate,
    CRMLead,
    CRMLeadActivity,
    CRMPrivateNote,
    CRMProposal,
    Inquiry,
)


class _FakeHTTPResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class CRMOutboundEmailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(
            username='em_nonstaff', email='nonstaff@example.test', password='Pw!1234567890', is_staff=False
        )
        self.admin_user = User.objects.create_user(
            username='em_admin', email='admin@example.test', password='Pw!1234567890', is_staff=True
        )
        self.admin_user.groups.add(admin_grp)

        self.sales_user = User.objects.create_user(
            username='em_sales', email='sales@example.test', password='Pw!1234567890', is_staff=True, first_name='Sara'
        )
        self.sales_user.groups.add(sales_grp)

        self.delivery_user = User.objects.create_user(
            username='em_delivery', email='delivery@example.test', password='Pw!1234567890', is_staff=True
        )
        self.delivery_user.groups.add(delivery_grp)

        self.viewer_user = User.objects.create_user(
            username='em_viewer', email='viewer@example.test', password='Pw!1234567890', is_staff=True
        )
        self.viewer_user.groups.add(viewer_grp)

        self.inquiry = Inquiry.objects.create(
            id='inq-em-1',
            name='Tariq Ali',
            email='tariq@example.test',
            company='CloudEdge',
            service='AI Chatbots',
            project_brief='Need WhatsApp bot',
        )
        self.lead = CRMLead.objects.create(
            id='lead-em-1',
            source_inquiry=self.inquiry,
            name='Tariq Ali',
            email='tariq@example.test',
            company='CloudEdge',
            service='AI Chatbots',
            stage='Qualified',
            owner=self.sales_user,
        )
        self.crm_client = CRMClient.objects.create(
            id='cli-em-1',
            company_name='Nova Labs',
            contact_name='Maya Patel',
            email='maya@novalabs.test',
            services=['Web Development'],
            owner=self.sales_user,
        )
        self.deal = CRMDeal.objects.create(
            id='deal-em-1',
            client=self.crm_client,
            title='Nova Platform',
            estimated_value='7500.00',
            currency='USD',
            owner=self.sales_user,
        )
        self.proposal = CRMProposal.objects.create(
            id='prop-em-1',
            deal=self.deal,
            title='Nova Platform Proposal',
            recipient_name='Maya Patel',
            recipient_email='maya@novalabs.test',
            currency='USD',
            total_value='7500.00',
            valid_until='2027-01-31',
        )
        # Private note that must NEVER leak into template context or email logs
        CRMPrivateNote.objects.create(
            id='note-em-secret',
            client=self.crm_client,
            body='TOP_SECRET_CLIENT_MARGIN_NOTE',
            author=self.sales_user,
            author_username='em_sales',
        )

    @override_settings(
        RESEND_API_KEY='re_super_secret_key_DO_NOT_EXPOSE',
        BREVO_API_KEY='',
        EMAIL_HOST_PASSWORD='smtp_secret_DO_NOT_EXPOSE',
    )
    def test_status_never_exposes_credentials(self):
        self.client.force_authenticate(user=self.sales_user)
        resp = self.client.get('/api/crm/emails/status/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        raw = resp.content.decode('utf-8')
        self.assertNotIn('re_super_secret_key_DO_NOT_EXPOSE', raw)
        self.assertNotIn('smtp_secret_DO_NOT_EXPOSE', raw)
        self.assertTrue(resp.data['email_status']['configured'])
        self.assertEqual(resp.data['email_status']['provider'], 'resend')
        self.assertFalse(resp.data['email_status']['supports_delivery_events'])

    def test_template_seed_crud_and_unsafe_syntax_rejected(self):
        self.client.force_authenticate(user=self.sales_user)

        # Seed defaults is idempotent
        s1 = self.client.post('/api/crm/emails/templates/seed-defaults/')
        self.assertEqual(s1.status_code, status.HTTP_200_OK)
        self.assertEqual(s1.data['created_count'], 3)
        s2 = self.client.post('/api/crm/emails/templates/seed-defaults/')
        self.assertEqual(s2.data['created_count'], 0)

        # Disallowed variable & Django template syntax rejected
        for bad_body, label in (
            ('Secret: {{ private_notes }}', 'disallowed variable'),
            ('Key: {{ obj.__class__ }}', 'attribute traversal'),
            ('{% if True %}hack{% endif %}', 'django tag'),
        ):
            r = self.client.post(
                '/api/crm/emails/templates/',
                {'name': f'Bad {label}', 'category': 'General', 'subject_template': 'Hi', 'body_template': bad_body},
                format='json',
            )
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}')

        # Valid template create, edit, delete
        ok = self.client.post(
            '/api/crm/emails/templates/',
            {
                'name': 'Custom Intro',
                'category': 'Lead',
                'subject_template': 'Hello {{ recipient_name }}',
                'body_template': 'Hi {{ recipient_name }}, happy to discuss {{ service }} for {{ company_name }}.',
            },
            format='json',
        )
        self.assertEqual(ok.status_code, status.HTTP_201_CREATED)
        tid = ok.data['id']
        self.assertEqual(set(ok.data['allowed_variables']), {'recipient_name', 'service', 'company_name'})
        self.assertEqual(self.client.patch(f'/api/crm/emails/templates/{tid}/', {'is_active': False}, format='json').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.delete(f'/api/crm/emails/templates/{tid}/').status_code, status.HTTP_200_OK)

    def test_preview_rendering_missing_variables_and_no_private_note_leak(self):
        self.client.force_authenticate(user=self.sales_user)

        # Proposal template renders cleanly on proposal
        self.client.post('/api/crm/emails/templates/seed-defaults/')
        prop_tpl = CRMEmailTemplate.objects.get(slug='proposal-cover-note')
        prev = self.client.post(
            '/api/crm/emails/preview/',
            {'target_type': 'proposal', 'target_id': self.proposal.id, 'template_id': prop_tpl.id},
            format='json',
        )
        self.assertEqual(prev.status_code, status.HTTP_200_OK)
        self.assertTrue(prev.data['can_send'])
        self.assertIn('Nova Platform Proposal', prev.data['subject'])
        self.assertIn('USD 7,500.00', prev.data['body'])
        self.assertIn('Sara', prev.data['body'])
        self.assertNotIn('TOP_SECRET_CLIENT_MARGIN_NOTE', prev.content.decode('utf-8'))

        # Missing variables detected honestly on inquiry (no proposal_title/proposal_total)
        miss = self.client.post(
            '/api/crm/emails/preview/',
            {'target_type': 'inquiry', 'target_id': self.inquiry.id, 'template_id': prop_tpl.id},
            format='json',
        )
        self.assertEqual(miss.status_code, status.HTTP_200_OK)
        self.assertFalse(miss.data['can_send'])
        self.assertIn('proposal_title', miss.data['missing_variables'])
        self.assertIn('proposal_total', miss.data['missing_variables'])

    @override_settings(RESEND_API_KEY='', BREVO_API_KEY='', EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD='', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_send_validation_and_unconfigured_503_state(self):
        self.client.force_authenticate(user=self.sales_user)

        # Invalid recipient email
        bad_rcpt = self.client.post(
            '/api/crm/emails/send/',
            {'target_type': 'lead', 'target_id': self.lead.id, 'recipient_email': 'not-an-email', 'subject': 'Hi', 'body': 'Valid body text'},
            format='json',
        )
        self.assertEqual(bad_rcpt.status_code, status.HTTP_400_BAD_REQUEST)

        # CRLF header injection blocked
        crlf = self.client.post(
            '/api/crm/emails/send/',
            {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'Hi\r\nBcc: evil@attacker.test', 'body': 'Valid body text'},
            format='json',
        )
        self.assertEqual(crlf.status_code, status.HTTP_400_BAD_REQUEST)

        # Missing variable blocked before send
        miss = self.client.post(
            '/api/crm/emails/send/',
            {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'Hi', 'body': 'Total: {{ proposal_total }}'},
            format='json',
        )
        self.assertEqual(miss.status_code, status.HTTP_400_BAD_REQUEST)

        # Unconfigured provider -> 503, logged honestly as 'not_configured' (never 'sent'/'delivered')
        unconf = self.client.post(
            '/api/crm/emails/send/',
            {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'Follow up', 'body': 'Checking in on your project.'},
            format='json',
        )
        self.assertEqual(unconf.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertFalse(unconf.data['configured'])
        self.assertEqual(unconf.data['email_log']['delivery_status'], 'not_configured')
        self.assertEqual(CRMEmailLog.objects.filter(lead=self.lead, delivery_status='not_configured').count(), 1)

    @override_settings(RESEND_API_KEY='re_test_key_secret', BREVO_API_KEY='')
    def test_resend_send_records_queued_with_id_and_failure_logs_failed(self):
        self.client.force_authenticate(user=self.sales_user)

        fake_resp = _FakeHTTPResponse(json.dumps({'id': 'resend-msg-12345'}).encode('utf-8'))
        with patch('core.emails.urllib.request.urlopen', return_value=fake_resp):
            ok = self.client.post(
                '/api/crm/emails/send/',
                {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'Scope ready', 'body': 'Please review scope.'},
                format='json',
            )
        self.assertEqual(ok.status_code, status.HTTP_201_CREATED)
        # MUST be 'queued' (NOT falsely 'delivered')
        self.assertEqual(ok.data['delivery_status'], 'queued')
        self.assertEqual(ok.data['provider'], 'resend')
        self.assertEqual(ok.data['provider_message_id'], 'resend-msg-12345')
        self.assertEqual(ok.data['lead'], self.lead.id)
        self.assertTrue(CRMLeadActivity.objects.filter(lead=self.lead, action='Email Accepted').exists())

        # Failure path logs 'failed' and never leaks API key
        with patch('core.emails.urllib.request.urlopen', side_effect=RuntimeError('boom re_test_key_secret')):
            fail = self.client.post(
                '/api/crm/emails/send/',
                {'target_type': 'client', 'target_id': self.crm_client.id, 'subject': 'Check-in', 'body': 'Monthly update text.'},
                format='json',
            )
        self.assertEqual(fail.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(fail.data['email_log']['delivery_status'], 'failed')
        self.assertNotIn('re_test_key_secret', fail.content.decode('utf-8'))

        # Client detail includes the linked CRM email history
        cli_detail = self.client.get(f'/api/crm/clients/{self.crm_client.id}/')
        self.assertEqual(cli_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(len(cli_detail.data['email_history']), 1)
        self.assertEqual(cli_detail.data['email_history'][0]['source'], 'crm_email')
        self.assertEqual(cli_detail.data['email_history'][0]['status'], 'failed')

    @override_settings(
        RESEND_API_KEY='',
        BREVO_API_KEY='',
        EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',
        EMAIL_HOST='smtp.example.test',
        EMAIL_HOST_USER='noreply@example.test',
        EMAIL_HOST_PASSWORD='secret',
    )
    def test_smtp_send_records_accepted_not_delivered_and_inquiry_reply_mirrors(self):
        self.client.force_authenticate(user=self.sales_user)

        with patch('core.emails.send_mail', return_value=1):
            r = self.client.post(
                '/api/crm/emails/send/',
                {'target_type': 'client', 'target_id': self.crm_client.id, 'subject': 'Kickoff', 'body': 'Project kickoff details.'},
                format='json',
            )
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data['delivery_status'], 'accepted')
        self.assertEqual(r.data['provider'], 'smtp')
        self.assertIn('not verifiable over SMTP', r.data['status_evidence'])

        # Existing inquiry reply endpoint also mirrors into CRMEmailLog
        with patch('core.emails.send_mail', return_value=1):
            rep = self.client.post(
                f'/api/inquiries/{self.inquiry.id}/reply/',
                {'subject': 'Re: AI Chatbot', 'body': 'Happy to discuss your project!'},
                format='json',
            )
        self.assertEqual(rep.status_code, status.HTTP_201_CREATED)
        self.assertTrue(CRMEmailLog.objects.filter(inquiry=self.inquiry, delivery_status='accepted').exists())

    def test_rbac_delivery_scoped_to_client_only_and_viewer_blocked(self):
        CRMEmailLog.objects.create(
            id='eml-lead-only', lead=self.lead, recipient_email='tariq@example.test',
            subject='Lead Email', body_text='Lead body', provider='smtp', delivery_status='accepted',
        )
        CRMEmailLog.objects.create(
            id='eml-client-only', client=self.crm_client, recipient_email='maya@novalabs.test',
            subject='Client Email', body_text='Client body', provider='smtp', delivery_status='accepted',
        )

        # Anonymous, non-staff, viewer blocked on ALL email endpoints
        for user in (None, self.non_staff, self.viewer_user):
            self.client.force_authenticate(user=user)
            expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
            for method, url in (
                ('get', '/api/crm/emails/status/'),
                ('get', '/api/crm/emails/history/'),
                ('get', '/api/crm/emails/templates/'),
                ('post', '/api/crm/emails/send/'),
            ):
                r = getattr(self.client, method)(url, {}, format='json')
                self.assertIn(r.status_code, expected, f'{user} got {r.status_code} on {method.upper()} {url}')

        # Delivery sees ONLY client-linked emails, cannot send/preview to lead/inquiry/proposal, cannot create templates
        self.client.force_authenticate(user=self.delivery_user)
        hist = self.client.get('/api/crm/emails/history/')
        self.assertEqual(hist.status_code, status.HTTP_200_OK)
        ids = [row['id'] for row in hist.data['results']]
        self.assertEqual(ids, ['eml-client-only'])
        self.assertEqual(self.client.get('/api/crm/emails/history/eml-lead-only/').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.post('/api/crm/emails/send/', {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'No', 'body': 'Blocked text'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post('/api/crm/emails/templates/', {'name': 'Nope', 'subject_template': 'Hi', 'body_template': 'Hello there'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_send_rate_limit_throttle_configured(self):
        from core.crm_emails_views import CRMEmailSendView
        from rest_framework.throttling import ScopedRateThrottle
        self.assertEqual(CRMEmailSendView.throttle_scope, 'crm_email_send')

        # Functional throttle check: 2 allowed, 3rd returns HTTP 429
        self.client.force_authenticate(user=self.sales_user)
        with override_settings(
            RESEND_API_KEY='re_test_key',
            BREVO_API_KEY='',
        ), patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'crm_email_send': '2/hour'}):
            fake_bytes = json.dumps({'id': 'msg-rl'}).encode('utf-8')
            with patch('core.emails.urllib.request.urlopen', side_effect=lambda *a, **kw: _FakeHTTPResponse(fake_bytes)):
                r1 = self.client.post('/api/crm/emails/send/', {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'RL 1', 'body': 'Body message one.'}, format='json')
                r2 = self.client.post('/api/crm/emails/send/', {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'RL 2', 'body': 'Body message two.'}, format='json')
                r3 = self.client.post('/api/crm/emails/send/', {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'RL 3', 'body': 'Body message three.'}, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r3.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_delivery_cannot_see_proposal_emails_and_viewer_client_email_history_redacted(self):
        CRMEmailLog.objects.create(
            id='eml-prop-cli', proposal=self.proposal, client=self.crm_client,
            recipient_email='maya@novalabs.test', subject='Confidential Proposal Pricing',
            body_text='USD 7,500 proposal', provider='smtp', delivery_status='accepted',
        )
        CRMEmailLog.objects.create(
            id='eml-plain-cli', client=self.crm_client,
            recipient_email='maya@novalabs.test', subject='Project Milestone Update',
            body_text='Milestone 1 delivered', provider='smtp', delivery_status='accepted',
        )

        # Delivery sees ONLY plain client email, NEVER proposal email in history OR client detail
        self.client.force_authenticate(user=self.delivery_user)
        hist = self.client.get('/api/crm/emails/history/')
        self.assertEqual([r['id'] for r in hist.data['results']], ['eml-plain-cli'])
        self.assertEqual(self.client.get('/api/crm/emails/history/eml-prop-cli/').status_code, status.HTTP_404_NOT_FOUND)
        cli_del = self.client.get(f'/api/crm/clients/{self.crm_client.id}/')
        self.assertEqual([e['id'] for e in cli_del.data['email_history']], ['eml-plain-cli'])

        # Viewer reading client detail sees NO CRMEmailLog entries
        self.client.force_authenticate(user=self.viewer_user)
        cli_v = self.client.get(f'/api/crm/clients/{self.crm_client.id}/')
        self.assertEqual(cli_v.data['email_history'], [])

    def test_template_blocks_filter_pipes_comments_and_expressions_and_accepts_form_data(self):
        self.client.force_authenticate(user=self.sales_user)
        for bad, label in (
            ('Hi {{ recipient_name | upper }}', 'filter pipe'),
            ('Hi {# secret comment #}', 'django comment'),
            ('Hi {{ recipient_name + "x" }}', 'expression operator'),
        ):
            r = self.client.post(
                '/api/crm/emails/templates/',
                {'name': f'Bad {label}', 'category': 'General', 'subject_template': 'Hello', 'body_template': bad},
                format='json',
            )
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}')

        # Form-encoded POST must not crash due to QueryDict list-wrapping
        form_resp = self.client.post(
            '/api/crm/emails/templates/',
            {'name': 'Form Template', 'category': 'Client', 'subject_template': 'Update', 'body_template': 'Hello {{ recipient_name }}!'},
        )
        self.assertEqual(form_resp.status_code, status.HTTP_201_CREATED)

    def test_status_reports_live_configured_throttle_rate(self):
        from rest_framework.throttling import ScopedRateThrottle
        self.client.force_authenticate(user=self.sales_user)
        rf = {'DEFAULT_THROTTLE_RATES': {'crm_email_send': '42/hour'}}
        with override_settings(REST_FRAMEWORK=rf):
            r = self.client.get('/api/crm/emails/status/')
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertIn('42/hour', r.data['rate_limit'])
