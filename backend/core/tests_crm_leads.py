"""
Comprehensive tests for the CRM Leads module:
- Manual creation, edit, view, search, filters, sorting, pagination, pipeline summary
- All 7 stages (New, Contacted, Interested, Qualified, Proposal Sent, Won, Lost) & history
- Inquiry conversion with activity history & duplicate prevention
- Duplicate matching rules (exact email+company blocked, potential different-company requires confirmation, never auto-merges)
- Input validation (invalid email, empty required fields, invalid/negative budget, invalid stage, non-staff owner, XSS)
- Future-ready linked_deal_ref & linked_proposal_ref
- Server-side RBAC (anonymous, non-staff, delivery, viewer, sales, admin)

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from datetime import timedelta
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.models import AuditLog, CRMLead, CRMLeadActivity, Inquiry


class CRMLeadsModuleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(
            username='lead_nonstaff', email='nonstaff@example.test', password='Pw!1234567890', is_staff=False
        )
        self.admin_user = User.objects.create_user(
            username='lead_admin', email='admin@example.test', password='Pw!1234567890', is_staff=True
        )
        self.admin_user.groups.add(admin_grp)

        self.sales_user = User.objects.create_user(
            username='lead_sales', email='sales@example.test', password='Pw!1234567890', is_staff=True
        )
        self.sales_user.groups.add(sales_grp)

        self.delivery_user = User.objects.create_user(
            username='lead_delivery', email='delivery@example.test', password='Pw!1234567890', is_staff=True
        )
        self.delivery_user.groups.add(delivery_grp)

        self.viewer_user = User.objects.create_user(
            username='lead_viewer', email='viewer@example.test', password='Pw!1234567890', is_staff=True
        )
        self.viewer_user.groups.add(viewer_grp)

        self.inquiry = Inquiry.objects.create(
            id='inq-lead-src',
            name='Tariq Mahmood',
            email='tariq@millworks.test',
            phone='+92 300 5550101',
            company='MillWorks Pvt',
            country='Pakistan',
            service='Computer Vision & Camera AI',
            budget='$5,000 - $15,000',
            project_brief='Fabric quality inspection cameras.',
            source='Contact Page Form',
            status='New',
        )

    def test_manual_create_edit_view_and_activity_history(self):
        self.client.force_authenticate(user=self.sales_user)
        today = timezone.localdate()

        create_resp = self.client.post(
            '/api/crm/leads/',
            {
                'name': 'Maya Lin',
                'email': '  MAYA@AURA.TEST  ',
                'phone': '+1 415 555 0199',
                'company': 'Aura Tech',
                'country': 'United States',
                'service': 'AI Agents & AI Automations',
                'estimated_budget': '12500.50',
                'source': 'LinkedIn Outreach',
                'stage': 'New',
                'priority': 'High',
                'next_follow_up_date': (today + timedelta(days=3)).isoformat(),
                'notes': 'Initial discovery call scheduled.',
            },
            format='json',
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        lead_id = create_resp.data['id']
        self.assertEqual(create_resp.data['email'], 'maya@aura.test')
        self.assertEqual(create_resp.data['owner'], self.sales_user.id)
        self.assertEqual(len(create_resp.data['activities']), 1)
        self.assertEqual(create_resp.data['activities'][0]['action'], 'Lead Created')

        # Edit owner, follow-up date, budget & future deal/proposal references
        patch_resp = self.client.patch(
            f'/api/crm/leads/{lead_id}/',
            {
                'owner': self.admin_user.id,
                'estimated_budget': '15000.00',
                'next_follow_up_date': (today - timedelta(days=1)).isoformat(),
                'linked_deal_ref': 'deal-901',
                'linked_proposal_ref': 'prop-404',
            },
            format='json',
        )
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data['linked_deal_ref'], 'deal-901')
        self.assertEqual(patch_resp.data['linked_proposal_ref'], 'prop-404')
        actions = {a['action'] for a in patch_resp.data['activities']}
        self.assertTrue({'Owner Assigned', 'Budget Updated', 'Follow-Up Updated', 'Link Updated'}.issubset(actions))

        # Retrieve detail includes activities & valid WhatsApp link
        detail = self.client.get(f'/api/crm/leads/{lead_id}/')
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertTrue(detail.data['whatsapp_url'].startswith('https://wa.me/14155550199'))

    def test_all_seven_stages_and_history_logging(self):
        self.client.force_authenticate(user=self.sales_user)
        lead_resp = self.client.post(
            '/api/crm/leads/',
            {'name': 'Omar Farooq', 'email': 'omar@stages.test', 'company': 'Stages Co'},
            format='json',
        )
        lead_id = lead_resp.data['id']

        for st in ('Contacted', 'Interested', 'Qualified', 'Proposal Sent', 'Won', 'Lost'):
            payload = {'stage': st}
            if st == 'Lost':
                payload['lost_reason'] = 'Budget postponed'
            r = self.client.post(f'/api/crm/leads/{lead_id}/stage/', payload, format='json')
            self.assertEqual(r.status_code, status.HTTP_200_OK, f'Stage {st} failed')
            self.assertEqual(r.data['stage'], st)

        # Lost reason persisted
        self.assertEqual(CRMLead.objects.get(pk=lead_id).lost_reason, 'Budget postponed')

        # No-op same stage does not add duplicate activity
        before_cnt = CRMLeadActivity.objects.filter(lead_id=lead_id).count()
        noop = self.client.post(
            f'/api/crm/leads/{lead_id}/stage/',
            {'stage': 'Lost', 'lost_reason': 'Budget postponed'},
            format='json',
        )
        self.assertEqual(noop.status_code, status.HTTP_200_OK)
        self.assertEqual(CRMLeadActivity.objects.filter(lead_id=lead_id).count(), before_cnt)

        # Moving out of Lost clears lost_reason
        reopen = self.client.post(f'/api/crm/leads/{lead_id}/stage/', {'stage': 'Qualified'}, format='json')
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        self.assertEqual(reopen.data['lost_reason'], '')

        stage_events = CRMLeadActivity.objects.filter(lead_id=lead_id, action='Stage Changed')
        self.assertEqual(stage_events.count(), 7)
        self.assertTrue(AuditLog.objects.filter(action='CRM Lead Stage Changed').exists())

    def test_duplicate_prevention_rules_and_no_auto_merge(self):
        self.client.force_authenticate(user=self.sales_user)
        first = self.client.post(
            '/api/crm/leads/',
            {'name': 'Sara Ali', 'email': 'sara@corp.test', 'company': 'Corp  Alpha'},
            format='json',
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        # Exact normalized email + normalized company (case & extra spaces) -> 409 exact
        exact_dup = self.client.post(
            '/api/crm/leads/',
            {'name': 'Sara Ali Duplicate', 'email': 'SARA@corp.test', 'company': 'corp alpha'},
            format='json',
        )
        self.assertEqual(exact_dup.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(exact_dup.data['match_type'], 'exact')
        self.assertFalse(exact_dup.data['requires_confirmation'])
        self.assertEqual(CRMLead.objects.count(), 1)

        # Same email, DIFFERENT company/context -> 409 potential, requires confirmation, never auto-merges
        potential = self.client.post(
            '/api/crm/leads/',
            {'name': 'Sara Ali', 'email': 'sara@corp.test', 'company': 'Beta Ventures'},
            format='json',
        )
        self.assertEqual(potential.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(potential.data['match_type'], 'potential')
        self.assertTrue(potential.data['requires_confirmation'])
        self.assertEqual(CRMLead.objects.count(), 1)

        # Duplicate check endpoint reflects potential match cleanly
        chk = self.client.get('/api/crm/leads/check-duplicate/?email=sara@corp.test&company=Beta%20Ventures')
        self.assertEqual(chk.status_code, status.HTTP_200_OK)
        self.assertEqual(chk.data['match_type'], 'potential')

        # Explicit user confirmation creates separate record (no merge!)
        confirmed = self.client.post(
            '/api/crm/leads/',
            {
                'name': 'Sara Ali',
                'email': 'sara@corp.test',
                'company': 'Beta Ventures',
                'confirm_create_separate': True,
            },
            format='json',
        )
        self.assertEqual(confirmed.status_code, status.HTTP_201_CREATED)
        self.assertEqual(CRMLead.objects.count(), 2)

    def test_convert_inquiry_creates_one_lead_with_history_and_blocks_duplicates(self):
        self.client.force_authenticate(user=self.sales_user)

        r1 = self.client.post('/api/inquiries/inq-lead-src/convert-to-lead/')
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        lead_id = r1.data['lead']['id']

        r2 = self.client.post('/api/inquiries/inq-lead-src/convert-to-lead/')
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertTrue(r2.data['duplicate'])
        self.assertEqual(CRMLead.objects.count(), 1)

        # Conversion activity recorded
        acts = CRMLeadActivity.objects.filter(lead_id=lead_id, action='Converted from Inquiry')
        self.assertEqual(acts.count(), 1)

        # Original inquiry remains untouched
        self.inquiry.refresh_from_db()
        self.assertEqual(self.inquiry.status, 'New')
        self.assertEqual(self.inquiry.company, 'MillWorks Pvt')

    def test_search_filter_sort_pagination_and_pipeline_summary(self):
        self.client.force_authenticate(user=self.admin_user)
        today = timezone.localdate()

        CRMLead.objects.create(
            id='lead-a', name='Alpha Lead', email='a@t.test', company='Alpha',
            service='Web Development', estimated_budget='5000.00', stage='New',
            priority='High', owner=self.admin_user, next_follow_up_date=today - timedelta(days=2),
        )
        CRMLead.objects.create(
            id='lead-b', name='Beta Lead', email='b@t.test', company='Beta',
            service='AI Chatbots', estimated_budget='10000.00', stage='Qualified',
            priority='Urgent', owner=self.sales_user, next_follow_up_date=today + timedelta(days=5),
        )
        CRMLead.objects.create(
            id='lead-c', name='Gamma Lead', email='c@t.test', company='Gamma',
            service='Shopify', estimated_budget='2500.00', stage='Won',
            priority='Low', owner=None, next_follow_up_date=today - timedelta(days=5),
        )

        # Paginated list + pipeline summary
        resp = self.client.get('/api/crm/leads/?page=1&page_size=2&sort=-estimated_budget')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['count'], 3)
        self.assertEqual(resp.data['total_pages'], 2)
        self.assertEqual(resp.data['results'][0]['id'], 'lead-b')
        summary = resp.data['pipeline_summary']
        self.assertEqual(summary['total_leads'], 3)
        self.assertEqual(summary['total_estimated_budget'], '17500.00')
        # Won lead is excluded from overdue count
        self.assertEqual(summary['overdue_follow_ups'], 1)
        self.assertEqual(len(summary['stages']), 7)

        # Filter overdue excludes Won
        overdue = self.client.get('/api/crm/leads/?follow_up=overdue&page=1&page_size=10')
        self.assertEqual(overdue.data['count'], 1)
        self.assertEqual(overdue.data['results'][0]['id'], 'lead-a')

        # Filter unassigned
        unassigned = self.client.get('/api/crm/leads/?owner=unassigned&page=1&page_size=10')
        self.assertEqual(unassigned.data['count'], 1)
        self.assertEqual(unassigned.data['results'][0]['id'], 'lead-c')

        # Search by service
        search = self.client.get('/api/crm/leads/?q=Chatbots&page=1&page_size=10')
        self.assertEqual(search.data['count'], 1)
        self.assertEqual(search.data['results'][0]['id'], 'lead-b')

        # Invalid sort parameter handled safely
        bad_sort = self.client.get('/api/crm/leads/?sort=invalid_field&page=1&page_size=10')
        self.assertEqual(bad_sort.status_code, status.HTTP_200_OK)

    def test_validation_rejects_bad_inputs(self):
        self.client.force_authenticate(user=self.sales_user)

        for bad_payload, label in (
            ({}, 'empty payload'),
            ({'name': 'A', 'email': 'ok@example.test'}, 'short name'),
            ({'name': 'Valid Name', 'email': 'not-an-email'}, 'invalid email'),
            ({'name': 'Valid Name', 'email': 'ok@example.test', 'estimated_budget': '-100'}, 'negative budget'),
            ({'name': 'Valid Name', 'email': 'ok@example.test', 'estimated_budget': 'not-a-number'}, 'non-numeric budget'),
            ({'name': 'Valid Name', 'email': 'ok@example.test', 'stage': 'BogusStage'}, 'invalid stage'),
            ({'name': 'Valid Name', 'email': 'ok@example.test', 'owner': self.non_staff.id}, 'non-staff owner'),
        ):
            r = self.client.post('/api/crm/leads/', bad_payload, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}: {r.data}')

    def test_rbac_enforcement_for_leads_module(self):
        lead = CRMLead.objects.create(id='lead-rbac', name='RBAC Lead', email='rbac@test.test', stage='New')

        # Anonymous, non-staff, delivery blocked completely
        for user in (None, self.non_staff, self.delivery_user):
            self.client.force_authenticate(user=user)
            expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
            for method, url in (
                ('get', '/api/crm/leads/'),
                ('post', '/api/crm/leads/'),
                ('get', f'/api/crm/leads/{lead.id}/'),
                ('patch', f'/api/crm/leads/{lead.id}/'),
                ('post', f'/api/crm/leads/{lead.id}/stage/'),
                ('get', '/api/crm/leads/owners/'),
                ('get', '/api/crm/leads/check-duplicate/?email=a@b.test'),
            ):
                r = getattr(self.client, method)(url, {}, format='json')
                self.assertIn(r.status_code, expected, f'{user} got {r.status_code} on {method.upper()} {url}')

        # Viewer can read, cannot create/edit/change stage
        self.client.force_authenticate(user=self.viewer_user)
        self.assertEqual(self.client.get('/api/crm/leads/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(f'/api/crm/leads/{lead.id}/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/api/crm/leads/owners/').status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.post('/api/crm/leads/', {'name': 'Hack Lead', 'email': 'h@x.test'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.patch(f'/api/crm/leads/{lead.id}/', {'stage': 'Won'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(f'/api/crm/leads/{lead.id}/stage/', {'stage': 'Won'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_string_false_confirm_create_separate_does_not_bypass_dedup(self):
        """Regression test: bool('false') is True in Python; string 'false' must still return 409."""
        self.client.force_authenticate(user=self.sales_user)
        first = self.client.post(
            '/api/crm/leads/',
            {'name': 'Dup Check', 'email': 'dupcheck@corp.test', 'company': 'Company One'},
            format='json',
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        for falsy_val in ('false', 'False', '0', '', False, None):
            resp = self.client.post(
                '/api/crm/leads/',
                {
                    'name': 'Dup Check',
                    'email': 'dupcheck@corp.test',
                    'company': 'Company Two',
                    'confirm_create_separate': falsy_val,
                },
                format='json',
            )
            self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT, f'falsy={falsy_val!r} bypassed dedup')
        self.assertEqual(CRMLead.objects.count(), 1)

    def test_patch_noop_does_not_spam_history_and_clears_lost_reason(self):
        """Regression test: no-op PATCH skips activity log; leaving Lost via PATCH clears lost_reason."""
        self.client.force_authenticate(user=self.sales_user)
        created = self.client.post(
            '/api/crm/leads/',
            {'name': 'Noop Test', 'email': 'noop@test.test', 'company': 'Noop Co', 'stage': 'Lost', 'lost_reason': 'Price'},
            format='json',
        )
        lead_id = created.data['id']
        initial_count = CRMLeadActivity.objects.filter(lead_id=lead_id).count()

        # No-op patch with identical values must NOT create extra activity
        noop_resp = self.client.patch(
            f'/api/crm/leads/{lead_id}/',
            {'name': 'Noop Test', 'company': 'Noop Co', 'stage': 'Lost', 'lost_reason': 'Price'},
            format='json',
        )
        self.assertEqual(noop_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(CRMLeadActivity.objects.filter(lead_id=lead_id).count(), initial_count)

        # Moving out of Lost via PATCH clears lost_reason and logs Stage Changed
        reopen = self.client.patch(
            f'/api/crm/leads/{lead_id}/',
            {'stage': 'Interested'},
            format='json',
        )
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        self.assertEqual(reopen.data['lost_reason'], '')
        self.assertTrue(
            CRMLeadActivity.objects.filter(lead_id=lead_id, action='Stage Changed', new_value='Interested').exists()
        )

    def test_patch_duplicate_exact_email_company_blocked(self):
        """Regression test: editing email+company to collide with another lead returns 409."""
        self.client.force_authenticate(user=self.sales_user)
        self.client.post('/api/crm/leads/', {'name': 'One', 'email': 'one@ex.test', 'company': 'Shared Co'}, format='json')
        second = self.client.post('/api/crm/leads/', {'name': 'Two', 'email': 'two@ex.test', 'company': 'Other Co'}, format='json')
        r = self.client.patch(
            f'/api/crm/leads/{second.data["id"]}/',
            {'email': 'ONE@ex.test', 'company': '  shared  co  '},
            format='json',
        )
        self.assertEqual(r.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(r.data['match_type'], 'exact')

    def test_leads_list_constant_query_count_no_n_plus_1(self):
        """Regression test for e9acced: converted_client select_related prevents N+1 on leads list."""
        CRMLead.objects.bulk_create([
            CRMLead(id=f'lead-q-{i}', name=f'Q Lead {i}', email=f'q{i}@ex.test', owner=self.sales_user)
            for i in range(30)
        ])
        self.client.force_authenticate(user=self.admin_user)
        with self.assertNumQueries(6):
            r = self.client.get('/api/crm/leads/?page=1&page_size=25')
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(len(r.data['results']), 25)
