"""
Comprehensive tests for CRM Deals & Proposals:
- Create/edit deal linked to lead/client; reject unlinked deal, negative value, invalid currency
- Mark deal Won/Lost with closed_at, lost_reason, and activity history
- Real linked deals exposed on Client detail (no fake placeholders)
- Create draft proposal with v1 snapshot; export safe HTML with XSS escaping & CSP headers (no private notes)
- Send safety: unconfigured (503) and provider failure (502) NEVER mark proposal Sent; success locks v1 snapshot
- Versioning: editing a Sent proposal creates v2 (Draft) while preserving v1 verbatim
- Status transitions: reject Draft -> Accepted/Rejected/Pending; allow Sent -> Pending -> Accepted/Rejected; lock final states
- Strict RBAC: viewer read-only on deals & blocked on proposals; delivery/non-staff/anon blocked on both

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from unittest.mock import patch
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
from core.models import (
    CRMClient,
    CRMDeal,
    CRMDealActivity,
    CRMLead,
    CRMPrivateNote,
    CRMProposal,
    CRMProposalVersion,
)


class CRMDealsAndProposalsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(
            username='dp_nonstaff', email='nonstaff@example.test', password='Pw!1234567890', is_staff=False
        )
        self.admin_user = User.objects.create_user(
            username='dp_admin', email='admin@example.test', password='Pw!1234567890', is_staff=True
        )
        self.admin_user.groups.add(admin_grp)

        self.sales_user = User.objects.create_user(
            username='dp_sales', email='sales@example.test', password='Pw!1234567890', is_staff=True
        )
        self.sales_user.groups.add(sales_grp)

        self.delivery_user = User.objects.create_user(
            username='dp_delivery', email='delivery@example.test', password='Pw!1234567890', is_staff=True
        )
        self.delivery_user.groups.add(delivery_grp)

        self.viewer_user = User.objects.create_user(
            username='dp_viewer', email='viewer@example.test', password='Pw!1234567890', is_staff=True
        )
        self.viewer_user.groups.add(viewer_grp)

        self.lead = CRMLead.objects.create(
            id='lead-dp-1',
            name='Liam Chen',
            email='liam@apex.test',
            company='Apex AI',
            service='AI Chatbots',
            stage='Qualified',
            owner=self.sales_user,
        )
        self.crm_client = CRMClient.objects.create(
            id='cli-dp-1',
            company_name='Nova Retail',
            contact_name='Maya Patel',
            email='maya@nova.test',
            owner=self.sales_user,
        )
        # Attach a private note that must NEVER leak into exported proposals
        CRMPrivateNote.objects.create(
            id='note-dp-secret',
            lead=self.lead,
            body='ULTRA_SECRET_INTERNAL_MARGIN_NOTE',
            author=self.sales_user,
            author_username='dp_sales',
        )

    def test_deal_create_validation_edit_and_won_lost_outcomes(self):
        self.client.force_authenticate(user=self.sales_user)

        # Validation failures
        for bad, label in (
            ({'title': 'No Link', 'estimated_value': '1000.00', 'currency': 'USD'}, 'missing lead/client'),
            ({'title': 'X', 'lead': self.lead.id, 'estimated_value': '1000.00'}, 'short title'),
            ({'title': 'Neg', 'lead': self.lead.id, 'estimated_value': '-50.00', 'currency': 'USD'}, 'negative value'),
            ({'title': 'BadCur', 'lead': self.lead.id, 'estimated_value': '500.00', 'currency': 'ZZZ'}, 'invalid currency'),
            ({'title': 'BadVal', 'lead': self.lead.id, 'estimated_value': 'abc', 'currency': 'USD'}, 'non-numeric value'),
        ):
            r = self.client.post('/api/crm/deals/', bad, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}')

        # Valid deal linked to client
        d_resp = self.client.post(
            '/api/crm/deals/',
            {
                'title': 'Nova Headless Shopify Build',
                'client': self.crm_client.id,
                'service': 'Shopify Development',
                'scope': 'Custom theme + speed optimization',
                'estimated_value': '12000.00',
                'currency': 'GBP',
                'expected_close_date': '2027-01-30',
            },
            format='json',
        )
        self.assertEqual(d_resp.status_code, status.HTTP_201_CREATED)
        deal_id = d_resp.data['id']
        self.assertEqual(d_resp.data['currency'], 'GBP')

        # Client detail now surfaces this REAL deal in linked_modules['deals']
        cli_detail = self.client.get(f'/api/crm/clients/{self.crm_client.id}/')
        self.assertTrue(cli_detail.data['linked_modules']['deals']['ready'])
        self.assertEqual(len(cli_detail.data['linked_modules']['deals']['items']), 1)
        self.assertEqual(cli_detail.data['linked_modules']['deals']['items'][0]['id'], deal_id)
        # Sales role is restricted from viewing client invoice records
        self.assertTrue(cli_detail.data['linked_modules']['invoices']['restricted'])
        self.assertEqual(cli_detail.data['linked_modules']['invoices']['items'], [])

        # Edit value & stage
        patch = self.client.patch(f'/api/crm/deals/{deal_id}/', {'estimated_value': '14500.00', 'stage': 'Negotiation'}, format='json')
        self.assertEqual(patch.status_code, status.HTTP_200_OK)

        # Mark Lost then Won
        lost = self.client.post(f'/api/crm/deals/{deal_id}/lost/', {'lost_reason': 'Timing'}, format='json')
        self.assertEqual(lost.status_code, status.HTTP_200_OK)
        self.assertEqual(lost.data['stage'], 'Lost')
        self.assertEqual(lost.data['lost_reason'], 'Timing')
        self.assertIsNotNone(lost.data['closed_at'])

        won = self.client.post(f'/api/crm/deals/{deal_id}/won/')
        self.assertEqual(won.status_code, status.HTTP_200_OK)
        self.assertEqual(won.data['stage'], 'Won')
        self.assertEqual(won.data['lost_reason'], '')

        actions = set(CRMDealActivity.objects.filter(deal_id=deal_id).values_list('action', flat=True))
        self.assertTrue({'Deal Created', 'Stage Changed', 'Deal Lost', 'Deal Won'}.issubset(actions))

    @override_settings(
        RESEND_API_KEY='',
        BREVO_API_KEY='',
        EMAIL_HOST_USER='',
        EMAIL_HOST_PASSWORD='',
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    )
    def test_proposal_draft_export_and_unconfigured_send_stays_draft(self):
        self.client.force_authenticate(user=self.sales_user)
        deal = CRMDeal.objects.create(
            id='deal-prop-1', lead=self.lead, title='Apex Chatbot Deal',
            estimated_value='5000.00', currency='USD', owner=self.sales_user,
        )

        # Create proposal (auto-populates recipient from lead & creates v1)
        p_resp = self.client.post(
            '/api/crm/proposals/',
            {
                'deal': deal.id,
                'title': 'Chatbot Scope <script>alert(1)</script>',
                'currency': 'USD',
                'total_value': '5000.00',
                'summary': '24/7 WhatsApp & web assistant.',
                'scope_items': ['Bot flow design', 'API integration'],
            },
            format='json',
        )
        self.assertEqual(p_resp.status_code, status.HTTP_201_CREATED)
        pid = p_resp.data['id']
        self.assertEqual(p_resp.data['status'], 'Draft')
        self.assertEqual(p_resp.data['recipient_email'], 'liam@apex.test')
        self.assertEqual(p_resp.data['current_version'], 1)
        self.assertEqual(len(p_resp.data['versions']), 1)

        # Export HTML escapes XSS, attaches CSP, and NEVER leaks private notes
        exp = self.client.get(f'/api/crm/proposals/{pid}/export/?version=1')
        self.assertEqual(exp.status_code, status.HTTP_200_OK)
        self.assertIn("default-src 'none'", exp['Content-Security-Policy'])
        self.assertEqual(exp['X-Content-Type-Options'], 'nosniff')
        html = exp.content.decode('utf-8')
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertNotIn('&amp;lt;', html)
        self.assertIn('24/7 WhatsApp &amp; web assistant.', html)
        self.assertNotIn('&amp;amp;', html)
        self.assertNotIn('ULTRA_SECRET_INTERNAL_MARGIN_NOTE', html)

        # Cannot jump from Draft -> Accepted before sending
        bad_trans = self.client.post(f'/api/crm/proposals/{pid}/status/', {'status': 'Accepted'}, format='json')
        self.assertEqual(bad_trans.status_code, status.HTTP_400_BAD_REQUEST)

        # Sending when email is NOT configured returns 503 and KEEPS status='Draft'
        send_fail = self.client.post(f'/api/crm/proposals/{pid}/send/')
        self.assertEqual(send_fail.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(CRMProposal.objects.get(pk=pid).status, 'Draft')
        self.assertTrue(CRMDealActivity.objects.filter(deal=deal, action='Proposal Send Failed').exists())

    @override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY='')
    def test_proposal_send_failure_send_success_versioning_and_accept_reject(self):
        self.client.force_authenticate(user=self.sales_user)
        deal = CRMDeal.objects.create(
            id='deal-prop-2', client=self.crm_client, title='Nova Deal',
            estimated_value='8000.00', currency='USD', owner=self.sales_user,
        )
        p = self.client.post(
            '/api/crm/proposals/',
            {'deal': deal.id, 'title': 'Nova v1', 'currency': 'USD', 'total_value': '8000.00', 'summary': 'Original scope'},
            format='json',
        ).data
        pid = p['id']

        # Provider failure -> 502, remains Draft
        with patch('core.emails.send_mail_universal', return_value=False):
            fail_r = self.client.post(f'/api/crm/proposals/{pid}/send/')
            self.assertEqual(fail_r.status_code, status.HTTP_502_BAD_GATEWAY)
            self.assertEqual(CRMProposal.objects.get(pk=pid).status, 'Draft')

        # Provider success -> 200, Sent, v1 marked sent snapshot
        with patch('core.emails.send_mail_universal', return_value=True):
            ok_r = self.client.post(f'/api/crm/proposals/{pid}/send/')
            self.assertEqual(ok_r.status_code, status.HTTP_200_OK)
            self.assertEqual(ok_r.data['status'], 'Sent')
            self.assertIsNotNone(ok_r.data['sent_at'])
            v1 = CRMProposalVersion.objects.get(proposal_id=pid, version_number=1)
            self.assertTrue(v1.is_sent_snapshot)
            self.assertEqual(str(v1.total_value), '8000.00')

        # Editing a Sent proposal creates v2 (Draft) WITHOUT overwriting v1
        rev = self.client.patch(
            f'/api/crm/proposals/{pid}/',
            {'total_value': '9500.00', 'summary': 'Revised scope', 'change_note': 'Added analytics'},
            format='json',
        )
        self.assertEqual(rev.status_code, status.HTTP_200_OK)
        self.assertEqual(rev.data['current_version'], 2)
        self.assertEqual(rev.data['status'], 'Draft')
        v1.refresh_from_db()
        self.assertEqual(str(v1.total_value), '8000.00')
        self.assertEqual(v1.summary, 'Original scope')
        self.assertTrue(v1.is_sent_snapshot)

        # Re-send v2 -> Pending Response -> Accepted (then locked against edits)
        with patch('core.emails.send_mail_universal', return_value=True):
            self.assertEqual(self.client.post(f'/api/crm/proposals/{pid}/send/').status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.post(f'/api/crm/proposals/{pid}/status/', {'status': 'Pending Response'}, format='json').status_code,
            status.HTTP_200_OK,
        )
        acc = self.client.post(
            f'/api/crm/proposals/{pid}/status/',
            {'status': 'Accepted', 'response_note': 'Signed via email'},
            format='json',
        )
        self.assertEqual(acc.status_code, status.HTTP_200_OK)
        self.assertEqual(acc.data['status'], 'Accepted')
        self.assertIsNotNone(acc.data['responded_at'])

        # Editing finalized Accepted proposal MUST be rejected (400)
        locked_edit = self.client.patch(f'/api/crm/proposals/{pid}/', {'total_value': '1.00'}, format='json')
        self.assertEqual(locked_edit.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rbac_enforcement_for_deals_and_proposals(self):
        deal = CRMDeal.objects.create(
            id='deal-rbac', client=self.crm_client, title='RBAC Deal',
            estimated_value='3000.00', currency='USD', owner=self.sales_user,
        )
        prop = CRMProposal.objects.create(
            id='prop-rbac', deal=deal, title='RBAC Proposal',
            total_value='3000.00', currency='USD', recipient_email='maya@nova.test',
        )

        # Anonymous, non-staff, delivery blocked on BOTH Deals & Proposals
        for user in (None, self.non_staff, self.delivery_user):
            self.client.force_authenticate(user=user)
            expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
            for method, url in (
                ('get', '/api/crm/deals/'),
                ('post', '/api/crm/deals/'),
                ('get', f'/api/crm/deals/{deal.id}/'),
                ('post', f'/api/crm/deals/{deal.id}/won/'),
                ('get', '/api/crm/proposals/'),
                ('post', '/api/crm/proposals/'),
                ('get', f'/api/crm/proposals/{prop.id}/export/'),
                ('post', f'/api/crm/proposals/{prop.id}/send/'),
            ):
                r = getattr(self.client, method)(url, {}, format='json')
                self.assertIn(r.status_code, expected, f'{user} got {r.status_code} on {method.upper()} {url}')

        # Viewer: read-only on Deals, BLOCKED on Proposals
        self.client.force_authenticate(user=self.viewer_user)
        self.assertEqual(self.client.get('/api/crm/deals/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.post('/api/crm/deals/', {'title': 'X', 'client': self.crm_client.id, 'estimated_value': '1'}, format='json').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.post(f'/api/crm/deals/{deal.id}/won/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get('/api/crm/proposals/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f'/api/crm/proposals/{prop.id}/export/').status_code, status.HTTP_403_FORBIDDEN)

    def test_deal_create_closed_at_patch_won_clears_lost_reason_and_logs_metadata_edits(self):
        self.client.force_authenticate(user=self.sales_user)

        # Deal created directly in Won must populate closed_at
        won_new = self.client.post(
            '/api/crm/deals/',
            {'title': 'Direct Won Deal', 'client': self.crm_client.id, 'estimated_value': '2500.00', 'stage': 'Won'},
            format='json',
        )
        self.assertEqual(won_new.status_code, status.HTTP_201_CREATED)
        self.assertIsNotNone(won_new.data['closed_at'])

        # Mark Lost with reason, then PATCH to Won must clear lost_reason
        deal_id = won_new.data['id']
        self.assertEqual(
            self.client.post(f'/api/crm/deals/{deal_id}/lost/', {'lost_reason': 'Budget hold'}, format='json').status_code,
            status.HTTP_200_OK,
        )
        patched_won = self.client.patch(f'/api/crm/deals/{deal_id}/', {'stage': 'Won'}, format='json')
        self.assertEqual(patched_won.status_code, status.HTTP_200_OK)
        self.assertEqual(patched_won.data['lost_reason'], '')

        # Metadata-only edits (owner, service, scope, expected_close_date) log Deal Updated
        meta_patch = self.client.patch(
            f'/api/crm/deals/{deal_id}/',
            {'owner': self.admin_user.id, 'service': 'AI Agents', 'scope': 'Expanded scope', 'expected_close_date': '2027-02-15'},
            format='json',
        )
        self.assertEqual(meta_patch.status_code, status.HTTP_200_OK)
        latest = CRMDealActivity.objects.filter(deal_id=deal_id, action='Deal Updated').first()
        self.assertIsNotNone(latest)
        for token in ('owner', 'service', 'scope', 'expected close date'):
            self.assertIn(token, latest.summary)

    @override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY='')
    def test_proposal_reparent_blocked_noop_edit_and_export_version_integrity(self):
        self.client.force_authenticate(user=self.sales_user)
        deal_a = CRMDeal.objects.create(
            id='deal-ver-a', client=self.crm_client, title='Deal A',
            estimated_value='4000.00', currency='USD', owner=self.sales_user,
        )
        deal_b = CRMDeal.objects.create(
            id='deal-ver-b', lead=self.lead, title='Deal B',
            estimated_value='6000.00', currency='USD', owner=self.sales_user,
        )
        p = self.client.post(
            '/api/crm/proposals/',
            {'deal': deal_a.id, 'title': 'Versioned Proposal', 'currency': 'USD', 'total_value': '4000.00', 'summary': 'V1'},
            format='json',
        ).data
        pid = p['id']

        # Re-parenting proposal to another deal must be blocked
        reparent = self.client.patch(f'/api/crm/proposals/{pid}/', {'deal': deal_b.id}, format='json')
        self.assertEqual(reparent.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(CRMProposal.objects.get(pk=pid).deal_id, deal_a.id)

        # Failed send records last_send_error; then send succeeds
        with patch('core.emails.send_mail_universal', return_value=False):
            self.assertEqual(self.client.post(f'/api/crm/proposals/{pid}/send/').status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertTrue(CRMProposal.objects.get(pk=pid).last_send_error)

        with patch('core.emails.send_mail_universal', return_value=True):
            self.assertEqual(self.client.post(f'/api/crm/proposals/{pid}/send/').status_code, status.HTTP_200_OK)

        # No-op PATCH must NOT bump version or demote Sent back to Draft
        noop = self.client.patch(f'/api/crm/proposals/{pid}/', {'summary': 'V1'}, format='json')
        self.assertEqual(noop.status_code, status.HTTP_200_OK)
        self.assertEqual(noop.data['current_version'], 1)
        self.assertEqual(noop.data['status'], 'Sent')
        self.assertEqual(CRMProposalVersion.objects.filter(proposal_id=pid).count(), 1)

        # Real edit creates v2 (Draft) and preserves v1's Sent status in exported HTML
        rev = self.client.patch(f'/api/crm/proposals/{pid}/', {'summary': 'V2 updated', 'total_value': '4500.00'}, format='json')
        self.assertEqual(rev.status_code, status.HTTP_200_OK)
        self.assertEqual(rev.data['current_version'], 2)
        self.assertEqual(rev.data['status'], 'Draft')
        self.assertEqual(rev.data['last_send_error'], '')

        v1_html = self.client.get(f'/api/crm/proposals/{pid}/export/?version=1').content.decode('utf-8')
        v2_html = self.client.get(f'/api/crm/proposals/{pid}/export/?version=2').content.decode('utf-8')
        self.assertIn('<strong>Status:</strong> Sent', v1_html)
        self.assertIn('<strong>Status:</strong> Draft', v2_html)

        # Invalid/missing export version parameters fail explicitly (no silent fallback)
        self.assertEqual(self.client.get(f'/api/crm/proposals/{pid}/export/?version=abc').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get(f'/api/crm/proposals/{pid}/export/?version=0').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get(f'/api/crm/proposals/{pid}/export/?version=99').status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY='')
    def test_proposal_send_edge_cases_and_rejected_lock(self):
        self.client.force_authenticate(user=self.sales_user)
        deal = CRMDeal.objects.create(
            id='deal-edge', client=self.crm_client, title='Edge Deal',
            estimated_value='1500.00', currency='USD', owner=self.sales_user,
        )
        # Missing recipient email blocked on send
        p_no_email = CRMProposal.objects.create(
            id='prop-no-email', deal=deal, title='No Email',
            total_value='1500.00', currency='USD', recipient_email='',
        )
        self.assertEqual(self.client.post(f'/api/crm/proposals/{p_no_email.id}/send/').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(CRMProposal.objects.get(pk=p_no_email.id).status, 'Draft')

        # Send -> Reject -> lock edit and lock re-send
        p = self.client.post(
            '/api/crm/proposals/',
            {'deal': deal.id, 'title': 'Edge Proposal', 'total_value': '1500.00', 'currency': 'USD'},
            format='json',
        ).data
        pid = p['id']
        with patch('core.emails.send_mail_universal', return_value=True):
            self.assertEqual(self.client.post(f'/api/crm/proposals/{pid}/send/').status_code, status.HTTP_200_OK)
        rej = self.client.post(f'/api/crm/proposals/{pid}/status/', {'status': 'Rejected', 'response_note': 'Chose internal team'}, format='json')
        self.assertEqual(rej.status_code, status.HTTP_200_OK)
        self.assertEqual(rej.data['status'], 'Rejected')
        self.assertEqual(self.client.post(f'/api/crm/proposals/{pid}/send/').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.patch(f'/api/crm/proposals/{pid}/', {'total_value': '900.00'}, format='json').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.post(f'/api/crm/proposals/{pid}/status/', {'status': 'Accepted'}, format='json').status_code, status.HTTP_400_BAD_REQUEST)

    def test_proposal_revision_clears_stale_send_error_from_unconfigured_send(self):
        self.client.force_authenticate(user=self.sales_user)
        deal = CRMDeal.objects.create(
            id='deal-stale-err', client=self.crm_client, title='Stale Err Deal',
            estimated_value='2000.00', currency='USD', owner=self.sales_user,
        )
        p = self.client.post(
            '/api/crm/proposals/',
            {'deal': deal.id, 'title': 'Stale Err Prop', 'total_value': '2000.00', 'currency': 'USD'},
            format='json',
        ).data
        pid = p['id']
        with override_settings(RESEND_API_KEY='', BREVO_API_KEY='', EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD=''):
            self.assertEqual(self.client.post(f'/api/crm/proposals/{pid}/send/').status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertTrue(CRMProposal.objects.get(pk=pid).last_send_error)
        rev = self.client.patch(f'/api/crm/proposals/{pid}/', {'summary': 'Updated draft'}, format='json')
        self.assertEqual(rev.status_code, status.HTTP_200_OK)
        self.assertEqual(rev.data['last_send_error'], '')
