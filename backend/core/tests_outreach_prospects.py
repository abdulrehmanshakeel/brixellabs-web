"""
Tests for Outreach Prospects List, Detail Profile, Archive/Restore, CSV Mapping/Edge Cases,
Authorized CSV Export, Persistent Suppression, and Promote-to-Lead.
"""

import json
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.models import (
    CRMDeal,
    CRMLead,
    CRMPrivateNote,
    CRMTask,
    Inquiry,
    NewsletterSubscriber,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachSuppression,
)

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

    def test_prospect_crud_duplicate_score_and_archive_restore(self):
        self.client.force_authenticate(user=self.delivery_u)
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/').status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.viewer_u)
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/').status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.post('/api/crm/outreach/prospects/', {'email': 'a@b.test', 'full_name': 'A'}).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.client.force_authenticate(user=self.sales_u)
        # Invalid score rejected
        bad = self.client.post('/api/crm/outreach/prospects/', {'email': 'x@y.test', 'score': 150}, format='json')
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        r = self.client.post('/api/crm/outreach/prospects/', {
            'email': '  ALICE@Acme.TEST ',
            'first_name': 'Alice',
            'last_name': 'Khan',
            'company_name': 'Acme Studio',
            'website': 'https://www.acme.test',
            'country': 'Pakistan',
            'service_fit': 'AI Agents',
            'score': 82,
            'notes': 'Strong technical fit',
            'priority': 'High',
            'tags': 'AI, saas, ai',
        }, format='json')
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        pid = r.data['prospect']['id']
        self.assertEqual(r.data['prospect']['score'], 82)
        self.assertEqual(r.data['prospect']['service_fit'], 'AI Agents')

        # Duplicate 409
        self.assertEqual(
            self.client.post('/api/crm/outreach/prospects/', {'email': 'alice@acme.test'}, format='json').status_code,
            status.HTTP_409_CONFLICT,
        )

        # Archive hides from default active list; restore brings it back
        arch = self.client.post(f'/api/crm/outreach/prospects/{pid}/archive/')
        self.assertEqual(arch.status_code, status.HTTP_200_OK)
        self.assertTrue(arch.data['is_archived'])
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/').data['count'], 0)
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/?archived=true').data['count'], 1)

        rest = self.client.post(f'/api/crm/outreach/prospects/{pid}/restore/')
        self.assertEqual(rest.status_code, status.HTTP_200_OK)
        self.assertFalse(rest.data['is_archived'])
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/').data['count'], 1)

        # Sales cannot permanently delete
        self.assertEqual(self.client.delete(f'/api/crm/outreach/prospects/{pid}/').status_code, status.HTTP_403_FORBIDDEN)

    def test_search_filters_tabs_sort_and_full_profile(self):
        camp = OutreachCampaign.objects.create(name='Q1 AI', status='Active', daily_send_cap=25, owner=self.sales_u)
        seq = OutreachSequence.objects.create(name='Intro Seq', campaign=camp, owner=self.sales_u)
        lead = CRMLead.objects.create(id='lead-prof-1', name='Tariq Mahmood', email='tariq@lahore.test', owner=self.sales_u)
        CRMDeal.objects.create(id='deal-prof-1', lead=lead, title='AI Bot Deal', estimated_value=5000, currency='USD')
        CRMPrivateNote.objects.create(id='note-secret-1', lead=lead, body='CONFIDENTIAL INTERNAL MARGIN', author=self.sales_u, author_username='op_sales')

        p1 = OutreachProspect.objects.create(
            email='tariq@lahore.test', full_name='Tariq Mahmood', company_name='Lahore Tech',
            country='Pakistan', source='LinkedIn', stage='Replied', priority='Urgent',
            score=95, service_fit='AI Chatbot', owner=self.sales_u, linked_lead=lead,
            next_action='Send scope', next_action_at=timezone.now() - timedelta(hours=2),
        )
        p2 = OutreachProspect.objects.create(
            email='emma@london.test', full_name='Emma Hill', company_name='Thames Digital',
            country='UK', source='Manual Entry', stage='New', priority='Low', score=30,
        )
        OutreachCampaignMember.objects.create(campaign=camp, prospect=p1)
        OutreachSequenceEnrollment.objects.create(sequence=seq, campaign=camp, prospect=p1, current_step_order=1, status='Replied')
        CRMTask.objects.create(id='tsk-p1', title='Call Tariq', outreach_prospect=p1, assignee=self.sales_u)
        th = OutreachEmailThread.objects.create(provider='resend', subject='AI Chat', prospect=p1, has_reply=True)
        OutreachEmailMessage.objects.create(
            thread=th, prospect=p1, campaign=camp, direction='outbound',
            recipient_email='tariq@lahore.test', subject='Hello', delivery_status='delivered',
        )

        self.client.force_authenticate(user=self.sales_u)
        # Search by location
        sr = self.client.get('/api/crm/outreach/prospects/?q=Pakistan')
        self.assertEqual(sr.data['count'], 1)
        self.assertEqual(sr.data['results'][0]['id'], p1.id)

        # Quick tabs & campaign filter
        tr = self.client.get(f'/api/crm/outreach/prospects/?tab=replies&campaign={camp.id}')
        self.assertEqual(tr.data['count'], 1)
        self.assertEqual(tr.data['tab_counts']['needs_attention'], 1)

        # Sort by priority
        pr_sort = self.client.get('/api/crm/outreach/prospects/?sort=priority')
        self.assertEqual(pr_sort.data['results'][0]['id'], p1.id)

        # Full profile includes tasks, email timeline, campaign/sequence history, linked deal
        dr = self.client.get(f'/api/crm/outreach/prospects/{p1.id}/')
        self.assertEqual(dr.status_code, status.HTTP_200_OK)
        self.assertEqual(len(dr.data['tasks']), 1)
        self.assertEqual(len(dr.data['email_timeline']), 1)
        self.assertEqual(len(dr.data['campaign_history']), 1)
        self.assertEqual(len(dr.data['sequence_history']), 1)
        self.assertEqual(len(dr.data['linked_crm']['deals']), 1)

        # CSV export succeeds for sales, blocks delivery, neutralizes formula injection, never leaks CRMPrivateNote
        self.assertNotIn('CONFIDENTIAL INTERNAL MARGIN', str(dr.data))
        ex = self.client.get('/api/crm/outreach/prospects/export-csv/')
        self.assertEqual(ex.status_code, status.HTTP_200_OK)
        csv_text = ex.content.decode('utf-8')
        self.assertIn('tariq@lahore.test', csv_text)
        self.assertNotIn('CONFIDENTIAL INTERNAL MARGIN', csv_text)

        self.client.force_authenticate(user=self.delivery_u)
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/export-csv/').status_code, status.HTTP_403_FORBIDDEN)

    def test_csv_mapping_edge_cases_and_suppression(self):
        NewsletterSubscriber.objects.create(email='optout@example.test')
        Inquiry.objects.create(id='inq-csv-1', name='Existing', email='crmmatch@example.test', service='AI')
        self.client.post('/api/privacy/unsubscribe/', {'email': 'optout@example.test'}, format='json')

        self.client.force_authenticate(user=self.sales_u)
        # Empty file -> 400
        self.assertEqual(
            self.client.post('/api/crm/outreach/prospects/import-csv/', {'file': SimpleUploadedFile('empty.csv', b'', content_type='text/csv')}, format='multipart').status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        # Non-UTF8 -> 400
        self.assertEqual(
            self.client.post('/api/crm/outreach/prospects/import-csv/', {'file': SimpleUploadedFile('bad.csv', b'\xff\xfe\x00', content_type='text/csv')}, format='multipart').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Custom headers + formula injection payload
        csv_body = (
            "Work Email,Contact Name,Org,Region\n"
            "fresh@example.test,=CMD('x'),Fresh Co,USA\n"
            "FRESH@example.test,Dup,Fresh Co,USA\n"
            "optout@example.test,No Contact,OptOut Co,UK\n"
            "crmmatch@example.test,CRM Match,Match Co,PK\n"
            "bad-email,Bad,X,PK\n"
        ).encode('utf-8')

        # Step 1: inspect_only
        insp = self.client.post(
            '/api/crm/outreach/prospects/import-csv/',
            {'file': SimpleUploadedFile('leads.csv', csv_body, content_type='text/csv'), 'inspect_only': 'true'},
            format='multipart',
        )
        self.assertEqual(insp.status_code, status.HTTP_200_OK)
        self.assertIn('Work Email', insp.data['headers'])

        # Step 2: custom mapping dry-run + real import
        cmap = json.dumps({'email': 'Work Email', 'full_name': 'Contact Name', 'company_name': 'Org', 'country': 'Region'})
        real = self.client.post(
            '/api/crm/outreach/prospects/import-csv/',
            {'file': SimpleUploadedFile('leads.csv', csv_body, content_type='text/csv'), 'dry_run': 'false', 'column_map': cmap},
            format='multipart',
        )
        self.assertEqual(real.status_code, status.HTTP_200_OK)
        self.assertEqual(real.data['created'], 3)
        self.assertEqual(real.data['skipped_duplicate'], 1)
        self.assertEqual(real.data['skipped_invalid'], 1)
        self.assertEqual(real.data['flagged_suppressed'], 1)
        self.assertEqual(real.data['matched_crm'], 1)
        self.assertEqual(OutreachProspect.objects.get(email_normalized='optout@example.test').stage, 'Unsubscribed')
        # Export neutralizes formula cell
        ex = self.client.get('/api/crm/outreach/prospects/export-csv/?q=fresh@example.test')
        self.assertIn("'=CMD", ex.content.decode('utf-8'))

    def test_promote_to_lead_prevents_duplicates(self):
        self.client.force_authenticate(user=self.sales_u)
        p = OutreachProspect.objects.create(email='bob@beta.test', full_name='Bob Smith', company_name='Beta', source='Manual')
        r1 = self.client.post(f'/api/crm/outreach/prospects/{p.id}/promote-to-lead/', {}, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        r2 = self.client.post(f'/api/crm/outreach/prospects/{p.id}/promote-to-lead/', {}, format='json')
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertTrue(r2.data['duplicate'])
        self.assertEqual(CRMLead.objects.count(), 1)

    def test_same_company_multiple_contacts_and_missing_email(self):
        from core.models import OutreachCompany
        self.client.force_authenticate(user=self.sales_u)

        # Missing email rejected (400)
        miss = self.client.post('/api/crm/outreach/prospects/', {'full_name': 'No Email'}, format='json')
        self.assertEqual(miss.status_code, status.HTTP_400_BAD_REQUEST)

        # Two distinct contacts at same company with varying whitespace/case share ONE OutreachCompany
        r1 = self.client.post('/api/crm/outreach/prospects/', {
            'email': 'contact1@sharedco.test',
            'full_name': 'Contact One',
            'company_name': 'Shared   Co  Labs',
        }, format='json')
        r2 = self.client.post('/api/crm/outreach/prospects/', {
            'email': 'contact2@sharedco.test',
            'full_name': 'Contact Two',
            'company_name': 'shared co labs',
        }, format='json')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r1.data['prospect']['company_id'], r2.data['prospect']['company_id'])
        self.assertEqual(OutreachCompany.objects.filter(name_normalized='shared co labs').count(), 1)

    def test_csv_import_dry_run_batch_preloaded_no_n_plus_1(self):
        """Regression test for PERF-001: 200-row CSV dry-run uses constant SQL count (not 1,202 queries)."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        Inquiry.objects.create(id='inq-upper-1', name='Upper', email='Row10@Bulk.Test', service='AI')
        csv_lines = ['email,first_name,company_name'] + [
            f'row{i}@bulk.test,User{i},BulkCo{i}' for i in range(200)
        ]
        csv_file = SimpleUploadedFile('bulk200.csv', '\n'.join(csv_lines).encode('utf-8'), content_type='text/csv')
        self.client.force_authenticate(user=self.sales_u)

        with CaptureQueriesContext(connection) as ctx:
            r = self.client.post(
                '/api/crm/outreach/prospects/import-csv/',
                {'file': csv_file, 'dry_run': 'true'},
                format='multipart',
            )
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.data['created'], 200)
        self.assertEqual(r.data['matched_crm'], 1)
        self.assertLessEqual(len(ctx), 10, f'Expected <= 10 SQL queries for 200-row CSV dry-run, got {len(ctx)}')
