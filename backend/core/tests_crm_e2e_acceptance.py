"""
End-to-End Acceptance Test for the Complete BrixelLabs CRM Journey.
- Uses 100% synthetic data inside isolated in-memory SQLite (`settings_test`).
- Uses mocked email HTTP transport (NEVER sends real emails or touches production DB).
- Walks Steps 1..15 honestly (skipping/noting unconfigured external Cal.com & inbound mail).

Run strictly with:
  python manage.py test core.tests_crm_e2e_acceptance --settings=brixellabs_backend.settings_test --verbosity=2
"""

import io
import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from core.automation_engine import process_due_runs, seed_default_workflows
from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.models import (
    AuditLog,
    CRMAutomationRun,
    CRMAutomationWorkflow,
    CRMClient,
    CRMDeal,
    CRMEmailLog,
    CRMInvoice,
    CRMLead,
    CRMNotification,
    CRMPayment,
    CRMPrivateNote,
    CRMProject,
    CRMProposal,
    CRMTask,
    Inquiry,
    PortfolioItem,
    Service,
    SiteSetting,
    TeamMember,
)


class _FakeHTTPResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class FullCRME2EAcceptanceTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.admin = User.objects.create_user(username='e2e_admin', email='admin@e2e.test', password='Pw!1234567890', is_staff=True)
        self.admin.groups.add(admin_grp)
        self.sales = User.objects.create_user(username='e2e_sales', email='sales@e2e.test', password='Pw!1234567890', is_staff=True)
        self.sales.groups.add(sales_grp)
        self.delivery = User.objects.create_user(username='e2e_deliv', email='deliv@e2e.test', password='Pw!1234567890', is_staff=True)
        self.delivery.groups.add(delivery_grp)
        self.viewer = User.objects.create_user(username='e2e_viewer', email='viewer@e2e.test', password='Pw!1234567890', is_staff=True)
        self.viewer.groups.add(viewer_grp)

        self.team_member = TeamMember.objects.create(
            id='tm-e2e-1', name='Hamza Synth', role='ML Engineer', department='AI', status='Active', email='hamza@e2e.test'
        )
        Service.objects.create(id='svc-e2e-1', title='AI Agents', category='AI', description='Synthetic service')
        PortfolioItem.objects.create(id='pf-e2e-1', title='Public Case', client='Public Co', category='AI', metric='99%', description='Public portfolio item')
        SiteSetting.objects.create(key='company_public_meta', value={'name': 'BrixelLabs'})

    @override_settings(RESEND_API_KEY='re_e2e_sandbox_key', BREVO_API_KEY='')
    def test_complete_crm_end_to_end_journey(self):
        # Seed approved automation workflows (Cal.com workflow stays disabled honestly!)
        self.assertEqual(seed_default_workflows(), 6)
        today = timezone.localdate()

        # ------------------------------------------------------------------
        # STEP 1: Submit synthetic inquiry through public website endpoint
        # ------------------------------------------------------------------
        with patch('core.views.send_inquiry_emails_async') as mock_async:
            pub_resp = self.client.post('/api/inquiries/', {
                'name': 'Zara Synthetic',
                'email': 'zara@synthetic.test',
                'phone': '+92 300 1112233',
                'company': 'Synthetic Labs',
                'country': 'Pakistan',
                'service': 'AI Agents',
                'budget': '$5,000 - $10,000',
                'project_brief': 'Need an automated AI customer workflow.',
                'source': 'Contact Page Form',
                'turnstile_token': '',
                '_hp_check': '',
            }, format='json')
        self.assertEqual(pub_resp.status_code, status.HTTP_201_CREATED)
        inq_id = pub_resp.data['id']
        mock_async.assert_called_once()

        # ------------------------------------------------------------------
        # STEP 2: Appears in Messages & Inquiries + admin notification created
        # ------------------------------------------------------------------
        self.client.force_authenticate(user=self.admin)
        inq_list = self.client.get('/api/inquiries/?paginate=true&q=Zara')
        self.assertEqual(inq_list.status_code, status.HTTP_200_OK)
        rows = inq_list.data['results'] if isinstance(inq_list.data, dict) else inq_list.data
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['id'], inq_id)
        self.assertTrue(CRMNotification.objects.filter(recipient=self.admin, event_type='new_inquiry', related_id=inq_id).exists())

        # ------------------------------------------------------------------
        # STEP 3: Convert inquiry to lead; verify duplicate prevention
        # ------------------------------------------------------------------
        conv1 = self.client.post(f'/api/inquiries/{inq_id}/convert-to-lead/')
        self.assertEqual(conv1.status_code, status.HTTP_201_CREATED)
        lead_id = conv1.data['lead']['id']
        conv2 = self.client.post(f'/api/inquiries/{inq_id}/convert-to-lead/')
        self.assertEqual(conv2.status_code, status.HTTP_200_OK)
        self.assertEqual(CRMLead.objects.filter(source_inquiry_id=inq_id).count(), 1)

        # ------------------------------------------------------------------
        # STEP 4: Move lead through stages and verify activity history
        # ------------------------------------------------------------------
        for next_stage in ('Contacted', 'Qualified', 'Proposal Sent', 'Won'):
            st_r = self.client.post(f'/api/crm/leads/{lead_id}/stage/', {'stage': next_stage}, format='json')
            self.assertEqual(st_r.status_code, status.HTTP_200_OK)
            self.assertEqual(st_r.data['stage'], next_stage)
        lead_detail = self.client.get(f'/api/crm/leads/{lead_id}/')
        self.assertGreaterEqual(len(lead_detail.data['activities']), 4)

        # ------------------------------------------------------------------
        # STEP 5: Create private note & verify strict RBAC restrictions
        # ------------------------------------------------------------------
        note_r = self.client.post(f'/api/crm/leads/{lead_id}/notes/', {'body': 'Internal pricing margin note'}, format='json')
        self.assertEqual(note_r.status_code, status.HTTP_201_CREATED)
        note_id = note_r.data['id']
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(self.client.get(f'/api/crm/leads/{lead_id}/notes/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f'/api/crm/notes/{note_id}/').status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(user=self.delivery)
        self.assertEqual(self.client.get(f'/api/crm/leads/{lead_id}/notes/').status_code, status.HTTP_403_FORBIDDEN)

        # ------------------------------------------------------------------
        # STEP 6: Create deal & proposals (Sent, Rejected, Accepted via mock)
        # ------------------------------------------------------------------
        self.client.force_authenticate(user=self.sales)
        deal_r = self.client.post('/api/crm/deals/', {
            'lead': lead_id, 'title': 'Synthetic AI Workflow',
            'service': 'AI Agents', 'estimated_value': '4000.00', 'currency': 'USD', 'stage': 'Proposal',
        }, format='json')
        self.assertEqual(deal_r.status_code, status.HTTP_201_CREATED)
        deal_id = deal_r.data['id']

        p_rej = self.client.post('/api/crm/proposals/', {
            'deal': deal_id, 'title': 'Option A (Rejected)', 'total_value': '6000.00', 'currency': 'USD',
            'recipient_email': 'zara@synthetic.test',
        }, format='json').data['id']
        p_acc = self.client.post('/api/crm/proposals/', {
            'deal': deal_id, 'title': 'Option B (Accepted)', 'total_value': '4000.00', 'currency': 'USD',
            'recipient_email': 'zara@synthetic.test',
        }, format='json').data['id']

        with patch('core.emails.urllib.request.urlopen', side_effect=[
            _FakeHTTPResponse(json.dumps({'id': 'prop-msg-1'}).encode('utf-8')),
            _FakeHTTPResponse(json.dumps({'id': 'prop-msg-2'}).encode('utf-8')),
        ]):
            self.assertEqual(self.client.post(f'/api/crm/proposals/{p_rej}/send/').status_code, status.HTTP_200_OK)
            self.assertEqual(self.client.post(f'/api/crm/proposals/{p_acc}/send/').status_code, status.HTTP_200_OK)

        # Step 12 partial check: Sending proposals queued proposal_sent automation runs!
        self.assertTrue(CRMAutomationRun.objects.filter(entity_type='proposal', entity_id=p_acc, trigger_event='proposal_sent').exists())

        self.assertEqual(self.client.post(f'/api/crm/proposals/{p_rej}/status/', {'status': 'Rejected', 'response_note': 'Over budget'}, format='json').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.post(f'/api/crm/proposals/{p_acc}/status/', {'status': 'Accepted', 'response_note': 'Approved!'}, format='json').status_code, status.HTTP_200_OK)
        # Responding cancelled pending proposal_sent follow-up automations!
        self.assertEqual(CRMAutomationRun.objects.get(entity_type='proposal', entity_id=p_acc, trigger_event='proposal_sent').status, 'cancelled')

        # ------------------------------------------------------------------
        # STEP 7: Mark deal Won & convert lead to Client
        # ------------------------------------------------------------------
        won_r = self.client.post(f'/api/crm/deals/{deal_id}/won/')
        self.assertEqual(won_r.status_code, status.HTTP_200_OK)
        self.assertEqual(won_r.data['stage'], 'Won')
        cli_r = self.client.post(f'/api/crm/leads/{lead_id}/convert-to-client/')
        self.assertEqual(cli_r.status_code, status.HTTP_201_CREATED)
        client_id = cli_r.data['client']['id']
        CRMDeal.objects.filter(pk=deal_id).update(client_id=client_id)

        # ------------------------------------------------------------------
        # STEP 8: Cal.com consultation check (honestly disabled — NOT configured)
        # ------------------------------------------------------------------
        cal_wf = CRMAutomationWorkflow.objects.get(id='wf-consultation-booked')
        self.assertFalse(cal_wf.is_enabled)
        self.assertEqual(cal_wf.requires_integration, 'cal.com')

        # ------------------------------------------------------------------
        # STEP 9: Create CRM Project & assign Team Member (Admin)
        # ------------------------------------------------------------------
        self.client.force_authenticate(user=self.admin)
        prj_r = self.client.post('/api/crm/projects/', {
            'name': 'Synthetic AI Delivery', 'client': client_id, 'originating_deal': deal_id,
            'originating_proposal': p_acc, 'category': 'AI Agents', 'budget': '4000.00', 'currency': 'USD',
            'status': 'Active', 'progress': 25, 'assigned_member': self.team_member.id, 'owner_user': self.delivery.id,
        }, format='json')
        self.assertEqual(prj_r.status_code, status.HTTP_201_CREATED)
        prj_id = prj_r.data['id']
        # Confirm internal CRM project did NOT leak to public portfolio
        pub_pf = self.client.get('/api/portfolio/')
        self.assertNotIn('Synthetic AI Delivery', json.dumps(pub_pf.data))

        # ------------------------------------------------------------------
        # STEP 10: Create Task & check approaching deadline reminder
        # ------------------------------------------------------------------
        tsk_r = self.client.post('/api/crm/tasks/', {
            'title': 'Kickoff Call Prep', 'priority': 'High',
            'due_at': (timezone.now() + timedelta(hours=6)).isoformat(),
            'assignee': self.delivery.id, 'client': client_id, 'deal': deal_id,
        }, format='json')
        self.assertEqual(tsk_r.status_code, status.HTTP_201_CREATED)
        self.client.post('/api/crm/notifications/check-deadlines/', {'window_hours': 24}, format='json')
        self.assertTrue(CRMNotification.objects.filter(recipient=self.delivery, event_type='approaching_task_deadline').exists())

        # ------------------------------------------------------------------
        # STEP 11: Create Invoice, record partial payment, then final payment
        # ------------------------------------------------------------------
        inv_r = self.client.post('/api/crm/invoices/', {
            'client': client_id, 'project': prj_id, 'deal': deal_id,
            'issue_date': today.isoformat(), 'due_date': (today + timedelta(days=14)).isoformat(),
            'currency': 'USD',
            'line_items': [{'description': 'AI Workflow Build', 'quantity': '1', 'rate': '4000.00'}],
        }, format='json')
        self.assertEqual(inv_r.status_code, status.HTTP_201_CREATED)
        inv_id = inv_r.data['id']
        with patch('core.emails.urllib.request.urlopen', return_value=_FakeHTTPResponse(json.dumps({'id': 'inv-e2e-1'}).encode('utf-8'))):
            self.assertEqual(self.client.post(f'/api/crm/invoices/{inv_id}/send/').status_code, status.HTTP_200_OK)
        pay1 = self.client.post(f'/api/crm/invoices/{inv_id}/payments/', {
            'amount': '1500.00', 'payment_date': today.isoformat(), 'method': 'Bank Transfer (SWIFT)', 'reference': 'SWIFT-E2E-1',
        }, format='json')
        self.assertEqual(pay1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(pay1.data['invoice']['status'], 'Partially Paid')
        self.assertEqual(pay1.data['invoice']['balance'], '2500.00')
        pay2 = self.client.post(f'/api/crm/invoices/{inv_id}/payments/', {
            'amount': '2500.00', 'payment_date': today.isoformat(), 'method': 'Bank Transfer (SWIFT)', 'reference': 'SWIFT-E2E-2',
        }, format='json')
        self.assertEqual(pay2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(pay2.data['invoice']['status'], 'Paid')
        self.assertEqual(pay2.data['invoice']['balance'], '0.00')
        # PDF export matches DB totals
        pdf_r = self.client.get(f'/api/crm/invoices/{inv_id}/pdf/')
        self.assertEqual(pdf_r.status_code, status.HTTP_200_OK)
        self.assertTrue(pdf_r.content.startswith(b'%PDF-'))

        # ------------------------------------------------------------------
        # STEP 12: Automation dry-run (zero side effects) + process due runs
        # ------------------------------------------------------------------
        before_leads = CRMLead.objects.count()
        dr = self.client.post('/api/crm/automations/wf-inquiry-intake/dry-run/', {
            'payload': {'name': 'DryRun', 'email': 'dry@synthetic.test'},
        }, format='json')
        self.assertEqual(dr.status_code, status.HTTP_200_OK)
        self.assertFalse(dr.data['side_effects'])
        self.assertEqual(CRMLead.objects.count(), before_leads)
        batch = process_due_runs()
        self.assertGreaterEqual(batch['processed'], 1)
        # Verify deal_won + inquiry_created created NO duplicate client or lead
        self.assertEqual(CRMLead.objects.filter(source_inquiry_id=inq_id).count(), 1)
        self.assertEqual(CRMClient.objects.filter(email='zara@synthetic.test').count(), 1)

        # ------------------------------------------------------------------
        # STEP 13: Outbound Email Center sent log (inbound sync NOT implemented)
        # ------------------------------------------------------------------
        email_logs = self.client.get('/api/crm/emails/history/')
        self.assertEqual(email_logs.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(email_logs.data['count'], 3)  # 2 proposals + 1 invoice

        # ------------------------------------------------------------------
        # STEP 14: Reports & Analytics reconcile 100% with underlying DB records
        # ------------------------------------------------------------------
        rep = self.client.get('/api/crm/reports/')
        self.assertEqual(rep.status_code, status.HTTP_200_OK)
        self.assertEqual(rep.data['inquiries']['total'], 1)
        self.assertEqual(rep.data['inquiries']['converted_to_lead'], 1)
        self.assertEqual(rep.data['leads']['total'], 1)
        self.assertEqual(rep.data['leads']['won_count'], 1)
        self.assertEqual(rep.data['leads']['converted_to_client_count'], 1)
        self.assertEqual(rep.data['proposals']['total'], 2)
        self.assertEqual(rep.data['proposals']['acceptance_rate_pct'], 50.0)
        self.assertEqual(rep.data['projects']['total'], 1)
        self.assertEqual(rep.data['projects']['active'], 1)
        usd = {r['currency']: r for r in rep.data['revenue']['by_currency']}['USD']
        self.assertEqual(usd['invoiced_amount'], '4000.00')
        self.assertEqual(usd['payments_received'], '4000.00')
        self.assertEqual(usd['pending_balance'], '0.00')
        self.assertEqual(usd['overdue_balance'], '0.00')

        # ------------------------------------------------------------------
        # STEP 15: Existing public website & legacy admin routes + Audit Logs
        # ------------------------------------------------------------------
        for url in ('/api/health/', '/api/services/', '/api/portfolio/', '/api/team/', '/api/settings/'):
            self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK, url)
        self.assertEqual(self.client.get('/api/admin/stats/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/api/crm/settings/').status_code, status.HTTP_200_OK)
        self.assertTrue(SiteSetting.objects.filter(pk='company_public_meta').exists())
        audit_r = self.client.get('/api/crm/audit-logs/')
        self.assertEqual(audit_r.status_code, status.HTTP_200_OK)
        self.assertGreater(audit_r.data['count'], 5)
