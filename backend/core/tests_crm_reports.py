"""
Comprehensive tests for CRM Reports & Analytics:
- Exact reconciliation against isolated source DB records
- Strict separation of invoiced_amount vs payments_received (cash received) vs pending vs overdue
- Multi-currency separation (USD vs GBP never summed together)
- Draft and Cancelled invoices excluded from invoiced revenue
- Date-range filtering & Asia/Karachi timezone boundary correctness
- Role-based visibility (admin sees all; sales omits projects/revenue; delivery omits inquiries/leads/proposals/revenue; viewer omits proposals/revenue; anon/non-staff blocked)
- Empty DB state returns zeros / nulls (zero fabricated demo values)
- Bounded query count (no N+1 as record count scales)
- Admin-only formula-sanitized CSV export with AuditLog trail

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from datetime import datetime, timedelta
from decimal import Decimal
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
from core.models import (
    AuditLog,
    CRMClient,
    CRMDeal,
    CRMInvoice,
    CRMLead,
    CRMPayment,
    CRMProject,
    CRMProposal,
    Inquiry,
)


class CRMReportsAnalyticsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(username='rep_ns', email='ns@ex.test', password='Pw!1234567890', is_staff=False)
        self.admin_user = User.objects.create_user(username='rep_admin', email='ad@ex.test', password='Pw!1234567890', is_staff=True)
        self.admin_user.groups.add(admin_grp)
        self.sales_user = User.objects.create_user(username='rep_sales', email='sl@ex.test', password='Pw!1234567890', is_staff=True)
        self.sales_user.groups.add(sales_grp)
        self.delivery_user = User.objects.create_user(username='rep_deliv', email='dl@ex.test', password='Pw!1234567890', is_staff=True)
        self.delivery_user.groups.add(delivery_grp)
        self.viewer_user = User.objects.create_user(username='rep_viewer', email='vw@ex.test', password='Pw!1234567890', is_staff=True)
        self.viewer_user.groups.add(viewer_grp)

    def _seed_dataset(self):
        today = timezone.localdate()
        # 3 inquiries (1 deleted excluded, 1 converted to lead, 1 formula-injection source test)
        inq1 = Inquiry.objects.create(id='inq-r1', name='A', email='a@t.com', service='AI Agents', source='=cmd|calc')
        inq2 = Inquiry.objects.create(id='inq-r2', name='B', email='b@t.com', service='Web Dev', source='Website Form', is_read=True)
        Inquiry.objects.create(id='inq-r3-del', name='Del', email='d@t.com', service='AI Agents', is_deleted=True)

        # 2 leads (1 Won converted to client, 1 Contacted)
        lead1 = CRMLead.objects.create(id='lead-r1', source_inquiry=inq1, name='A', email='a@t.com', service='AI Agents', stage='Won')
        CRMLead.objects.create(id='lead-r2', name='C', email='c@t.com', service='Web Dev', stage='Contacted')
        cli = CRMClient.objects.create(id='cli-r1', source_lead=lead1, company_name='Acme', contact_name='A', email='a@t.com')

        # 1 deal + 3 proposals (Accepted, Rejected, Draft -> acceptance = 50%)
        deal = CRMDeal.objects.create(id='deal-r1', client=cli, title='Deal 1', service='AI Agents', estimated_value='2000.00', currency='USD', stage='Won', owner=self.admin_user)
        CRMProposal.objects.create(id='prop-r1', deal=deal, title='P1', status='Accepted', total_value='2000.00')
        CRMProposal.objects.create(id='prop-r2', deal=deal, title='P2', status='Rejected', total_value='1000.00')
        CRMProposal.objects.create(id='prop-r3', deal=deal, title='P3', status='Draft', total_value='500.00')

        # 3 projects (Active, Completed, Delivered)
        CRMProject.objects.create(id='prj-r1', name='P1', client=cli, status='Active', progress=40)
        CRMProject.objects.create(id='prj-r2', name='P2', client=cli, status='Completed', progress=100)
        CRMProject.objects.create(id='prj-r3', name='P3', client=cli, status='Delivered', progress=100)

        # Invoices & Payments (USD & GBP kept strictly separate; Draft & Cancelled excluded!)
        inv_usd_part = CRMInvoice.objects.create(
            id='inv-r1', invoice_number='INV-R1', client=cli, currency='USD',
            issue_date=today, due_date=today + timedelta(days=10),
            subtotal=Decimal('1000.00'), total=Decimal('1000.00'),
            paid_amount=Decimal('400.00'), balance=Decimal('600.00'), status='Partially Paid',
        )
        CRMPayment.objects.create(
            id='pay-r1', invoice=inv_usd_part, amount=Decimal('400.00'), payment_date=today,
            method='Wire Transfer', recorded_by=self.admin_user,
        )
        CRMInvoice.objects.create(
            id='inv-r2', invoice_number='INV-R2', client=cli, currency='USD',
            issue_date=today - timedelta(days=20), due_date=today - timedelta(days=5),
            subtotal=Decimal('500.00'), total=Decimal('500.00'),
            paid_amount=Decimal('0.00'), balance=Decimal('500.00'), status='Overdue',
        )
        CRMInvoice.objects.create(
            id='inv-r3-draft', invoice_number='INV-R3', client=cli, currency='USD',
            issue_date=today, due_date=today + timedelta(days=5),
            subtotal=Decimal('999.00'), total=Decimal('999.00'), balance=Decimal('999.00'), status='Draft',
        )
        CRMInvoice.objects.create(
            id='inv-r4-cancel', invoice_number='INV-R4', client=cli, currency='USD',
            issue_date=today, due_date=today + timedelta(days=5),
            subtotal=Decimal('888.00'), total=Decimal('888.00'), balance=Decimal('888.00'), status='Cancelled',
        )
        CRMInvoice.objects.create(
            id='inv-r5-gbp', invoice_number='INV-R5', client=cli, currency='GBP',
            issue_date=today, due_date=today + timedelta(days=7),
            subtotal=Decimal('300.00'), total=Decimal('300.00'),
            paid_amount=Decimal('0.00'), balance=Decimal('300.00'), status='Unpaid',
        )
        return inq2

    def test_empty_database_returns_zeros_and_nulls_never_demo_values(self):
        self.client.force_authenticate(user=self.admin_user)
        r = self.client.get('/api/crm/reports/')
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.data['inquiries']['total'], 0)
        self.assertIsNone(r.data['inquiries']['conversion_rate_pct'])
        self.assertEqual(r.data['leads']['total'], 0)
        self.assertIsNone(r.data['proposals']['acceptance_rate_pct'])
        self.assertEqual(r.data['projects']['total'], 0)
        self.assertEqual(r.data['revenue']['by_currency'], [])
        self.assertEqual(r.data['popular_services'], [])

    def test_exact_reconciliation_revenue_separation_and_query_count(self):
        self._seed_dataset()
        self.client.force_authenticate(user=self.admin_user)

        # Verify bounded constant query count (zero N+1)
        with self.assertNumQueries(16):
            r = self.client.get('/api/crm/reports/')
        self.assertEqual(r.status_code, status.HTTP_200_OK)

        # Inquiries: 2 active (1 deleted excluded), 1 converted -> 50.0%
        self.assertEqual(r.data['inquiries']['total'], 2)
        self.assertEqual(r.data['inquiries']['unread'], 1)
        self.assertEqual(r.data['inquiries']['converted_to_lead'], 1)
        self.assertEqual(r.data['inquiries']['conversion_rate_pct'], 50.0)

        # Leads: 2 total, 1 won (50%), 1 client (50%)
        self.assertEqual(r.data['leads']['total'], 2)
        self.assertEqual(r.data['leads']['won_count'], 1)
        self.assertEqual(r.data['leads']['converted_to_client_count'], 1)
        self.assertEqual(r.data['leads']['lead_to_won_rate_pct'], 50.0)

        # Proposals: 3 total, 1 accepted, 1 rejected -> 50% decided acceptance
        self.assertEqual(r.data['proposals']['total'], 3)
        self.assertEqual(r.data['proposals']['acceptance_rate_pct'], 50.0)

        # Projects: 3 total, 1 active, 2 completed (Completed + Delivered)
        self.assertEqual(r.data['projects']['total'], 3)
        self.assertEqual(r.data['projects']['active'], 1)
        self.assertEqual(r.data['projects']['completed'], 2)

        # Revenue strictly separated per currency AND cash vs invoiced!
        by_cur = {row['currency']: row for row in r.data['revenue']['by_currency']}
        self.assertEqual(set(by_cur.keys()), {'GBP', 'USD'})
        # USD: invoiced = 1000 + 500 = 1500 (Draft 999 & Cancelled 888 excluded); cash = 400; pending = 600; overdue = 500
        self.assertEqual(by_cur['USD']['invoiced_amount'], '1500.00')
        self.assertEqual(by_cur['USD']['payments_received'], '400.00')
        self.assertEqual(by_cur['USD']['pending_balance'], '600.00')
        self.assertEqual(by_cur['USD']['overdue_balance'], '500.00')
        # GBP: unpaid 300 -> invoiced=300, cash=0.00 (NOT treated as cash received!)
        self.assertEqual(by_cur['GBP']['invoiced_amount'], '300.00')
        self.assertEqual(by_cur['GBP']['payments_received'], '0.00')
        self.assertEqual(by_cur['GBP']['pending_balance'], '300.00')
        self.assertEqual(by_cur['GBP']['overdue_balance'], '0.00')

        # Popular services: AI Agents (inq + lead + deal = 3), Web Dev (inq + lead = 2)
        pop = {row['service']: row['count'] for row in r.data['popular_services']}
        self.assertEqual(pop['AI Agents'], 3)
        self.assertEqual(pop['Web Dev'], 2)

    def test_date_range_timezone_and_validation(self):
        self._seed_dataset()
        tz = timezone.get_current_timezone()
        # Move inq-r2 to 2026-11-30 23:30 PKT (= 18:30 UTC) — falls inside Nov 30 PKT, outside Dec 1+
        late_nov = timezone.make_aware(datetime(2026, 11, 30, 23, 30), tz)
        Inquiry.objects.filter(pk='inq-r2').update(created_at=late_nov)

        self.client.force_authenticate(user=self.admin_user)
        # Invalid range rejected
        self.assertEqual(self.client.get('/api/crm/reports/?date_from=2026-12-10&date_to=2026-12-01').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get('/api/crm/reports/?date_from=not-a-date').status_code, status.HTTP_400_BAD_REQUEST)

        # Single-day PKT boundary picks up late_nov cleanly & uses daily granularity
        nov_r = self.client.get('/api/crm/reports/?date_from=2026-11-30&date_to=2026-11-30')
        self.assertEqual(nov_r.status_code, status.HTTP_200_OK)
        self.assertEqual(nov_r.data['granularity'], 'day')
        self.assertEqual(nov_r.data['inquiries']['total'], 1)
        self.assertEqual(nov_r.data['inquiries']['by_period'][0]['period'], '2026-11-30')

    def test_role_based_visibility_and_csv_export_security(self):
        self._seed_dataset()

        # Anonymous & non-staff denied
        for u in (None, self.non_staff):
            self.client.force_authenticate(user=u)
            r = self.client.get('/api/crm/reports/')
            self.assertIn(r.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        # Sales: sees inquiries/leads/proposals; NO projects, NO revenue, NO export
        self.client.force_authenticate(user=self.sales_user)
        sr = self.client.get('/api/crm/reports/')
        self.assertEqual(sr.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(sr.data['proposals'])
        self.assertIsNone(sr.data['projects'])
        self.assertIsNone(sr.data['revenue'])
        self.assertEqual(self.client.get('/api/crm/reports/export/').status_code, status.HTTP_403_FORBIDDEN)

        # Delivery: sees projects ONLY; NO inquiries, NO leads, NO proposals, NO revenue
        self.client.force_authenticate(user=self.delivery_user)
        dr = self.client.get('/api/crm/reports/')
        self.assertEqual(dr.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(dr.data['projects'])
        self.assertIsNone(dr.data['inquiries'])
        self.assertIsNone(dr.data['leads'])
        self.assertIsNone(dr.data['proposals'])
        self.assertIsNone(dr.data['revenue'])

        # Viewer: sees inquiries/leads/projects; NO proposals, NO revenue, NO export
        self.client.force_authenticate(user=self.viewer_user)
        vr = self.client.get('/api/crm/reports/')
        self.assertEqual(vr.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(vr.data['leads'])
        self.assertIsNotNone(vr.data['projects'])
        self.assertIsNone(vr.data['proposals'])
        self.assertIsNone(vr.data['revenue'])
        self.assertEqual(self.client.get('/api/crm/reports/export/').status_code, status.HTTP_403_FORBIDDEN)

        # Admin CSV export: formula-injection sanitized, headers hardened, AuditLog written
        self.client.force_authenticate(user=self.admin_user)
        exp = self.client.get('/api/crm/reports/export/')
        self.assertEqual(exp.status_code, status.HTTP_200_OK)
        self.assertEqual(exp['X-Content-Type-Options'], 'nosniff')
        self.assertIn('no-store', exp['Cache-Control'])
        csv_text = exp.content.decode('utf-8')
        self.assertIn("'=cmd|calc", csv_text)
        self.assertIn('Payments Received (Cash)', csv_text)
        self.assertIn('Total Outstanding', csv_text)
        self.assertTrue(AuditLog.objects.filter(action='CRM Report Exported', user=self.admin_user.username).exists())

    def test_qa_regressions_date_scoped_exclusions_case_folding_and_pkt_midnight(self):
        """Regression tests for QA-discovered defects in Reports & Analytics."""
        self._seed_dataset()
        tz = timezone.get_current_timezone()

        # 1. Case-insensitive popular_services grouping ('ai agents' merges with 'AI Agents')
        Inquiry.objects.create(id='inq-case', name='Case', email='case@t.com', service='ai agents', source='Website Form')
        # 2. Both 01:00 PKT (= previous UTC day 20:00) and 23:30 PKT fall inside the same PKT day
        early_pkt = timezone.make_aware(datetime(2026, 11, 30, 1, 0), tz)
        late_pkt = timezone.make_aware(datetime(2026, 11, 30, 23, 30), tz)
        Inquiry.objects.filter(pk='inq-case').update(created_at=early_pkt)
        Inquiry.objects.filter(pk='inq-r2').update(created_at=late_pkt)

        self.client.force_authenticate(user=self.admin_user)
        # Single PKT day captures BOTH early_pkt and late_pkt AND scopes excluded Draft/Cancelled invoices to 0!
        day_r = self.client.get('/api/crm/reports/?date_from=2026-11-30&date_to=2026-11-30')
        self.assertEqual(day_r.status_code, status.HTTP_200_OK)
        self.assertEqual(day_r.data['inquiries']['total'], 2)
        self.assertEqual(day_r.data['revenue']['draft_invoices_excluded'], 0)
        self.assertEqual(day_r.data['revenue']['cancelled_invoices_excluded'], 0)

        # Wide range (>62 days) switches to monthly granularity & folds 'ai agents' into 'AI Agents'
        today = timezone.localdate()
        wide_from = f'{min(2026, today.year)}-01-01'
        wide_to = f'{max(2026, today.year)}-12-31'
        wide_r = self.client.get(f'/api/crm/reports/?date_from={wide_from}&date_to={wide_to}')
        self.assertEqual(wide_r.status_code, status.HTTP_200_OK)
        self.assertEqual(wide_r.data['granularity'], 'month')
        ai_entries = [row for row in wide_r.data['popular_services'] if row['service'].lower() == 'ai agents']
        self.assertEqual(len(ai_entries), 1)
        self.assertEqual(ai_entries[0]['count'], 4)

        # Invalid date range on export endpoint returns 400
        self.assertEqual(self.client.get('/api/crm/reports/export/?date_from=2026-12-10&date_to=2026-12-01').status_code, status.HTTP_400_BAD_REQUEST)

        # Anonymous & non-staff blocked on export endpoint too
        for u in (None, self.non_staff):
            self.client.force_authenticate(user=u)
            er = self.client.get('/api/crm/reports/export/')
            self.assertIn(er.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
