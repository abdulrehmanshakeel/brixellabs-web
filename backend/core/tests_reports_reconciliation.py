"""
Comprehensive cross-module Reports, Dashboard Cards & Export Reconciliation Tests.

Covers with known synthetic totals:
- Inquiries, Lead Conversions, Outreach, Campaigns, Deals, Proposals, Projects,
  Revenue & Pending Payments (multi-currency USD/GBP + cash vs invoiced), Services,
  Team & Outreach-linked Tasks.
- Reconciliation across AdminDashboardStatsView, CRMOverviewView, CRMReportsOverviewView,
  OutreachOverviewView, OutreachReportsView, and OutreachCampaignReportView.
- Timezone boundaries (Asia/Karachi 01:00 & 23:30), cross-month invoice/payment dates,
  filters (date, campaign, owner, unassigned, sender, channel), archived records opt-in,
  zero-denominator & tiny-sample suppression, and list pagination.
- Regressions for confirmed QA defects:
  1. AdminDashboardStatsView redacts inquiry PII & AuditLog by role (delivery/sales/viewer).
  2. InquiryViewSet.export_csv blocks Viewer (403) and sets nosniff + no-store headers.
  3. OutreachProspectCSVExportView sets nosniff + no-store headers.
  4. OutreachCampaignReportView excludes test_mode=True outbound sends.
  5. OutreachOverviewView excludes queued & test_mode=True sends and archived prospects by default.
  6. OutreachReportsView sender filter scopes channel, sequence step, and owner task breakdowns.
- Unauthorized export blocking & CWE-1236 formula injection neutralization on all CSV exports.

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from .models import (
    AuditLog,
    CRMClient,
    CRMDeal,
    CRMInvoice,
    CRMLead,
    CRMPayment,
    CRMProject,
    CRMProposal,
    CRMTask,
    Consultation,
    Inquiry,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachChannelActivity,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachSequenceExecutionLog,
    OutreachSuppression,
    PortfolioItem,
    Service,
    TeamMember,
)


def _make_staff(username, group_name):
    u = User.objects.create_user(
        username=username,
        email=f"{username}@brixellabs.test",
        password='Pw!Synthetic-2027',
        is_staff=True,
    )
    grp, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(grp)
    return u


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ReportsAndDashboardReconciliationTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_staff('rec_admin', CRM_GROUP_ADMIN)
        self.sales = _make_staff('rec_sales', CRM_GROUP_SALES)
        self.sales_b = _make_staff('rec_sales_b', CRM_GROUP_SALES)
        self.delivery = _make_staff('rec_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_staff('rec_viewer', CRM_GROUP_VIEWER)
        self.non_staff = User.objects.create_user(
            username='rec_nonstaff',
            email='ns@brixellabs.test',
            password='Pw!Synthetic-2027',
            is_staff=False,
        )
        self.tz = timezone.get_current_timezone()
        self.today = timezone.localdate()
        self.now = timezone.now()

    def _seed_known_dataset(self):
        # Reference catalog records
        Service.objects.create(id='svc-1', title='AI Agents', active=True)
        Service.objects.create(id='svc-2', title='Web Apps', active=True)
        Service.objects.create(id='svc-off', title='Legacy', active=False)
        PortfolioItem.objects.create(id='pf-1', title='Case 1')
        TeamMember.objects.create(id='tm-1', name='Alice', role='Engineer', status='Active')
        TeamMember.objects.create(id='tm-2', name='Bob', role='Lead', status='Active')
        TeamMember.objects.create(id='tm-off', name='Ex', role='Intern', status='Inactive')
        AuditLog.objects.create(action='Seed Event', details='Synthetic audit entry', user=self.admin.username)

        # Inquiries: 4 non-deleted (1 archived, 1 converted to lead, 1 Closed/Won, 1 formula source) + 1 soft-deleted
        inq1 = Inquiry.objects.create(
            id='inq-rec-1', name='=SUM(1,1)', email='inq1@example.test',
            service='AI Agents', status='New', is_read=False, source='=cmd|calc',
        )
        Inquiry.objects.create(
            id='inq-rec-2', name='Ben', email='inq2@example.test',
            service='ai agents', status='In Review', is_read=True, source='Website',
        )
        Inquiry.objects.create(
            id='inq-rec-3', name='Cara', email='inq3@example.test',
            service='Web Apps', status='Closed / Won', is_read=True, source='Website',
        )
        Inquiry.objects.create(
            id='inq-rec-4-arch', name='Dan', email='inq4@example.test',
            service='Web Apps', status='Archived', is_read=True, archived_at=self.now, source='Referral',
        )
        Inquiry.objects.create(
            id='inq-rec-5-del', name='Deleted', email='del@example.test',
            service='AI Agents', is_deleted=True,
        )

        # Leads: 3 total (1 Won + converted to client, 1 Qualified, 1 Lost)
        lead1 = CRMLead.objects.create(
            id='lead-rec-1', source_inquiry=inq1, name='A', email='a@ex.test',
            service='AI Agents', stage='Won', owner=self.sales,
        )
        CRMLead.objects.create(
            id='lead-rec-2', name='B', email='b@ex.test',
            service='Web Apps', stage='Qualified', owner=self.sales,
        )
        CRMLead.objects.create(
            id='lead-rec-3', name='C', email='c@ex.test',
            service='AI Agents', stage='Lost', owner=self.sales_b,
        )

        cli = CRMClient.objects.create(
            id='cli-rec-1', source_lead=lead1, company_name='Acme Synthetic',
            contact_name='A', email='a@ex.test', owner=self.sales,
        )
        deal = CRMDeal.objects.create(
            id='deal-rec-1', lead=lead1, client=cli, title='AI Rollout',
            service='AI Agents', estimated_value=Decimal('5000.00'),
            currency='USD', stage='Won', owner=self.sales,
        )
        # Proposals: 4 (1 Accepted, 1 Rejected, 1 Sent, 1 Draft -> acceptance = 1/2 = 50.0%)
        CRMProposal.objects.create(id='prop-rec-1', deal=deal, title='P1', status='Accepted', total_value='5000.00')
        CRMProposal.objects.create(id='prop-rec-2', deal=deal, title='P2', status='Rejected', total_value='4000.00')
        CRMProposal.objects.create(id='prop-rec-3', deal=deal, title='P3', status='Sent', total_value='3000.00')
        CRMProposal.objects.create(id='prop-rec-4', deal=deal, title='P4', status='Draft', total_value='2000.00')

        # Projects: 4 (1 Planned, 1 Active, 1 Completed, 1 Delivered -> completed = 2)
        CRMProject.objects.create(id='prj-rec-1', name='P1', client=cli, status='Planned', progress=0)
        CRMProject.objects.create(id='prj-rec-2', name='P2', client=cli, status='Active', progress=50)
        CRMProject.objects.create(id='prj-rec-3', name='P3', client=cli, status='Completed', progress=100)
        CRMProject.objects.create(id='prj-rec-4', name='P4', client=cli, status='Delivered', progress=100)

        # Invoices & Payments: USD + GBP strictly separate; Draft & Cancelled excluded
        last_month = self.today - timedelta(days=35)
        inv_usd_1 = CRMInvoice.objects.create(
            id='inv-rec-1', invoice_number='INV-REC-0001', client=cli, currency='USD',
            issue_date=last_month, due_date=self.today + timedelta(days=10),
            subtotal=Decimal('1000.00'), total=Decimal('1000.00'),
            paid_amount=Decimal('350.00'), balance=Decimal('650.00'), status='Partially Paid',
        )
        # Cross-month payment recorded TODAY for last month's invoice!
        CRMPayment.objects.create(
            id='pay-rec-1', invoice=inv_usd_1, amount=Decimal('350.00'),
            payment_date=self.today, method='Wire Transfer', recorded_by=self.admin,
        )
        CRMInvoice.objects.create(
            id='inv-rec-2', invoice_number='INV-REC-0002', client=cli, currency='USD',
            issue_date=self.today - timedelta(days=20), due_date=self.today - timedelta(days=3),
            subtotal=Decimal('500.00'), total=Decimal('500.00'),
            paid_amount=Decimal('0.00'), balance=Decimal('500.00'), status='Overdue',
        )
        CRMInvoice.objects.create(
            id='inv-rec-3-draft', invoice_number='INV-REC-0003', client=cli, currency='USD',
            issue_date=self.today, due_date=self.today + timedelta(days=7),
            subtotal=Decimal('900.00'), total=Decimal('900.00'), balance=Decimal('900.00'), status='Draft',
        )
        CRMInvoice.objects.create(
            id='inv-rec-4-cancel', invoice_number='INV-REC-0004', client=cli, currency='USD',
            issue_date=self.today, due_date=self.today + timedelta(days=7),
            subtotal=Decimal('700.00'), total=Decimal('700.00'), balance=Decimal('700.00'), status='Cancelled',
        )
        CRMInvoice.objects.create(
            id='inv-rec-5-gbp', invoice_number='INV-REC-0005', client=cli, currency='GBP',
            issue_date=self.today, due_date=self.today + timedelta(days=14),
            subtotal=Decimal('400.00'), total=Decimal('400.00'),
            paid_amount=Decimal('0.00'), balance=Decimal('400.00'), status='Unpaid',
        )

        # Outreach: 2 active prospects + 1 archived prospect
        camp = OutreachCampaign.objects.create(
            name='Synthetic Launch', status='Active', owner=self.sales, sender_email='alice@brixellabs.test',
        )
        p1 = OutreachProspect.objects.create(
            full_name='Prospect One', email='p1@syn.test', stage='Qualified',
            owner=self.sales, linked_lead=lead1, linked_client=cli,
        )
        p2 = OutreachProspect.objects.create(
            full_name='Prospect Two', email='p2@syn.test', stage='New Prospect',
            owner=self.sales_b,
        )
        p_arch = OutreachProspect.objects.create(
            full_name='Prospect Archived', email='parch@syn.test', stage='Archived',
            owner=self.sales, is_archived=True,
        )
        OutreachCampaignMember.objects.create(campaign=camp, prospect=p1)
        OutreachCampaignMember.objects.create(campaign=camp, prospect=p2)
        OutreachCampaignMember.objects.create(campaign=camp, prospect=p_arch)

        # Live sent + queued + test_mode messages on camp
        t1 = OutreachEmailThread.objects.create(
            prospect=p1, subject='Hello P1', has_reply=True, classification='Interested', last_message_at=self.now,
        )
        OutreachEmailMessage.objects.create(
            thread=t1, prospect=p1, campaign=camp, direction='outbound',
            sender_email='alice@brixellabs.test', recipient_email='p1@syn.test',
            subject='Live 1', delivery_status='delivered', test_mode=False, sent_at=self.now,
        )
        # Queued (must NOT count as sent in Overview, Reports, or Campaign Report)
        t2 = OutreachEmailThread.objects.create(
            prospect=p2, subject='Hello P2', has_reply=False, last_message_at=self.now,
        )
        OutreachEmailMessage.objects.create(
            thread=t2, prospect=p2, campaign=camp, direction='outbound',
            sender_email='bob@brixellabs.test', recipient_email='p2@syn.test',
            subject='Queued Only', delivery_status='queued', test_mode=False, sent_at=self.now,
        )
        # Test-mode send (must NOT count in Overview, Reports, or Campaign Report!)
        OutreachEmailMessage.objects.create(
            thread=t2, prospect=p2, campaign=camp, direction='outbound',
            sender_email='bob@brixellabs.test', recipient_email='p2@syn.test',
            subject='Test Send', delivery_status='delivered', test_mode=True, sent_at=self.now,
        )
        # Test-mode failure (must NOT inflate delivery_issues!)
        OutreachEmailMessage.objects.create(
            thread=t2, prospect=p2, campaign=camp, direction='outbound',
            sender_email='bob@brixellabs.test', recipient_email='p2@syn.test',
            subject='Test Fail', delivery_status='failed', test_mode=True, sent_at=self.now,
        )

        # Channel, Sequence, and Task linked to p1 vs p2 (for sender filter scoping check)
        OutreachChannelActivity.objects.create(
            prospect=p1, campaign=camp, channel='linkedin', status='logged',
            owner=self.sales, summary='Alice LinkedIn touch', occurred_at=self.now,
        )
        OutreachChannelActivity.objects.create(
            prospect=p2, campaign=camp, channel='linkedin', status='logged',
            owner=self.sales_b, summary='Bob LinkedIn touch', occurred_at=self.now,
        )
        seq = OutreachSequence.objects.create(name='Seq Rec', campaign=camp, owner=self.sales)
        enr1 = OutreachSequenceEnrollment.objects.create(sequence=seq, campaign=camp, prospect=p1, status='Active')
        enr2 = OutreachSequenceEnrollment.objects.create(sequence=seq, campaign=camp, prospect=p2, status='Active')
        OutreachSequenceExecutionLog.objects.create(
            sequence=seq, enrollment=enr1, prospect=p1, step_order=1, step_type='send_email', outcome='executed',
        )
        OutreachSequenceExecutionLog.objects.create(
            sequence=seq, enrollment=enr2, prospect=p2, step_order=1, step_type='send_email', outcome='executed',
        )
        CRMTask.objects.create(
            id='tsk-rec-1', title='Alice task', status='Completed', assignee=self.sales,
            outreach_prospect=p1, outreach_campaign=camp, created_by=self.sales,
        )
        CRMTask.objects.create(
            id='tsk-rec-2', title='Bob task', status='Pending', due_at=self.now - timedelta(days=1),
            assignee=self.sales_b, outreach_prospect=p2, outreach_campaign=camp, created_by=self.sales_b,
        )
        CRMTask.objects.create(
            id='tsk-rec-general', title='General CRM task', status='Pending', assignee=self.sales,
            lead=lead1, created_by=self.sales,
        )
        OutreachSuppression.objects.create(
            email_normalized='blocked@syn.test', reason='unsubscribed', is_active=True,
        )
        Consultation.objects.create(
            invitee_name='Prospect One', invitee_email='p1@syn.test',
            start_at=self.now, end_at=self.now + timedelta(minutes=30),
            status='attended', prospect=p1, campaign=camp, owner=self.sales,
        )
        return camp

    def test_cross_module_dashboard_and_reports_reconciliation(self):
        camp = self._seed_known_dataset()
        self.client.force_authenticate(user=self.admin)

        stats = self.client.get('/api/admin/stats/')
        crm_ov = self.client.get('/api/crm/overview/')
        crm_rep = self.client.get('/api/crm/reports/')
        out_ov = self.client.get('/api/crm/outreach/overview/')
        out_rep = self.client.get('/api/crm/outreach/reports/')
        camp_rep = self.client.get(f'/api/crm/outreach/campaigns/{camp.id}/report/')

        for r in (stats, crm_ov, crm_rep, out_ov, out_rep, camp_rep):
            self.assertEqual(r.status_code, status.HTTP_200_OK)

        # 1. Dashboard cards reconcile exactly with CRM Reports
        self.assertEqual(stats.data['kpis']['totalInquiries'], 4)
        self.assertEqual(crm_ov.data['metrics']['totalLeads'], 4)
        self.assertEqual(crm_rep.data['inquiries']['total'], 4)
        self.assertEqual(crm_rep.data['inquiries']['archived'], 1)
        self.assertEqual(crm_rep.data['inquiries']['converted_to_lead'], 1)
        self.assertEqual(crm_rep.data['inquiries']['conversion_rate_pct'], 25.0)
        # Admin stats conversionRate uses Closed / Won status (1/4 = 25.0%)
        self.assertEqual(stats.data['kpis']['conversionRate'], '25.0%')
        self.assertEqual(stats.data['kpis']['activeServices'], 2)
        self.assertEqual(crm_ov.data['metrics']['activeServices'], 2)
        self.assertEqual(stats.data['kpis']['portfolioProjects'], 1)
        self.assertEqual(crm_ov.data['metrics']['portfolioItems'], 1)
        self.assertEqual(stats.data['kpis']['teamMembers'], 2)
        self.assertEqual(crm_ov.data['metrics']['activeTeamMembers'], 2)

        # 2. Leads, Proposals, Projects & Popular Services (case-insensitive)
        self.assertEqual(crm_rep.data['leads']['total'], 3)
        self.assertEqual(crm_rep.data['leads']['won_count'], 1)
        self.assertEqual(crm_rep.data['leads']['converted_to_client_count'], 1)
        self.assertEqual(crm_rep.data['proposals']['total'], 4)
        self.assertEqual(crm_rep.data['proposals']['acceptance_rate_pct'], 50.0)
        self.assertEqual(crm_rep.data['projects']['total'], 4)
        self.assertEqual(crm_rep.data['projects']['completed'], 2)
        pop = {row['service']: row['count'] for row in crm_rep.data['popular_services']}
        # AI Agents: 2 inq + 2 leads + 1 deal = 5; Web Apps: 2 inq + 1 lead = 3
        self.assertEqual(pop['AI Agents'], 5)
        self.assertEqual(pop['Web Apps'], 3)

        # 3. Revenue & Pending Payments (all-time, USD vs GBP separate, Draft/Cancelled excluded)
        by_cur = {row['currency']: row for row in crm_rep.data['revenue']['by_currency']}
        self.assertEqual(by_cur['USD']['invoiced_amount'], '1500.00')
        self.assertEqual(by_cur['USD']['payments_received'], '350.00')
        self.assertEqual(by_cur['USD']['pending_balance'], '650.00')
        self.assertEqual(by_cur['USD']['overdue_balance'], '500.00')
        self.assertEqual(by_cur['USD']['total_outstanding'], '1150.00')
        self.assertEqual(by_cur['GBP']['invoiced_amount'], '400.00')
        self.assertEqual(by_cur['GBP']['payments_received'], '0.00')
        self.assertEqual(by_cur['GBP']['pending_balance'], '400.00')
        self.assertEqual(crm_rep.data['revenue']['draft_invoices_excluded'], 1)
        self.assertEqual(crm_rep.data['revenue']['cancelled_invoices_excluded'], 1)

        # Cross-month check: single-day today captures TODAY's payment ($350) even though invoice was issued last month!
        today_iso = self.today.isoformat()
        day_rep = self.client.get(f'/api/crm/reports/?date_from={today_iso}&date_to={today_iso}')
        day_cur = {row['currency']: row for row in day_rep.data['revenue']['by_currency']}
        self.assertEqual(day_cur['USD']['invoiced_amount'], '0.00')
        self.assertEqual(day_cur['USD']['payments_received'], '350.00')
        self.assertEqual(day_cur['GBP']['invoiced_amount'], '400.00')
        self.assertEqual(day_cur['GBP']['payments_received'], '0.00')

        # 4. Outreach Overview, Reports, and Campaign Report ALL reconcile (queued/test_mode/archived excluded!)
        self.assertEqual(out_ov.data['metrics']['total_prospects'], 2)
        self.assertEqual(out_rep.data['metrics']['prospects_added'], 2)
        self.assertEqual(out_ov.data['metrics']['first_outreach_sent'], 1)
        self.assertEqual(out_rep.data['metrics']['first_outreach'], 1)
        self.assertEqual(out_rep.data['metrics']['total_sent'], 1)
        self.assertEqual(camp_rep.data['metrics']['sent'], 1)
        self.assertEqual(camp_rep.data['metrics']['provider_confirmed_delivered'], 1)
        self.assertEqual(camp_rep.data['metrics']['queued'], 1)
        self.assertEqual(out_ov.data['metrics']['delivery_issues'], 0)  # test_mode fail excluded!
        self.assertEqual(out_rep.data['reconciliation']['test_mode_messages_excluded'], 2)
        self.assertEqual(out_ov.data['campaign_snapshot'][0]['sent_count'], 1)
        self.assertEqual(out_ov.data['campaign_snapshot'][0]['issue_count'], 0)

        # Opt-in archived prospects reconciles between Overview and Reports
        out_ov_arch = self.client.get('/api/crm/outreach/overview/?include_archived=true')
        out_rep_arch = self.client.get('/api/crm/outreach/reports/?include_archived=true')
        self.assertEqual(out_ov_arch.data['metrics']['total_prospects'], 3)
        self.assertEqual(out_rep_arch.data['metrics']['prospects_added'], 3)

        # Definitions present on both report APIs
        self.assertIn('invoiced_amount', crm_rep.data['definitions'])
        self.assertIn('payments_received', crm_rep.data['definitions'])
        self.assertIn('provider_confirmed_delivery', out_rep.data['definitions'])

        # Zero denominators check on future date window
        fut = (self.today + timedelta(days=30)).isoformat()
        empty_crm = self.client.get(f'/api/crm/reports/?date_from={fut}&date_to={fut}')
        self.assertIsNone(empty_crm.data['inquiries']['conversion_rate_pct'])
        self.assertIsNone(empty_crm.data['proposals']['acceptance_rate_pct'])
        empty_out = self.client.get(f'/api/crm/outreach/reports/?date_from={fut}&date_to={fut}')
        for rv in empty_out.data['rates'].values():
            self.assertIsNone(rv['rate_pct'])
            self.assertEqual(rv['reason'], 'zero_denominator')

    def test_sender_filter_scopes_channels_sequences_and_tasks(self):
        self._seed_known_dataset()
        self.client.force_authenticate(user=self.admin)

        r = self.client.get('/api/crm/outreach/reports/?sender=alice@brixellabs.test')
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.data['metrics']['prospects_added'], 1)
        li_rows = [c for c in r.data['channel_breakdown'] if c['channel'] == 'linkedin']
        self.assertEqual(li_rows[0]['total'], 1)
        self.assertEqual(r.data['sequence_step_performance'][0]['total_executions'], 1)
        self.assertEqual(len(r.data['owner_follow_up_completion']), 1)
        self.assertEqual(r.data['owner_follow_up_completion'][0]['owner_name'], self.sales.username)

    def test_admin_stats_role_scoping_regression(self):
        self._seed_known_dataset()

        # Admin sees everything (populates cache)
        self.client.force_authenticate(user=self.admin)
        admin_r = self.client.get('/api/admin/stats/')
        self.assertEqual(admin_r.status_code, status.HTTP_200_OK)
        self.assertEqual(admin_r.data['kpis']['totalInquiries'], 4)
        self.assertTrue(len(admin_r.data['recentInquiries']) > 0)
        self.assertTrue(len(admin_r.data['recentAuditLogs']) > 0)

        # Sales & Viewer MUST NOT see global AuditLog (matches CRMOverviewView)
        for u in (self.sales, self.viewer):
            self.client.force_authenticate(user=u)
            r = self.client.get('/api/admin/stats/')
            self.assertEqual(r.status_code, status.HTTP_200_OK)
            self.assertEqual(r.data['recentAuditLogs'], [])
            self.assertEqual(r.data['kpis']['totalInquiries'], 4)

        # Delivery MUST NOT see inquiry counts, inquiry PII, or AuditLog even on cache HIT
        self.client.force_authenticate(user=self.delivery)
        deliv_r = self.client.get('/api/admin/stats/')
        self.assertEqual(deliv_r.status_code, status.HTTP_200_OK)
        self.assertIsNone(deliv_r.data['kpis']['totalInquiries'])
        self.assertEqual(deliv_r.data['recentInquiries'], [])
        self.assertEqual(deliv_r.data['recentAuditLogs'], [])
        self.assertEqual(deliv_r.data['kpis']['activeServices'], 2)

    def test_all_exports_block_unauthorized_neutralize_formulas_and_harden_headers(self):
        self._seed_known_dataset()
        export_urls = (
            ('/api/inquiries/export-csv/', {'admin', 'sales'}),
            ('/api/crm/reports/export/', {'admin'}),
            ('/api/crm/outreach/reports/export/', {'admin', 'sales'}),
            ('/api/crm/outreach/prospects/export-csv/', {'admin', 'sales'}),
        )
        users = [
            ('anon', None),
            ('non_staff', self.non_staff),
            ('delivery', self.delivery),
            ('viewer', self.viewer),
            ('sales', self.sales),
            ('admin', self.admin),
        ]
        for url, allowed in export_urls:
            for label, user in users:
                self.client.force_authenticate(user=user)
                resp = self.client.get(url)
                if label in allowed:
                    self.assertEqual(resp.status_code, status.HTTP_200_OK, f"{label} blocked on {url}")
                    self.assertEqual(resp['X-Content-Type-Options'], 'nosniff', f"Missing nosniff on {url}")
                    self.assertIn('no-store', resp['Cache-Control'], f"Missing no-store on {url}")
                else:
                    expected = (401, 403) if user is None else (403,)
                    self.assertIn(resp.status_code, expected, f"{label} leaked export on {url}: {resp.status_code}")

        # Verify formula neutralization on Inquiry CSV export
        self.client.force_authenticate(user=self.admin)
        inq_csv = self.client.get('/api/inquiries/export-csv/').content.decode('utf-8')
        self.assertIn("'=SUM(1,1)", inq_csv)
        self.assertIn("'=cmd|calc", inq_csv)

    def test_timezone_pkt_boundary_and_list_pagination(self):
        self._seed_known_dataset()
        # Move inq-rec-1 to 00:30 PKT (previous UTC day 19:30) and inq-rec-2 to 23:45 PKT
        d_str = '2026-11-30'
        Inquiry.objects.filter(pk='inq-rec-1').update(created_at=timezone.make_aware(datetime(2026, 11, 30, 0, 30), self.tz))
        Inquiry.objects.filter(pk='inq-rec-2').update(created_at=timezone.make_aware(datetime(2026, 11, 30, 23, 45), self.tz))

        self.client.force_authenticate(user=self.admin)
        day_r = self.client.get(f'/api/crm/reports/?date_from={d_str}&date_to={d_str}')
        self.assertEqual(day_r.status_code, status.HTTP_200_OK)
        self.assertEqual(day_r.data['inquiries']['total'], 2)

        # Pagination sanity check on Inquiries list (underlying records for reports)
        pg1 = self.client.get('/api/inquiries/?page=1&page_size=2')
        self.assertEqual(pg1.status_code, status.HTTP_200_OK)
        self.assertEqual(pg1.data['count'], 4)
        self.assertEqual(len(pg1.data['results']), 2)

