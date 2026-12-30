"""
Comprehensive tests for Internal CRM Invoices & Manual Payments:
- Decimal-safe server-side arithmetic & ROUND_HALF_UP rounding (ignoring spoofed client totals)
- Unique invoice numbering (auto sequential & duplicate custom rejection)
- Date validation (due_date >= issue_date) & discount/tax bounds
- Manual status transitions: Draft -> Unpaid -> Overdue -> Cancelled; block direct Paid/Partially Paid without payment
- Partial & full manual payments: recompute paid_amount, balance, status, emit payment_received notification
- Overpayment rejected; card-number PAN rejected in reference/notes
- Draft-only delete protection; lock Paid/Cancelled invoices against edits/cancels/payments
- ReportLab PDF generation returns valid %PDF- bytes containing exact DB invoice number & totals
- Email send via configured Email Center (503 unconfigured / 502 failure keep Draft; success sets Sent + mirrors CRMEmailLog)
- Approved overdue scan marks due_date < today invoices Overdue and deduplicates alerts
- Strict RBAC: ONLY admin can access invoices/payments/PDF/send (sales, delivery, viewer, non-staff, anon blocked)

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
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

from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.invoice_utils import compute_invoice_totals, contains_possible_card_number
from core.models import (
    CRMClient,
    CRMDeal,
    CRMEmailLog,
    CRMInvoice,
    CRMNotification,
    CRMPayment,
    CRMProject,
)


class _FakeHTTPResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class CRMInvoicesAndPaymentsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(
            username='inv_nonstaff', email='nonstaff@example.test', password='Pw!1234567890', is_staff=False
        )
        self.admin_user = User.objects.create_user(
            username='inv_admin', email='admin@example.test', password='Pw!1234567890', is_staff=True
        )
        self.admin_user.groups.add(admin_grp)

        self.sales_user = User.objects.create_user(
            username='inv_sales', email='sales@example.test', password='Pw!1234567890', is_staff=True
        )
        self.sales_user.groups.add(sales_grp)

        self.delivery_user = User.objects.create_user(
            username='inv_delivery', email='delivery@example.test', password='Pw!1234567890', is_staff=True
        )
        self.delivery_user.groups.add(delivery_grp)

        self.viewer_user = User.objects.create_user(
            username='inv_viewer', email='viewer@example.test', password='Pw!1234567890', is_staff=True
        )
        self.viewer_user.groups.add(viewer_grp)

        self.crm_client = CRMClient.objects.create(
            id='cli-inv-1', company_name='Apex Global', contact_name='Sara Ali', email='sara@apex.test', country='Pakistan'
        )
        self.deal = CRMDeal.objects.create(
            id='deal-inv-1', client=self.crm_client, title='Apex AI Build',
            estimated_value='10000.00', currency='USD', owner=self.admin_user,
        )
        self.project = CRMProject.objects.create(
            id='prj-inv-1', name='Apex Delivery', client=self.crm_client, originating_deal=self.deal,
            status='Active', progress=50,
        )

    def test_decimal_arithmetic_rounding_and_card_number_guard(self):
        # 3 * 33.335 -> line = 100.01 (ROUND_HALF_UP); discount 10% = 10.00; base = 90.01; tax 15% = 13.50; total = 103.51
        res = compute_invoice_totals(
            [{'description': 'Dev hours', 'quantity': '3', 'rate': '33.335'}],
            discount_percent='10',
            tax_percent='15',
        )
        self.assertEqual(res['subtotal'], Decimal('100.01'))
        self.assertEqual(res['discount_amount'], Decimal('10.00'))
        self.assertEqual(res['tax_amount'], Decimal('13.50'))
        self.assertEqual(res['total'], Decimal('103.51'))

        # Luhn-valid test card pattern must be flagged
        self.assertTrue(contains_possible_card_number('Card 4111 1111 1111 1111'))
        self.assertFalse(contains_possible_card_number('WIRE-2026-99100234'))

    def test_create_validation_unique_numbers_and_pdf_export(self):
        self.client.force_authenticate(user=self.admin_user)
        today = timezone.localdate()
        due = today + timedelta(days=15)

        # Reject invalid due_date < issue_date, empty items, bad tax, negative rate
        for bad, label in (
            ({'client': self.crm_client.id, 'issue_date': today.isoformat(), 'due_date': (today - timedelta(days=1)).isoformat(), 'line_items': [{'description': 'A', 'quantity': 1, 'rate': 10}]}, 'due < issue'),
            ({'client': self.crm_client.id, 'issue_date': today.isoformat(), 'due_date': due.isoformat(), 'line_items': []}, 'empty items'),
            ({'client': self.crm_client.id, 'issue_date': today.isoformat(), 'due_date': due.isoformat(), 'tax_percent': '120', 'line_items': [{'description': 'A', 'quantity': 1, 'rate': 10}]}, 'tax > 100'),
            ({'client': self.crm_client.id, 'issue_date': today.isoformat(), 'due_date': due.isoformat(), 'line_items': [{'description': 'A', 'quantity': 1, 'rate': -5}]}, 'negative rate'),
            ({'client': self.crm_client.id, 'issue_date': today.isoformat(), 'due_date': due.isoformat(), 'notes': '4111 1111 1111 1111', 'line_items': [{'description': 'A', 'quantity': 1, 'rate': 10}]}, 'card PAN in notes'),
        ):
            r = self.client.post('/api/crm/invoices/', bad, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}')

        # Create invoice attempting to spoof total='0.01' -> server recomputes exact total
        r1 = self.client.post(
            '/api/crm/invoices/',
            {
                'client': self.crm_client.id,
                'project': self.project.id,
                'deal': self.deal.id,
                'issue_date': today.isoformat(),
                'due_date': due.isoformat(),
                'currency': 'GBP',
                'discount_percent': '10',
                'tax_percent': '5',
                'total': '0.01',  # spoof attempt MUST be ignored
                'paid_amount': '9999.00',  # spoof attempt MUST be ignored
                'line_items': [
                    {'description': 'Milestone 1', 'quantity': '2', 'rate': '1000.00'},
                    {'description': 'Setup Fee', 'quantity': '1', 'rate': '500.00'},
                ],
            },
            format='json',
        )
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        inv1_id = r1.data['id']
        inv1_num = r1.data['invoice_number']
        # subtotal=2500.00, disc 10%=250.00, taxable=2250.00, tax 5%=112.50, total=2362.50
        self.assertEqual(r1.data['subtotal'], '2500.00')
        self.assertEqual(r1.data['discount_amount'], '250.00')
        self.assertEqual(r1.data['tax_amount'], '112.50')
        self.assertEqual(r1.data['total'], '2362.50')
        self.assertEqual(r1.data['paid_amount'], '0.00')
        self.assertEqual(r1.data['balance'], '2362.50')
        self.assertEqual(r1.data['status'], 'Draft')

        # Duplicate custom invoice number rejected
        dup = self.client.post(
            '/api/crm/invoices/',
            {
                'invoice_number': inv1_num,
                'client': self.crm_client.id,
                'issue_date': today.isoformat(),
                'due_date': due.isoformat(),
                'line_items': [{'description': 'Item', 'quantity': 1, 'rate': 100}],
            },
            format='json',
        )
        self.assertEqual(dup.status_code, status.HTTP_400_BAD_REQUEST)

        # ReportLab PDF returns valid %PDF- bytes; decompress streams (ASCII85 + FlateDecode)
        # to verify rendered PDF totals match database totals exactly.
        pdf_r = self.client.get(f'/api/crm/invoices/{inv1_id}/pdf/')
        self.assertEqual(pdf_r.status_code, status.HTTP_200_OK)
        self.assertEqual(pdf_r['Content-Type'], 'application/pdf')
        self.assertEqual(pdf_r['X-Content-Type-Options'], 'nosniff')
        self.assertTrue(pdf_r.content.startswith(b'%PDF-'))
        import base64, zlib, re as _re
        chunks = []
        for m in _re.finditer(rb'stream\r?\n(.*?)\r?\n?endstream', pdf_r.content, _re.S):
            raw = m.group(1)
            for decoder in (
                lambda b: zlib.decompress(base64.a85decode(b, adobe=True)),
                lambda b: zlib.decompress(b),
                lambda b: b,
            ):
                try:
                    chunks.append(decoder(raw))
                    break
                except Exception:
                    continue
        streams = b'\n'.join(chunks)
        self.assertIn(inv1_num.encode('ascii'), streams)
        self.assertIn(b'2,362.50', streams)
        self.assertIn(b'2,500.00', streams)

        # Admin client detail surfaces real invoice
        cli_d = self.client.get(f'/api/crm/clients/{self.crm_client.id}/')
        self.assertFalse(cli_d.data['linked_modules']['invoices']['restricted'])
        self.assertEqual(cli_d.data['linked_modules']['invoices']['items'][0]['id'], inv1_id)

    def test_payments_partial_full_transitions_card_guard_and_notifications(self):
        self.client.force_authenticate(user=self.admin_user)
        today = timezone.localdate()
        inv = self.client.post(
            '/api/crm/invoices/',
            {
                'client': self.crm_client.id,
                'issue_date': today.isoformat(),
                'due_date': (today + timedelta(days=10)).isoformat(),
                'currency': 'USD',
                'line_items': [{'description': 'Web App', 'quantity': 1, 'rate': '1000.00'}],
            },
            format='json',
        ).data
        iid = inv['id']

        # Cannot manually mark Paid or Partially Paid without recording a payment
        self.assertEqual(self.client.post(f'/api/crm/invoices/{iid}/status/', {'status': 'Paid'}, format='json').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.post(f'/api/crm/invoices/{iid}/status/', {'status': 'Partially Paid'}, format='json').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.patch(f'/api/crm/invoices/{iid}/', {'status': 'Paid'}, format='json').status_code, status.HTTP_400_BAD_REQUEST)

        # Reject card number in payment reference
        self.assertEqual(
            self.client.post(
                f'/api/crm/invoices/{iid}/payments/',
                {'amount': '200.00', 'payment_date': today.isoformat(), 'method': 'Wire Transfer', 'reference': '4111-1111-1111-1111'},
                format='json',
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Partial payment: 400.00 -> Partially Paid, balance 600.00, payment_received notification created
        p1 = self.client.post(
            f'/api/crm/invoices/{iid}/payments/',
            {'amount': '400.00', 'payment_date': today.isoformat(), 'method': 'Bank Transfer (SWIFT)', 'reference': 'SWIFT-1001'},
            format='json',
        )
        self.assertEqual(p1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(p1.data['invoice']['status'], 'Partially Paid')
        self.assertEqual(p1.data['invoice']['paid_amount'], '400.00')
        self.assertEqual(p1.data['invoice']['balance'], '600.00')
        self.assertTrue(CRMNotification.objects.filter(recipient=self.admin_user, event_type='payment_received', related_id=iid).exists())

        # Overpayment (700 > 600) rejected
        self.assertEqual(
            self.client.post(
                f'/api/crm/invoices/{iid}/payments/',
                {'amount': '700.00', 'payment_date': today.isoformat(), 'method': 'Wire Transfer'},
                format='json',
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        # Cannot delete or cancel invoice with recorded payments
        self.assertEqual(self.client.delete(f'/api/crm/invoices/{iid}/').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.post(f'/api/crm/invoices/{iid}/status/', {'status': 'Cancelled'}, format='json').status_code, status.HTTP_400_BAD_REQUEST)
        # Cannot modify line items after payment recorded
        self.assertEqual(self.client.patch(f'/api/crm/invoices/{iid}/', {'line_items': [{'description': 'New', 'quantity': 1, 'rate': '100.00'}]}, format='json').status_code, status.HTTP_400_BAD_REQUEST)

        # Final payment: 600.00 -> Paid, balance 0.00, locked against edits/deletes/payments
        p2 = self.client.post(
            f'/api/crm/invoices/{iid}/payments/',
            {'amount': '600.00', 'payment_date': today.isoformat(), 'method': 'Bank Transfer (ACH)', 'reference': 'ACH-2002'},
            format='json',
        )
        self.assertEqual(p2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(p2.data['invoice']['status'], 'Paid')
        self.assertEqual(p2.data['invoice']['balance'], '0.00')
        self.assertEqual(self.client.patch(f'/api/crm/invoices/{iid}/', {'notes': 'edit'}, format='json').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            self.client.post(f'/api/crm/invoices/{iid}/payments/', {'amount': '1.00', 'payment_date': today.isoformat()}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_send_via_email_center_and_overdue_automation(self):
        self.client.force_authenticate(user=self.admin_user)
        past = timezone.localdate() - timedelta(days=5)
        inv = self.client.post(
            '/api/crm/invoices/',
            {
                'client': self.crm_client.id,
                'issue_date': (past - timedelta(days=10)).isoformat(),
                'due_date': past.isoformat(),
                'currency': 'USD',
                'line_items': [{'description': 'Retainer', 'quantity': 1, 'rate': '500.00'}],
            },
            format='json',
        ).data
        iid = inv['id']

        # Unconfigured email -> 503, status stays Draft
        with override_settings(RESEND_API_KEY='', BREVO_API_KEY='', EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD=''):
            unconf = self.client.post(f'/api/crm/invoices/{iid}/send/')
        self.assertEqual(unconf.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(CRMInvoice.objects.get(pk=iid).status, 'Draft')

        # Successful send via Resend -> Sent, mirrored in CRMEmailLog
        with override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY=''):
            fake_bytes = json.dumps({'id': 'inv-msg-1'}).encode('utf-8')
            with patch('core.emails.urllib.request.urlopen', return_value=_FakeHTTPResponse(fake_bytes)):
                sent = self.client.post(f'/api/crm/invoices/{iid}/send/')
        self.assertEqual(sent.status_code, status.HTTP_200_OK)
        self.assertEqual(sent.data['invoice']['status'], 'Sent')
        self.assertTrue(CRMEmailLog.objects.filter(client=self.crm_client, provider_message_id='inv-msg-1').exists())

        # Overdue scan flags past-due Sent invoice and deduplicates alerts
        o1 = self.client.post('/api/crm/invoices/check-overdue/')
        o2 = self.client.post('/api/crm/invoices/check-overdue/')
        self.assertEqual(o1.data['flagged_overdue'], 1)
        self.assertEqual(o1.data['notifications_created'], 1)
        self.assertEqual(o2.data['notifications_created'], 0)
        self.assertEqual(CRMInvoice.objects.get(pk=iid).status, 'Overdue')
        self.assertTrue(CRMNotification.objects.filter(recipient=self.admin_user, event_type='overdue_invoice', related_id=iid).exists())

    def test_rbac_admin_only_for_all_invoice_and_payment_endpoints(self):
        today = timezone.localdate()
        inv = CRMInvoice.objects.create(
            id='inv-rbac', invoice_number='INV-RBAC-0001', client=self.crm_client,
            issue_date=today, due_date=today + timedelta(days=7),
            subtotal=Decimal('100.00'), total=Decimal('100.00'), balance=Decimal('100.00'),
        )
        for user in (None, self.non_staff, self.sales_user, self.delivery_user, self.viewer_user):
            self.client.force_authenticate(user=user)
            expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
            for method, url in (
                ('get', '/api/crm/invoices/'),
                ('post', '/api/crm/invoices/'),
                ('get', f'/api/crm/invoices/{inv.id}/'),
                ('patch', f'/api/crm/invoices/{inv.id}/'),
                ('delete', f'/api/crm/invoices/{inv.id}/'),
                ('get', f'/api/crm/invoices/{inv.id}/pdf/'),
                ('post', f'/api/crm/invoices/{inv.id}/send/'),
                ('post', f'/api/crm/invoices/{inv.id}/payments/'),
                ('post', '/api/crm/invoices/check-overdue/'),
            ):
                r = getattr(self.client, method)(url, {}, format='json')
                self.assertIn(r.status_code, expected, f'{user} got {r.status_code} on {method.upper()} {url}')

    def test_qa_regressions_nonfinite_overflow_cross_client_and_lifecycle(self):
        """Regression tests for QA-discovered defects in Invoices & Payments."""
        # 1. Non-finite (NaN / Infinity), boolean, and max_digits=12 overflow inputs must raise ValueError (-> 400), never 500
        for bad_items, disc, tax, label in (
            ([{'description': 'X', 'quantity': 'NaN', 'rate': '10'}], '0', '0', 'NaN qty'),
            ([{'description': 'X', 'quantity': 'Infinity', 'rate': '10'}], '0', '0', 'Infinity qty'),
            ([{'description': 'X', 'quantity': '1', 'rate': '-Infinity'}], '0', '0', '-Infinity rate'),
            ([{'description': 'X', 'quantity': True, 'rate': '10'}], '0', '0', 'bool qty'),
            ([{'description': 'X', 'quantity': '1', 'rate': '10'}], 'Infinity', '0', 'Infinity discount'),
            ([{'description': 'X', 'quantity': '1', 'rate': '10'}], '0', 'NaN', 'NaN tax'),
            ([{'description': 'X', 'quantity': '100000000', 'rate': '200'}], '0', '0', 'overflow total'),
        ):
            with self.assertRaises(ValueError, msg=f'Expected ValueError for {label}'):
                compute_invoice_totals(bad_items, disc, tax)

        self.client.force_authenticate(user=self.admin_user)
        today = timezone.localdate()

        # 2. Cross-client project/deal mismatch and symbols-only custom invoice_number must be rejected (400)
        other_client = CRMClient.objects.create(
            id='cli-inv-2', company_name='Other Co', contact_name='Zain', email='zain@other.test'
        )
        other_deal = CRMDeal.objects.create(
            id='deal-inv-2', client=other_client, title='Other Deal',
            estimated_value='500.00', currency='USD', owner=self.admin_user,
        )
        other_project = CRMProject.objects.create(
            id='prj-inv-2', name='Other Project', client=other_client, originating_deal=other_deal,
        )
        for payload, label in (
            ({
                'client': self.crm_client.id, 'project': other_project.id,
                'issue_date': today.isoformat(), 'due_date': today.isoformat(),
                'line_items': [{'description': 'Work', 'quantity': 1, 'rate': 100}],
            }, 'cross-client project'),
            ({
                'client': self.crm_client.id, 'deal': other_deal.id,
                'issue_date': today.isoformat(), 'due_date': today.isoformat(),
                'line_items': [{'description': 'Work', 'quantity': 1, 'rate': 100}],
            }, 'cross-client deal'),
            ({
                'client': self.crm_client.id, 'project': self.project.id, 'deal': other_deal.id,
                'issue_date': today.isoformat(), 'due_date': today.isoformat(),
                'line_items': [{'description': 'Work', 'quantity': 1, 'rate': 100}],
            }, 'project/deal mismatch'),
            ({
                'client': self.crm_client.id, 'invoice_number': '!!!###',
                'issue_date': today.isoformat(), 'due_date': today.isoformat(),
                'line_items': [{'description': 'Work', 'quantity': 1, 'rate': 100}],
            }, 'symbols-only invoice number'),
            ({
                'client': self.crm_client.id, 'recipient_email': 'not-an-email',
                'issue_date': today.isoformat(), 'due_date': today.isoformat(),
                'line_items': [{'description': 'Work', 'quantity': 1, 'rate': 100}],
            }, 'invalid recipient email'),
        ):
            r = self.client.post('/api/crm/invoices/', payload, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST, f'Failed to reject {label}')

        # 3. Same-day due_date == issue_date is valid; Draft edit recomputes balance; Draft delete succeeds
        inv = self.client.post(
            '/api/crm/invoices/',
            {
                'client': self.crm_client.id,
                'issue_date': today.isoformat(),
                'due_date': today.isoformat(),
                'currency': 'EUR',
                'line_items': [{'description': 'Consulting', 'quantity': 1, 'rate': '300.00'}],
            },
            format='json',
        )
        self.assertEqual(inv.status_code, status.HTTP_201_CREATED)
        draft_id = inv.data['id']
        edited = self.client.patch(
            f'/api/crm/invoices/{draft_id}/',
            {'line_items': [{'description': 'Consulting+', 'quantity': 2, 'rate': '200.00'}]},
            format='json',
        )
        self.assertEqual(edited.status_code, status.HTTP_200_OK)
        self.assertEqual(edited.data['total'], '400.00')
        self.assertEqual(edited.data['balance'], '400.00')

        # 4. Send failure (502) keeps Draft status and persists last_send_error
        with override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY=''):
            with patch('core.crm_invoices_views.send_crm_email', return_value={
                'accepted': False, 'provider': 'resend', 'status': 'failed',
                'error_message': 'Simulated upstream 502 error', 'sender': 'noreply@brixellabs.com',
            }):
                fail_send = self.client.post(f'/api/crm/invoices/{draft_id}/send/')
        self.assertEqual(fail_send.status_code, status.HTTP_502_BAD_GATEWAY)
        reloaded = CRMInvoice.objects.get(pk=draft_id)
        self.assertEqual(reloaded.status, 'Draft')
        self.assertIn('Simulated upstream 502', reloaded.last_send_error)

        # 5. Record payment with special chars & long reference -> PDF renders cleanly without crashing
        pay = self.client.post(
            f'/api/crm/invoices/{draft_id}/payments/',
            {
                'amount': '100.00', 'payment_date': today.isoformat(),
                'method': 'Wire Transfer',
                'reference': 'A&B <Wire> ' + ('X' * 80),
            },
            format='json',
        )
        self.assertEqual(pay.status_code, status.HTTP_201_CREATED)
        pdf_r = self.client.get(f'/api/crm/invoices/{draft_id}/pdf/')
        self.assertEqual(pdf_r.status_code, status.HTTP_200_OK)
        self.assertTrue(pdf_r.content.startswith(b'%PDF-'))

        # 6. Currency filter, search, and Draft cancel/delete lifecycle
        d2 = self.client.post(
            '/api/crm/invoices/',
            {
                'client': self.crm_client.id, 'currency': 'GBP',
                'issue_date': today.isoformat(), 'due_date': (today + timedelta(days=5)).isoformat(),
                'line_items': [{'description': 'UK Retainer', 'quantity': 1, 'rate': '500.00'}],
            },
            format='json',
        ).data['id']
        eur_list = self.client.get('/api/crm/invoices/?currency=EUR&sort=-total')
        self.assertEqual(eur_list.status_code, status.HTTP_200_OK)
        self.assertEqual([r['id'] for r in eur_list.data['results']], [draft_id])

        cancelled = self.client.post(f'/api/crm/invoices/{d2}/status/', {'status': 'Cancelled', 'reason': 'Client paused'}, format='json')
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK)
        self.assertEqual(cancelled.data['status'], 'Cancelled')
        self.assertEqual(self.client.post(f'/api/crm/invoices/{d2}/send/').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            self.client.post(f'/api/crm/invoices/{d2}/payments/', {'amount': '50.00', 'payment_date': today.isoformat()}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(self.client.delete(f'/api/crm/invoices/{d2}/').status_code, status.HTTP_400_BAD_REQUEST)

        # Fresh Draft with zero payments deletes cleanly
        d3 = self.client.post(
            '/api/crm/invoices/',
            {
                'client': self.crm_client.id,
                'issue_date': today.isoformat(), 'due_date': today.isoformat(),
                'line_items': [{'description': 'Disposable Draft', 'quantity': 1, 'rate': '10.00'}],
            },
            format='json',
        ).data['id']
        self.assertEqual(self.client.delete(f'/api/crm/invoices/{d3}/').status_code, status.HTTP_200_OK)
        self.assertFalse(CRMInvoice.objects.filter(pk=d3).exists())

        # 7. Overdue scan does NOT mark Draft or Cancelled invoices as Overdue
        past = today - timedelta(days=10)
        CRMInvoice.objects.create(
            id='inv-past-draft', invoice_number='INV-PAST-DRAFT', client=self.crm_client,
            issue_date=past - timedelta(days=5), due_date=past,
            subtotal=Decimal('100.00'), total=Decimal('100.00'), balance=Decimal('100.00'), status='Draft',
        )
        scan = self.client.post('/api/crm/invoices/check-overdue/')
        self.assertEqual(scan.status_code, status.HTTP_200_OK)
        self.assertEqual(CRMInvoice.objects.get(pk='inv-past-draft').status, 'Draft')
