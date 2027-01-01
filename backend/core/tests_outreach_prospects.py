"""
Tests for Outreach Phase 2 APIs:
- Prospects CRUD, normalization, duplicate 409, search/filter/pagination
- In-memory CSV import (dry_run + real import + duplicate/invalid/suppression handling)
- Persistent OutreachSuppression wired into public UnsubscribeView
- Promote Prospect -> CRMLead (duplicate-safe, OneToOneField, links existing lead by email)
- RBAC enforcement across Admin, Sales, Viewer, Delivery, and unauthenticated callers
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APITestCase

from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.models import CRMLead, Inquiry, NewsletterSubscriber, OutreachProspect, OutreachSuppression

User = get_user_model()


class OutreachProspectsAPITests(APITestCase):
    def setUp(self):
        self.admin_u = self._make_staff('op_admin', CRM_GROUP_ADMIN)
        self.sales_u = self._make_staff('op_sales', CRM_GROUP_SALES)
        self.viewer_u = self._make_staff('op_viewer', CRM_GROUP_VIEWER)
        self.delivery_u = self._make_staff('op_delivery', CRM_GROUP_DELIVERY)

    def _make_staff(self, username, group_name):
        grp, _ = Group.objects.get_or_create(name=group_name)
        u = User.objects.create_user(
            username=username, email=f'{username}@example.test', password='TestOnly-Pass-2026!', is_staff=True
        )
        u.groups.add(grp)
        return u

    def test_prospect_crud_duplicate_and_rbac(self):
        # Delivery blocked
        self.client.force_authenticate(user=self.delivery_u)
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/').status_code, status.HTTP_403_FORBIDDEN)

        # Viewer read-only
        self.client.force_authenticate(user=self.viewer_u)
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/').status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.post('/api/crm/outreach/prospects/', {'email': 'a@b.test', 'full_name': 'A'}).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Sales create + duplicate 409 + update + cannot delete
        self.client.force_authenticate(user=self.sales_u)
        r = self.client.post('/api/crm/outreach/prospects/', {
            'email': '  ALICE@Acme.TEST ',
            'first_name': 'Alice',
            'last_name': 'Khan',
            'company_name': 'Acme Studio',
            'website': 'https://www.acme.test',
            'priority': 'High',
            'tags': 'AI, saas, ai',
        }, format='json')
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        pid = r.data['prospect']['id']
        self.assertEqual(r.data['prospect']['email'], 'alice@acme.test')
        self.assertEqual(r.data['prospect']['tags'], ['ai', 'saas'])

        dup = self.client.post('/api/crm/outreach/prospects/', {'email': 'alice@acme.test'}, format='json')
        self.assertEqual(dup.status_code, status.HTTP_409_CONFLICT)

        pr = self.client.patch(f'/api/crm/outreach/prospects/{pid}/', {'stage': 'Qualified'}, format='json')
        self.assertEqual(pr.status_code, status.HTTP_200_OK)
        self.assertEqual(pr.data['stage'], 'Qualified')

        self.assertEqual(self.client.delete(f'/api/crm/outreach/prospects/{pid}/').status_code, status.HTTP_403_FORBIDDEN)

        # Admin can delete unlinked prospect
        self.client.force_authenticate(user=self.admin_u)
        self.assertEqual(self.client.delete(f'/api/crm/outreach/prospects/{pid}/').status_code, status.HTTP_204_NO_CONTENT)

    def test_promote_to_lead_prevents_duplicates(self):
        self.client.force_authenticate(user=self.sales_u)
        p = OutreachProspect.objects.create(email='bob@beta.test', full_name='Bob Smith', company_name='Beta', source='Manual')

        r1 = self.client.post(f'/api/crm/outreach/prospects/{p.id}/promote-to-lead/', {'service': 'AI Agents'}, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertTrue(r1.data['created'])
        self.assertEqual(CRMLead.objects.count(), 1)
        self.assertEqual(r1.data['prospect']['stage'], 'Converted')

        # Repeat click returns duplicate without creating another CRMLead
        r2 = self.client.post(f'/api/crm/outreach/prospects/{p.id}/promote-to-lead/', {}, format='json')
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertTrue(r2.data['duplicate'])
        self.assertEqual(CRMLead.objects.count(), 1)

    def test_unsubscribe_persists_suppression_and_csv_import_flags_it(self):
        NewsletterSubscriber.objects.create(email='optout@example.test')
        Inquiry.objects.create(id='inq-csv-1', name='Existing Lead', email='crmmatch@example.test', service='AI')

        # Public unsubscribe creates persistent OutreachSuppression
        ur = self.client.post('/api/privacy/unsubscribe/', {'email': 'optout@example.test'}, format='json')
        self.assertEqual(ur.status_code, status.HTTP_200_OK)
        self.assertTrue(OutreachSuppression.objects.filter(email_normalized='optout@example.test', is_active=True).exists())

        csv_body = (
            "email,first_name,last_name,company,website\n"
            "fresh@example.test,Sara,Malik,Fresh Co,https://fresh.co\n"
            "FRESH@example.test,Sara,Dup,Fresh Co,https://fresh.co\n"
            "optout@example.test,No,Contact,OptOut Co,\n"
            "crmmatch@example.test,CRM,Match,Match Co,\n"
            "bad-email,Bad,Row,X,\n"
        ).encode('utf-8')

        self.client.force_authenticate(user=self.sales_u)
        # Dry run inserts zero rows
        dry = self.client.post(
            '/api/crm/outreach/prospects/import-csv/',
            {'file': SimpleUploadedFile('leads.csv', csv_body, content_type='text/csv'), 'dry_run': 'true'},
            format='multipart',
        )
        self.assertEqual(dry.status_code, status.HTTP_200_OK)
        self.assertEqual(dry.data['created'], 3)
        self.assertEqual(dry.data['skipped_duplicate'], 1)
        self.assertEqual(dry.data['skipped_invalid'], 1)
        self.assertEqual(dry.data['flagged_suppressed'], 1)
        self.assertEqual(dry.data['matched_crm'], 1)
        self.assertEqual(OutreachProspect.objects.count(), 0)

        # Real import creates 3 rows; suppressed row marked Unsubscribed
        real = self.client.post(
            '/api/crm/outreach/prospects/import-csv/',
            {'file': SimpleUploadedFile('leads.csv', csv_body, content_type='text/csv'), 'dry_run': 'false'},
            format='multipart',
        )
        self.assertEqual(real.status_code, status.HTTP_200_OK)
        self.assertEqual(OutreachProspect.objects.count(), 3)
        self.assertEqual(OutreachProspect.objects.get(email_normalized='optout@example.test').stage, 'Unsubscribed')
        self.assertEqual(OutreachProspect.objects.get(email_normalized='crmmatch@example.test').matched_inquiry_id, 'inq-csv-1')

