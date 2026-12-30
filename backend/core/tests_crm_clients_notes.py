"""
Comprehensive tests for Clients Management and Private Client Notes:
- Convert Won lead to client, reject non-Won, prevent duplicates, preserve conversion & inquiry history
- Manual client create/edit, validation (email, website scheme, services, non-staff owner), duplicate matching
- Honest empty linked modules + real email history from InquiryReply (zero fake records)
- Private notes create/edit with author, timestamps, and immutable edit_history
- Strict backend RBAC: viewer/non-staff/anonymous blocked from all notes; delivery allowed on client notes ONLY (blocked on lead notes)
- Non-leakage verification: private note text never appears in lead/client/inquiry APIs, CSV exports, public APIs, or AuditLog

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.models import (
    AuditLog,
    CRMClient,
    CRMLead,
    CRMLeadActivity,
    CRMPrivateNote,
    Inquiry,
    InquiryReply,
)


class CRMClientsAndPrivateNotesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(
            username='cli_nonstaff', email='nonstaff@example.test', password='Pw!1234567890', is_staff=False
        )
        self.admin_user = User.objects.create_user(
            username='cli_admin', email='admin@example.test', password='Pw!1234567890', is_staff=True
        )
        self.admin_user.groups.add(admin_grp)

        self.sales_user = User.objects.create_user(
            username='cli_sales', email='sales@example.test', password='Pw!1234567890', is_staff=True
        )
        self.sales_user.groups.add(sales_grp)

        self.delivery_user = User.objects.create_user(
            username='cli_delivery', email='delivery@example.test', password='Pw!1234567890', is_staff=True
        )
        self.delivery_user.groups.add(delivery_grp)

        self.viewer_user = User.objects.create_user(
            username='cli_viewer', email='viewer@example.test', password='Pw!1234567890', is_staff=True
        )
        self.viewer_user.groups.add(viewer_grp)

        self.inquiry = Inquiry.objects.create(
            id='inq-cli-1',
            name='Elena Rostova',
            email='elena@orbitai.test',
            phone='+44 7911 123456',
            company='Orbit AI',
            country='United Kingdom',
            service='AI Agents & AI Automations',
            budget='$15,000+',
            project_brief='Autonomous ops platform.',
            source='Contact Page Form',
            status='Contacted',
        )
        InquiryReply.objects.create(
            id='rep-cli-1',
            inquiry=self.inquiry,
            recipient_email=self.inquiry.email,
            subject='Re: Autonomous ops platform',
            body='Happy to share our architecture proposal.',
            sent_by='cli_sales',
            provider='resend',
            status='sent',
        )

        self.won_lead = CRMLead.objects.create(
            id='lead-won-1',
            source_inquiry=self.inquiry,
            name='Elena Rostova',
            email='elena@orbitai.test',
            phone='+44 7911 123456',
            company='Orbit AI',
            country='United Kingdom',
            service='AI Agents & AI Automations',
            estimated_budget='20000.00',
            stage='Won',
            owner=self.sales_user,
            source='Contact Page Form',
        )
        self.new_lead = CRMLead.objects.create(
            id='lead-new-1',
            name='Pending Person',
            email='pending@example.test',
            company='Pending Co',
            stage='Qualified',
            owner=self.sales_user,
        )

    def test_convert_won_lead_to_client_history_and_duplicate_prevention(self):
        self.client.force_authenticate(user=self.sales_user)

        # Non-Won lead MUST be rejected
        non_won = self.client.post('/api/crm/leads/lead-new-1/convert-to-client/')
        self.assertEqual(non_won.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(CRMClient.objects.count(), 0)

        # Won lead converts cleanly
        conv = self.client.post('/api/crm/leads/lead-won-1/convert-to-client/')
        self.assertEqual(conv.status_code, status.HTTP_201_CREATED)
        self.assertTrue(conv.data['created'])
        self.assertFalse(conv.data['duplicate'])
        cli_id = conv.data['client']['id']
        self.assertEqual(conv.data['client']['source_lead_id'], 'lead-won-1')
        self.assertEqual(conv.data['client']['source_inquiry_id'], 'inq-cli-1')
        self.assertEqual(conv.data['client']['services'], ['AI Agents & AI Automations'])

        # Real linked email history surfaced; future modules honestly marked not ready
        self.assertEqual(len(conv.data['client']['email_history']), 1)
        self.assertEqual(conv.data['client']['linked_modules']['projects'], {'ready': True, 'items': []})
        self.assertEqual(conv.data['client']['linked_modules']['deals'], {'ready': True, 'items': []})

        # Conversion recorded in lead activity history
        self.assertTrue(
            CRMLeadActivity.objects.filter(lead_id='lead-won-1', action='Converted to Client', new_value=cli_id).exists()
        )

        # Repeated conversion returns 200 duplicate=True without creating second client
        repeat = self.client.post('/api/crm/leads/lead-won-1/convert-to-client/')
        self.assertEqual(repeat.status_code, status.HTTP_200_OK)
        self.assertFalse(repeat.data['created'])
        self.assertTrue(repeat.data['duplicate'])
        self.assertEqual(repeat.data['client']['id'], cli_id)
        self.assertEqual(CRMClient.objects.count(), 1)

    def test_manual_client_creation_validation_and_duplicate_rules(self):
        self.client.force_authenticate(user=self.sales_user)

        # Bad inputs rejected
        for bad, label in (
            ({'contact_name': 'A', 'email': 'ok@x.test'}, 'short name'),
            ({'contact_name': 'Valid Name', 'email': 'bad-email'}, 'bad email'),
            ({'contact_name': 'Valid Name', 'email': 'ok@x.test', 'website': 'javascript:alert(1)'}, 'js url'),
            ({'contact_name': 'Valid Name', 'email': 'ok@x.test', 'website': 'https://'}, 'incomplete url'),
            ({'contact_name': 'Valid Name', 'email': 'ok@x.test', 'website': 'http://not a valid url'}, 'space url'),
            ({'contact_name': 'Valid Name', 'email': 'ok@x.test', 'owner': self.non_staff.id}, 'non-staff owner'),
        ):
            r = self.client.post('/api/crm/clients/', bad, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}')

        created = self.client.post(
            '/api/crm/clients/',
            {
                'company_name': 'Solaris  Health',
                'contact_name': 'Dr. Grant',
                'email': 'GRANT@solaris.test',
                'country': 'Canada',
                'website': 'https://solaris.test',
                'services': ['Web Development', 'AI Chatbots'],
            },
            format='json',
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)

        # Exact normalized duplicate blocked
        exact = self.client.post(
            '/api/crm/clients/',
            {'company_name': 'solaris health', 'contact_name': 'Dr. Grant', 'email': 'grant@solaris.test'},
            format='json',
        )
        self.assertEqual(exact.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(exact.data['match_type'], 'exact')

        # Different company with same email -> requires confirmation, never auto-merges
        pot = self.client.post(
            '/api/crm/clients/',
            {
                'company_name': 'Solaris Clinics',
                'contact_name': 'Dr. Grant',
                'email': 'grant@solaris.test',
                'confirm_create_separate': 'false',
            },
            format='json',
        )
        self.assertEqual(pot.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(pot.data['match_type'], 'potential')
        self.assertEqual(CRMClient.objects.count(), 1)

        # Explicit confirmation creates separate record
        ok_sep = self.client.post(
            '/api/crm/clients/',
            {
                'company_name': 'Solaris Clinics',
                'contact_name': 'Dr. Grant',
                'email': 'grant@solaris.test',
                'confirm_create_separate': True,
            },
            format='json',
        )
        self.assertEqual(ok_sep.status_code, status.HTTP_201_CREATED)
        self.assertEqual(CRMClient.objects.count(), 2)

    def test_convert_won_lead_blocked_if_matching_client_already_exists(self):
        self.client.force_authenticate(user=self.sales_user)
        CRMClient.objects.create(
            id='cli-preexist',
            company_name='Orbit AI',
            contact_name='Elena Rostova',
            email='elena@orbitai.test',
            owner=self.sales_user,
        )
        resp = self.client.post('/api/crm/leads/lead-won-1/convert-to-client/')
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(CRMClient.objects.count(), 1)

    def test_private_notes_crud_edit_history_and_strict_non_leakage(self):
        secret_text_lead = 'INTERNAL_LEAD_MARGIN_FLOOR_42_PERCENT'
        secret_text_client = 'INTERNAL_CLIENT_RENEWAL_RISK_CONFIDENTIAL'
        edited_text_client = 'INTERNAL_CLIENT_RENEWAL_RESOLVED_CONFIDENTIAL'

        self.client.force_authenticate(user=self.sales_user)
        conv = self.client.post('/api/crm/leads/lead-won-1/convert-to-client/')
        cli_id = conv.data['client']['id']

        # Create private note on lead
        ln = self.client.post('/api/crm/leads/lead-won-1/notes/', {'body': secret_text_lead}, format='json')
        self.assertEqual(ln.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ln.data['author_username'], 'cli_sales')
        self.assertIsNotNone(ln.data['created_at'])

        # Create & edit private note on client
        cn = self.client.post(f'/api/crm/clients/{cli_id}/notes/', {'body': secret_text_client}, format='json')
        self.assertEqual(cn.status_code, status.HTTP_201_CREATED)
        note_id = cn.data['id']

        self.client.force_authenticate(user=self.admin_user)
        edited = self.client.patch(f'/api/crm/notes/{note_id}/', {'body': edited_text_client}, format='json')
        self.assertEqual(edited.status_code, status.HTTP_200_OK)
        self.assertEqual(edited.data['last_edited_by'], 'cli_admin')
        self.assertEqual(len(edited.data['edit_history']), 1)
        self.assertEqual(edited.data['edit_history'][0]['previous_body'], secret_text_client)
        self.assertEqual(edited.data['edit_history'][0]['editor'], 'cli_admin')

        # Non-leakage check: secret note text MUST NOT appear in lead/client/inquiry/CSV/public/AuditLog responses
        for url in (
            '/api/crm/leads/lead-won-1/',
            f'/api/crm/clients/{cli_id}/',
            '/api/inquiries/inq-cli-1/',
            '/api/inquiries/export-csv/',
            '/api/services/',
            '/api/portfolio/',
            '/api/audit-logs/',
        ):
            r = self.client.get(url)
            self.assertEqual(r.status_code, status.HTTP_200_OK)
            payload_str = r.content.decode('utf-8')
            self.assertNotIn(secret_text_lead, payload_str, f'Lead note leaked in {url}')
            self.assertNotIn(secret_text_client, payload_str, f'Old client note leaked in {url}')
            self.assertNotIn(edited_text_client, payload_str, f'Client note leaked in {url}')

    def test_private_notes_and_client_creation_rbac_enforced(self):
        self.client.force_authenticate(user=self.admin_user)
        cli = CRMClient.objects.create(
            id='cli-rbac',
            company_name='RBAC Co',
            contact_name='RBAC Contact',
            email='rbac@co.test',
        )
        lead_note = CRMPrivateNote.objects.create(
            id='note-lead-rbac', lead=self.won_lead, body='Secret lead note', author=self.admin_user, author_username='cli_admin'
        )
        cli_note = CRMPrivateNote.objects.create(
            id='note-cli-rbac', client=cli, body='Secret client note', author=self.admin_user, author_username='cli_admin'
        )

        # Viewer, non-staff, anonymous DENIED on ALL private note endpoints
        for user in (None, self.non_staff, self.viewer_user):
            self.client.force_authenticate(user=user)
            expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
            for method, url in (
                ('get', f'/api/crm/leads/{self.won_lead.id}/notes/'),
                ('post', f'/api/crm/leads/{self.won_lead.id}/notes/'),
                ('get', f'/api/crm/clients/{cli.id}/notes/'),
                ('post', f'/api/crm/clients/{cli.id}/notes/'),
                ('get', f'/api/crm/notes/{lead_note.id}/'),
                ('patch', f'/api/crm/notes/{lead_note.id}/'),
                ('get', f'/api/crm/notes/{cli_note.id}/'),
                ('patch', f'/api/crm/notes/{cli_note.id}/'),
            ):
                r = getattr(self.client, method)(url, {'body': 'Attempt'}, format='json')
                self.assertIn(r.status_code, expected, f'{user} got {r.status_code} on {method.upper()} {url}')

        # Delivery: allowed on CLIENT notes, DENIED on LEAD notes & creating/converting clients
        self.client.force_authenticate(user=self.delivery_user)
        self.assertEqual(self.client.get(f'/api/crm/clients/{cli.id}/notes/').status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.post(f'/api/crm/clients/{cli.id}/notes/', {'body': 'Delivery handoff note'}, format='json').status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(self.client.get(f'/api/crm/leads/{self.won_lead.id}/notes/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f'/api/crm/notes/{lead_note.id}/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.post('/api/crm/clients/', {'contact_name': 'X Y', 'email': 'xy@t.test'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(f'/api/crm/leads/{self.won_lead.id}/convert-to-client/').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_private_note_rejects_empty_and_noop_edit_skips_history(self):
        """Regression test: whitespace-only note rejected; identical edit doesn't bloat history."""
        self.client.force_authenticate(user=self.sales_user)
        bad = self.client.post(f'/api/crm/leads/{self.won_lead.id}/notes/', {'body': '   \t\n  '}, format='json')
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        created = self.client.post(f'/api/crm/leads/{self.won_lead.id}/notes/', {'body': 'Initial text'}, format='json')
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        nid = created.data['id']

        noop = self.client.patch(f'/api/crm/notes/{nid}/', {'body': 'Initial text'}, format='json')
        self.assertEqual(noop.status_code, status.HTTP_200_OK)
        self.assertEqual(noop.data['edit_history'], [])

        # DELETE is disallowed to preserve private note audit trail
        del_resp = self.client.delete(f'/api/crm/notes/{nid}/')
        self.assertEqual(del_resp.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
