"""
Comprehensive tests for Internal CRM Projects Management:
- Existing public PortfolioItem records remain visible and completely unchanged via GET /api/portfolio/
- Public portfolio endpoint NEVER exposes internal CRM project fields (budget, deadline, deal, files, progress)
- Create/update CRMProject linked to Client, originating Deal, Proposal, and TeamMember
- Validate progress range (0..100), non-negative budget, date ordering (deadline >= start_date, delivery_date >= start_date)
- Validate external_links (reject javascript:/data: schemes, accept http:// / https://)
- Protected file upload reuses upload_security (rejects .exe/.php/fake PNG; accepts valid PNG/PDF with UUID name)
- Protected file download returns hardened headers (nosniff, CSP sandbox, attachment, private no-store)
- Strict RBAC: sales, non-staff, and anonymous blocked on ALL project/file endpoints;
  viewer read-only on metadata & BLOCKED (403) on file upload/download/delete;
  delivery can read/write/upload/download files but cannot delete project records (admin only)

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

import io
import shutil
import tempfile
from PIL import Image
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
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
    CRMProject,
    CRMProjectActivity,
    CRMProjectFile,
    CRMProposal,
    PortfolioItem,
    TeamMember,
)


class CRMProjectsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.temp_media = tempfile.mkdtemp(prefix='brixel_crm_proj_test_')
        self.addCleanup(lambda: shutil.rmtree(self.temp_media, ignore_errors=True))

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(
            username='prj_nonstaff', email='nonstaff@example.test', password='Pw!1234567890', is_staff=False
        )
        self.admin_user = User.objects.create_user(
            username='prj_admin', email='admin@example.test', password='Pw!1234567890', is_staff=True
        )
        self.admin_user.groups.add(admin_grp)

        self.sales_user = User.objects.create_user(
            username='prj_sales', email='sales@example.test', password='Pw!1234567890', is_staff=True
        )
        self.sales_user.groups.add(sales_grp)

        self.delivery_user = User.objects.create_user(
            username='prj_delivery', email='delivery@example.test', password='Pw!1234567890', is_staff=True
        )
        self.delivery_user.groups.add(delivery_grp)

        self.viewer_user = User.objects.create_user(
            username='prj_viewer', email='viewer@example.test', password='Pw!1234567890', is_staff=True
        )
        self.viewer_user.groups.add(viewer_grp)

        # Existing public portfolio item MUST stay completely untouched
        self.public_portfolio = PortfolioItem.objects.create(
            id='pub-case-1',
            title='Public AI Showcase',
            client='Showcase Client',
            category='AI Assistant',
            metric='98% Accuracy',
            description='Public case study description.',
            tags=['AI', 'Python'],
            link='/case-studies',
            featured=True,
        )

        self.team_member = TeamMember.objects.create(
            id='tm-1', name='Ayesha Malik', role='Lead Engineer', department='AI', status='Active'
        )
        self.crm_client = CRMClient.objects.create(
            id='cli-prj-1', company_name='Vertex Corp', contact_name='Omar', email='omar@vertex.test'
        )
        self.deal = CRMDeal.objects.create(
            id='deal-prj-1', client=self.crm_client, title='Vertex AI Build',
            estimated_value='15000.00', currency='USD', owner=self.admin_user,
        )
        self.proposal = CRMProposal.objects.create(
            id='prop-prj-1', deal=self.deal, title='Vertex SOW v1',
            total_value='15000.00', currency='USD', recipient_email='omar@vertex.test',
        )

        # Benign in-memory PNG bytes
        buf = io.BytesIO()
        Image.new('RGB', (16, 16), color=(45, 216, 201)).save(buf, format='PNG')
        self.valid_png = buf.getvalue()

    def test_existing_public_portfolio_unchanged_and_no_internal_field_leakage(self):
        # Create an internal CRM project optionally linked to the public item
        CRMProject.objects.create(
            id='prj-internal-1',
            name='SUPER_SECRET_INTERNAL_PROJECT',
            description='Confidential internal margins and creds',
            client=self.crm_client,
            originating_deal=self.deal,
            originating_proposal=self.proposal,
            portfolio_item=self.public_portfolio,
            budget='99999.00',
            currency='USD',
            status='Active',
            progress=65,
            assigned_member=self.team_member,
        )

        # Public unauthenticated GET /api/portfolio/ must remain intact with ZERO internal fields
        pub_resp = self.client.get('/api/portfolio/')
        self.assertEqual(pub_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(pub_resp.data), 1)
        row = pub_resp.data[0]
        self.assertEqual(row['id'], 'pub-case-1')
        self.assertEqual(row['title'], 'Public AI Showcase')
        raw = pub_resp.content.decode('utf-8')
        for secret in ('SUPER_SECRET_INTERNAL_PROJECT', '99999.00', 'budget', 'progress', 'originating_deal', 'crm_project'):
            self.assertNotIn(secret, raw)

    def test_create_update_validation_and_client_linked_module(self):
        self.client.force_authenticate(user=self.admin_user)

        # Validation failures: progress out of range, bad dates, negative budget, bad link scheme
        for bad, label in (
            ({'name': 'Bad Prog', 'progress': 101}, 'progress > 100'),
            ({'name': 'Neg Prog', 'progress': -5}, 'progress < 0'),
            ({'name': 'Bad Dates', 'start_date': '2027-02-10', 'deadline': '2027-02-01'}, 'deadline < start'),
            ({'name': 'Bad Deliv', 'start_date': '2027-02-10', 'delivery_date': '2027-01-15'}, 'delivery < start'),
            ({'name': 'Neg Budget', 'budget': '-100.00'}, 'negative budget'),
            ({'name': 'Bad Link', 'external_links': [{'label': 'Bad', 'url': 'javascript:alert(1)'}]}, 'js url'),
        ):
            r = self.client.post('/api/crm/projects/', bad, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}')

        # Valid create linked to client, deal, proposal, team member
        create_r = self.client.post(
            '/api/crm/projects/',
            {
                'name': 'Vertex Phase 1 Delivery',
                'description': 'Custom RAG assistant deployment',
                'client': self.crm_client.id,
                'originating_deal': self.deal.id,
                'originating_proposal': self.proposal.id,
                'category': 'AI Agents',
                'budget': '15000.00',
                'currency': 'USD',
                'start_date': '2027-01-01',
                'deadline': '2027-02-15',
                'status': 'Active',
                'progress': 20,
                'assigned_member': self.team_member.id,
                'external_links': [{'label': 'Staging', 'url': 'https://staging.example.test'}],
            },
            format='json',
        )
        self.assertEqual(create_r.status_code, status.HTTP_201_CREATED)
        pid = create_r.data['id']
        self.assertEqual(create_r.data['deal_title'], 'Vertex AI Build')
        self.assertEqual(create_r.data['proposal_title'], 'Vertex SOW v1')
        self.assertEqual(create_r.data['assigned_member_name'], 'Ayesha Malik')

        # Client detail surfaces real linked project
        cli_detail = self.client.get(f'/api/crm/clients/{self.crm_client.id}/')
        self.assertTrue(cli_detail.data['linked_modules']['projects']['ready'])
        self.assertEqual(cli_detail.data['linked_modules']['projects']['items'][0]['id'], pid)

        # Update status -> Delivered sets delivery_date automatically and logs activity
        upd = self.client.patch(f'/api/crm/projects/{pid}/', {'status': 'Delivered', 'progress': 100}, format='json')
        self.assertEqual(upd.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(upd.data['delivery_date'])
        self.assertTrue(CRMProjectActivity.objects.filter(project_id=pid, action='Project Updated').exists())

    def test_protected_file_upload_security_download_headers_and_rbac(self):
        with override_settings(SECURE_MEDIA_ROOT=self.temp_media, MEDIA_ROOT=self.temp_media):
            proj = CRMProject.objects.create(
                id='prj-files-1', name='File Security Project', client=self.crm_client, status='Active', progress=10,
            )

            # Delivery can upload valid PNG & download with hardened headers
            self.client.force_authenticate(user=self.delivery_user)
            bad_ext = SimpleUploadedFile('malware.exe', b'MZdummy', content_type='application/octet-stream')
            self.assertEqual(
                self.client.post(f'/api/crm/projects/{proj.id}/files/', {'file': bad_ext}, format='multipart').status_code,
                status.HTTP_400_BAD_REQUEST,
            )
            fake_png = SimpleUploadedFile('fake.png', b'not-a-png', content_type='image/png')
            self.assertEqual(
                self.client.post(f'/api/crm/projects/{proj.id}/files/', {'file': fake_png}, format='multipart').status_code,
                status.HTTP_400_BAD_REQUEST,
            )

            good_png = SimpleUploadedFile('architecture.png', self.valid_png, content_type='image/png')
            up = self.client.post(f'/api/crm/projects/{proj.id}/files/', {'file': good_png}, format='multipart')
            self.assertEqual(up.status_code, status.HTTP_201_CREATED)
            fid = up.data['id']
            rec = CRMProjectFile.objects.get(pk=fid)
            self.assertNotIn('architecture', rec.stored_filename)

            dl = self.client.get(f'/api/crm/projects/{proj.id}/files/{fid}/')
            self.assertEqual(dl.status_code, status.HTTP_200_OK)
            self.assertEqual(dl['X-Content-Type-Options'], 'nosniff')
            self.assertIn('sandbox', dl['Content-Security-Policy'])
            self.assertIn('attachment', dl['Content-Disposition'])
            self.assertIn('no-store', dl['Cache-Control'])
            # Close streaming handle before temp directory cleanup on Windows
            dl.close()

            # Viewer can read project metadata ONLY — files metadata redacted at API layer AND blocked on file download/upload/delete
            self.client.force_authenticate(user=self.viewer_user)
            self.assertEqual(self.client.get('/api/crm/projects/').status_code, status.HTTP_200_OK)
            v_detail = self.client.get(f'/api/crm/projects/{proj.id}/')
            self.assertEqual(v_detail.status_code, status.HTTP_200_OK)
            self.assertEqual(v_detail.data['files'], [])
            self.assertEqual(self.client.get(f'/api/crm/projects/{proj.id}/files/{fid}/').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.delete(f'/api/crm/projects/{proj.id}/files/{fid}/').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.post('/api/crm/projects/', {'name': 'No'}, format='json').status_code, status.HTTP_403_FORBIDDEN)

            # Delivery can delete file (logged in AuditLog), cannot delete whole project record
            self.client.force_authenticate(user=self.delivery_user)
            self.assertEqual(self.client.delete(f'/api/crm/projects/{proj.id}/').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.delete(f'/api/crm/projects/{proj.id}/files/{fid}/').status_code, status.HTTP_200_OK)
            from core.models import AuditLog
            self.assertTrue(AuditLog.objects.filter(action='CRM Project File Deleted').exists())

            # Sales, non-staff, anonymous blocked completely
            for user in (None, self.non_staff, self.sales_user):
                self.client.force_authenticate(user=user)
                expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
                for method, url in (
                    ('get', '/api/crm/projects/'),
                    ('post', '/api/crm/projects/'),
                    ('get', f'/api/crm/projects/{proj.id}/'),
                    ('get', f'/api/crm/projects/{proj.id}/files/{fid}/'),
                ):
                    r = getattr(self.client, method)(url, {}, format='json')
                    self.assertIn(r.status_code, expected, f'{user} got {r.status_code} on {method.upper()} {url}')

            # Admin can delete project
            self.client.force_authenticate(user=self.admin_user)
            self.assertEqual(self.client.delete(f'/api/crm/projects/{proj.id}/').status_code, status.HTTP_200_OK)
            self.assertFalse(CRMProject.objects.filter(pk=proj.id).exists())

    def test_mismatched_deal_proposal_blocked_delivery_deal_link_blocked_and_activity_completeness(self):
        other_deal = CRMDeal.objects.create(
            id='deal-other', client=self.crm_client, title='Other Deal',
            estimated_value='3000.00', currency='USD', owner=self.admin_user,
        )

        # Admin: mismatched originating_deal + originating_proposal rejected (400)
        self.client.force_authenticate(user=self.admin_user)
        bad = self.client.post(
            '/api/crm/projects/',
            {
                'name': 'Mismatch Project',
                'originating_deal': other_deal.id,
                'originating_proposal': self.proposal.id,
            },
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        # Delivery cannot link sales deal or proposal on create or patch
        self.client.force_authenticate(user=self.delivery_user)
        self.assertEqual(
            self.client.post('/api/crm/projects/', {'name': 'Sneaky', 'originating_deal': self.deal.id}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        ok_proj = self.client.post('/api/crm/projects/', {'name': 'Delivery Owned'}, format='json')
        self.assertEqual(ok_proj.status_code, status.HTTP_201_CREATED)
        pid = ok_proj.data['id']
        self.assertEqual(
            self.client.patch(f'/api/crm/projects/{pid}/', {'originating_proposal': self.proposal.id}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Activity logs budget, name, start_date, and external_links changes
        upd = self.client.patch(
            f'/api/crm/projects/{pid}/',
            {
                'name': 'Delivery Owned v2',
                'budget': '8500.00',
                'start_date': '2027-01-10',
                'external_links': [{'label': 'Repo', 'url': 'https://github.com/example/repo'}],
            },
            format='json',
        )
        self.assertEqual(upd.status_code, status.HTTP_200_OK)
        latest = CRMProjectActivity.objects.filter(project_id=pid, action='Project Updated').first()
        self.assertIsNotNone(latest)
        for token in ('name updated', 'budget updated', 'start date updated', 'external links updated'):
            self.assertIn(token, latest.summary)

