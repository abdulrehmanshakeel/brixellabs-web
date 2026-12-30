"""
Internal CRM Invoices & Manual Payments API views.
- Strictly CRM Admin only ('invoices' section in ROLE_ACCESS_MATRIX).
- Zero payment gateway integration; zero card credentials stored.
- Server-side Decimal-safe totals (ROUND_HALF_UP) and professional ReportLab PDF export.
- Never marks an invoice Paid/Partially Paid without an authorized recorded CRMPayment.
- Sends invoice email ONLY through configured Email Center (CRMEmailLog mirrored).
"""

import re
import uuid
from decimal import Decimal
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasCRMSectionAccess
from .crm_views import _get_client_ip
from .emails import get_email_integration_status, send_crm_email
from .invoice_utils import generate_invoice_pdf_bytes, q2
from .models import (
    AuditLog,
    CRMEmailLog,
    CRMInvoice,
    CRMInvoiceActivity,
    CRMPayment,
)
from .notifications_service import notify_role_users
from .serializers import (
    CRMInvoiceDetailSerializer,
    CRMInvoiceSerializer,
    CRMInvoiceStatusActionSerializer,
    CRMPaymentSerializer,
)

INVOICE_ALLOWED_SORTS = {
    'issue_date': 'issue_date',
    '-issue_date': '-issue_date',
    'due_date': 'due_date',
    '-due_date': '-due_date',
    'total': 'total',
    '-total': '-total',
    'balance': 'balance',
    '-balance': '-balance',
    'created_at': 'created_at',
    '-created_at': '-created_at',
}

# Valid manual status transitions (Paid & Partially Paid can ONLY come from recorded CRMPayment!)
ALLOWED_MANUAL_TRANSITIONS = {
    'Draft': {'Unpaid', 'Cancelled'},
    'Sent': {'Unpaid', 'Overdue', 'Cancelled'},
    'Unpaid': {'Overdue', 'Cancelled'},
    'Partially Paid': {'Overdue', 'Cancelled'},
    'Overdue': {'Cancelled'},
    'Paid': set(),
    'Cancelled': set(),
}


def _generate_unique_invoice_number():
    year = timezone.localdate().year
    prefix = f"INV-{year}-"
    existing = (
        CRMInvoice.objects.filter(invoice_number__startswith=prefix)
        .values_list('invoice_number', flat=True)
    )
    max_seq = 0
    for code in existing:
        m = re.match(rf'^INV-{year}-(\d+)$', code)
        if m:
            max_seq = max(max_seq, int(m.group(1)))
    return f"{prefix}{max_seq + 1:04d}"


def _record_invoice_activity(invoice, action, summary, actor):
    return CRMInvoiceActivity.objects.create(
        id=f"iact-{uuid.uuid4().hex[:8]}",
        invoice=invoice,
        action=action,
        summary=summary,
        actor=actor or 'System',
    )


def _sync_invoice_payment_totals(invoice):
    total_paid = invoice.payments.aggregate(s=Sum('amount'))['s'] or Decimal('0.00')
    paid_q = q2(total_paid)
    balance_q = q2(max(Decimal('0.00'), invoice.total - paid_q))
    invoice.paid_amount = paid_q
    invoice.balance = balance_q
    if invoice.status != 'Cancelled':
        if paid_q >= invoice.total and invoice.total > Decimal('0.00'):
            invoice.status = 'Paid'
        elif paid_q > Decimal('0.00'):
            invoice.status = 'Partially Paid'
    invoice.save(update_fields=['paid_amount', 'balance', 'status', 'updated_at'])


class CRMInvoiceListView(APIView):
    crm_section = 'invoices'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        qs = CRMInvoice.objects.select_related('client', 'project', 'deal').annotate(
            _payment_count=Count('payments')
        )
        params = request.query_params

        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(invoice_number__icontains=search)
                | Q(client__company_name__icontains=search)
                | Q(client__contact_name__icontains=search)
                | Q(recipient_email__icontains=search)
                | Q(project__name__icontains=search)
                | Q(deal__title__icontains=search)
            )

        status_filter = (params.get('status') or '').strip()
        if status_filter and status_filter.lower() != 'all':
            qs = qs.filter(status__iexact=status_filter)

        currency = (params.get('currency') or '').strip().upper()
        if currency and currency != 'ALL':
            qs = qs.filter(currency=currency)

        client_id = (params.get('client') or '').strip()
        if client_id:
            qs = qs.filter(client_id=client_id)

        sort_key = (params.get('sort') or '-created_at').strip()
        qs = qs.order_by(INVOICE_ALLOWED_SORTS.get(sort_key, '-created_at'))

        grouped = {
            row['status']: row['count']
            for row in CRMInvoice.objects.values('status').annotate(count=Count('id'))
        }
        outstanding_by_currency = [
            {'currency': row['currency'], 'balance': str(row['bal'] or Decimal('0.00'))}
            for row in CRMInvoice.objects.exclude(status__in=['Paid', 'Cancelled', 'Draft'])
            .values('currency')
            .annotate(bal=Sum('balance'))
            .order_by('currency')
        ]
        summary = {
            'total': sum(grouped.values()),
            'draft': grouped.get('Draft', 0),
            'sent': grouped.get('Sent', 0),
            'unpaid': grouped.get('Unpaid', 0),
            'partially_paid': grouped.get('Partially Paid', 0),
            'paid': grouped.get('Paid', 0),
            'overdue': grouped.get('Overdue', 0),
            'cancelled': grouped.get('Cancelled', 0),
            'outstanding_by_currency': outstanding_by_currency,
        }

        try:
            page = max(1, int(params.get('page') or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(params.get('page_size') or 15)))
        except (TypeError, ValueError):
            page_size = 15

        total_count = qs.count()
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * page_size
        items = qs[offset:offset + page_size]

        return Response({
            'count': total_count,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'summary': summary,
            'email_status': get_email_integration_status(),
            'results': CRMInvoiceSerializer(items, many=True).data,
        })

    def post(self, request):
        serializer = CRMInvoiceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        client = serializer.validated_data['client']
        recip = serializer.validated_data.get('recipient_email') or client.email
        custom_number = serializer.validated_data.get('invoice_number') or ''

        for attempt in range(5):
            inv_num = custom_number or _generate_unique_invoice_number()
            try:
                with transaction.atomic():
                    inv = serializer.save(
                        id=f"inv-{uuid.uuid4().hex[:8]}",
                        invoice_number=inv_num,
                        recipient_email=recip,
                        paid_amount=Decimal('0.00'),
                        balance=serializer.validated_data['total'],
                        status='Draft',
                        created_by=request.user.username,
                    )
                    _record_invoice_activity(
                        inv, 'Invoice Created',
                        f"Draft invoice {inv.invoice_number} created ({inv.currency} {inv.total}).",
                        request.user.username,
                    )
                    AuditLog.objects.create(
                        action='CRM Invoice Created',
                        details=f"Invoice {inv.invoice_number} ({inv.currency} {inv.total}) created.",
                        user=request.user.username,
                        ip_address=_get_client_ip(request),
                    )
                break
            except IntegrityError:
                if custom_number or attempt == 4:
                    return Response(
                        {'invoice_number': [f"Invoice number '{inv_num}' is already in use."]},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        inv = CRMInvoice.objects.select_related('client', 'project', 'deal').prefetch_related('payments', 'activities').get(pk=inv.id)
        return Response(CRMInvoiceDetailSerializer(inv).data, status=status.HTTP_201_CREATED)


class CRMInvoiceDetailView(APIView):
    crm_section = 'invoices'
    permission_classes = [HasCRMSectionAccess]

    def _get(self, invoice_id):
        return (
            CRMInvoice.objects.select_related('client', 'project', 'deal')
            .prefetch_related('payments', 'activities')
            .filter(pk=invoice_id)
            .first()
        )

    def get(self, request, invoice_id):
        inv = self._get(invoice_id)
        if not inv:
            return Response({'detail': 'Invoice not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMInvoiceDetailSerializer(inv).data)

    def patch(self, request, invoice_id):
        # Never allow status changes via generic PATCH (must use /status/, /send/, or /payments/)
        if 'status' in request.data:
            return Response(
                {'detail': 'Use the status transition, send, or record-payment endpoints to change invoice status.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            inv = CRMInvoice.objects.select_for_update().filter(pk=invoice_id).first()
            if not inv:
                return Response({'detail': 'Invoice not found.'}, status=status.HTTP_404_NOT_FOUND)

            if inv.status in ('Paid', 'Cancelled'):
                return Response(
                    {'detail': f"Cannot edit a '{inv.status}' invoice."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if inv.paid_amount > Decimal('0.00') and any(k in request.data for k in ('line_items', 'discount_percent', 'tax_percent', 'currency')):
                return Response(
                    {'detail': 'Cannot modify line items, tax, discount, or currency after payments have been recorded.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            serializer = CRMInvoiceSerializer(inv, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)

            inv = serializer.save()
            inv.balance = q2(max(Decimal('0.00'), inv.total - inv.paid_amount))
            inv.save(update_fields=['balance', 'updated_at'])
            _record_invoice_activity(
                inv, 'Invoice Updated',
                f"Invoice {inv.invoice_number} updated (total={inv.currency} {inv.total}).",
                request.user.username,
            )
            AuditLog.objects.create(
                action='CRM Invoice Updated',
                details=f"Invoice {inv.invoice_number} updated.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        return Response(CRMInvoiceDetailSerializer(self._get(inv.id)).data)

    def delete(self, request, invoice_id):
        with transaction.atomic():
            inv = CRMInvoice.objects.select_for_update().filter(pk=invoice_id).first()
            if not inv:
                return Response({'detail': 'Invoice not found.'}, status=status.HTTP_404_NOT_FOUND)
            if inv.status != 'Draft' or inv.payments.exists():
                return Response(
                    {'detail': 'Only Draft invoices with zero recorded payments can be deleted. Cancel issued invoices instead.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            num = inv.invoice_number
            inv.delete()
            AuditLog.objects.create(
                action='CRM Invoice Deleted',
                details=f"Draft invoice {num} deleted.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
        return Response({'detail': 'Draft invoice deleted.'}, status=status.HTTP_200_OK)


class CRMInvoiceStatusView(APIView):
    """Validates explicit manual transitions (never allows Paid/Partially Paid without a payment)."""

    crm_section = 'invoices'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, invoice_id):
        if request.data.get('status') in ('Paid', 'Partially Paid'):
            return Response(
                {'detail': 'Invoices cannot be manually marked Paid or Partially Paid without recording an authorized payment entry.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ser = CRMInvoiceStatusActionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        next_status = ser.validated_data['status']
        reason = ser.validated_data.get('reason', '')

        with transaction.atomic():
            inv = CRMInvoice.objects.select_for_update().filter(pk=invoice_id).first()
            if not inv:
                return Response({'detail': 'Invoice not found.'}, status=status.HTTP_404_NOT_FOUND)

            if next_status not in ALLOWED_MANUAL_TRANSITIONS.get(inv.status, set()):
                return Response(
                    {'detail': f"Invalid transition from '{inv.status}' to '{next_status}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if next_status == 'Cancelled' and inv.paid_amount > Decimal('0.00'):
                return Response(
                    {'detail': 'Cannot cancel an invoice that already has recorded payments.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            old_status = inv.status
            inv.status = next_status
            if next_status == 'Cancelled':
                inv.cancelled_at = timezone.now()
                inv.cancelled_reason = reason
            inv.save(update_fields=['status', 'cancelled_at', 'cancelled_reason', 'updated_at'])
            msg = f"Status changed '{old_status}' -> '{next_status}'."
            if reason:
                msg += f" Reason: {reason}"
            _record_invoice_activity(inv, f"Invoice {next_status}", msg, request.user.username)
            AuditLog.objects.create(
                action=f"CRM Invoice {next_status}",
                details=f"Invoice {inv.invoice_number}: {msg}",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
            if next_status == 'Cancelled':
                from .automation_engine import cancel_pending_runs
                cancel_pending_runs(
                    'invoice', inv.id, trigger_event='invoice_due_overdue',
                    reason='Invoice cancelled.',
                )

        inv = CRMInvoice.objects.select_related('client', 'project', 'deal').prefetch_related('payments', 'activities').get(pk=inv.id)
        return Response(CRMInvoiceDetailSerializer(inv).data)


class CRMInvoicePaymentCreateView(APIView):
    """Records an authorized manual payment entry and recomputes paid_amount/balance/status atomically."""

    crm_section = 'invoices'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, invoice_id):
        with transaction.atomic():
            inv = CRMInvoice.objects.select_for_update().filter(pk=invoice_id).first()
            if not inv:
                return Response({'detail': 'Invoice not found.'}, status=status.HTTP_404_NOT_FOUND)
            if inv.status == 'Cancelled':
                return Response({'detail': 'Cannot record a payment against a cancelled invoice.'}, status=status.HTTP_400_BAD_REQUEST)
            if inv.status == 'Paid' or inv.balance <= Decimal('0.00'):
                return Response({'detail': 'Invoice is already fully paid.'}, status=status.HTTP_400_BAD_REQUEST)

            ser = CRMPaymentSerializer(data=request.data)
            ser.is_valid(raise_exception=True)
            amt = q2(ser.validated_data['amount'])
            if amt > inv.balance:
                return Response(
                    {'amount': [f"Payment amount ({inv.currency} {amt}) exceeds remaining balance ({inv.currency} {inv.balance})."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            payment = ser.save(
                id=f"pay-{uuid.uuid4().hex[:8]}",
                invoice=inv,
                amount=amt,
                recorded_by=request.user,
                recorded_by_username=request.user.username,
            )
            _sync_invoice_payment_totals(inv)
            _record_invoice_activity(
                inv, 'Payment Recorded',
                f"Recorded {inv.currency} {amt} via {payment.method} (ref: {payment.reference or 'n/a'}). Balance: {inv.currency} {inv.balance}.",
                request.user.username,
            )
            AuditLog.objects.create(
                action='CRM Payment Recorded',
                details=f"Payment #{payment.id} of {inv.currency} {amt} recorded for {inv.invoice_number}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
            notify_role_users(
                ('admin',),
                event_type='payment_received',
                title=f"Payment received: {inv.invoice_number}",
                message=f"{inv.currency} {amt} recorded via {payment.method}. Remaining balance: {inv.currency} {inv.balance}.",
                severity='success',
                related_type='invoice',
                related_id=inv.id,
                link_path='/admin/crm/invoices',
                dedupe_key=f"payment_received:{payment.id}",
            )
            if inv.status == 'Paid' or inv.balance <= Decimal('0.00'):
                from .automation_engine import cancel_pending_runs
                cancel_pending_runs(
                    'invoice', inv.id, trigger_event='invoice_due_overdue',
                    reason='Invoice paid in full.',
                )

        inv = CRMInvoice.objects.select_related('client', 'project', 'deal').prefetch_related('payments', 'activities').get(pk=inv.id)
        return Response({
            'payment': CRMPaymentSerializer(payment).data,
            'invoice': CRMInvoiceDetailSerializer(inv).data,
        }, status=status.HTTP_201_CREATED)


class CRMInvoicePDFView(APIView):
    """Exports a branded ReportLab PDF whose totals match the saved database record exactly."""

    crm_section = 'invoices'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, invoice_id):
        inv = (
            CRMInvoice.objects.select_related('client', 'project', 'deal')
            .prefetch_related('payments')
            .filter(pk=invoice_id)
            .first()
        )
        if not inv:
            return Response({'detail': 'Invoice not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            pdf_bytes = generate_invoice_pdf_bytes(inv)
        except ImportError:
            return Response(
                {'detail': 'PDF library (reportlab) is not installed on this server.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        safe_num = re.sub(r'[^a-zA-Z0-9_-]', '_', inv.invoice_number)
        resp = HttpResponse(pdf_bytes, content_type='application/pdf')
        resp['Content-Disposition'] = f'attachment; filename="BrixelLabs_{safe_num}.pdf"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-cache, no-store, must-revalidate'
        return resp


class CRMInvoiceSendView(APIView):
    """Sends an invoice email strictly via the configured Email Center and mirrors CRMEmailLog."""

    crm_section = 'invoices'
    permission_classes = [HasCRMSectionAccess]
    throttle_scope = 'crm_email_send'

    def post(self, request, invoice_id):
        inv = CRMInvoice.objects.select_related('client').filter(pk=invoice_id).first()
        if not inv:
            return Response({'detail': 'Invoice not found.'}, status=status.HTTP_404_NOT_FOUND)
        if inv.status in ('Cancelled', 'Paid'):
            return Response({'detail': f"Cannot email a '{inv.status}' invoice."}, status=status.HTTP_400_BAD_REQUEST)

        recipient = (inv.recipient_email or inv.client.email or '').strip().lower()
        if not recipient or '@' not in recipient:
            return Response({'detail': 'A valid recipient email address is required.'}, status=status.HTTP_400_BAD_REQUEST)

        email_status = get_email_integration_status()
        if not email_status['configured']:
            inv.last_send_error = email_status['reason']
            inv.save(update_fields=['last_send_error', 'updated_at'])
            _record_invoice_activity(inv, 'Invoice Send Failed', 'NOT marked Sent: email provider not configured.', request.user.username)
            return Response(
                {'detail': email_status['reason'], 'configured': False},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        subject = f"Invoice {inv.invoice_number} from BrixelLabs ({inv.currency} {inv.total:,.2f})"
        body_text = (
            f"Hi {inv.client.contact_name or inv.client.company_name or 'there'},\n\n"
            f"Please find invoice {inv.invoice_number} issued on {inv.issue_date.isoformat()}.\n"
            f"Total: {inv.currency} {inv.total:,.2f}\n"
            f"Paid: {inv.currency} {inv.paid_amount:,.2f}\n"
            f"Balance Due: {inv.currency} {inv.balance:,.2f}\n"
            f"Due Date: {inv.due_date.isoformat()}\n\n"
            f"Please settle via agreed bank transfer channels and do not send payment card details via email.\n\n"
            f"--\nBrixelLabs\nhttps://www.brixellabs.com/"
        )
        dispatch = send_crm_email(
            recipient_email=recipient,
            recipient_name=inv.client.contact_name or inv.client.company_name,
            subject=subject,
            body_text=body_text,
        )

        with transaction.atomic():
            log_entry = CRMEmailLog.objects.create(
                id=f"eml-{uuid.uuid4().hex[:8]}",
                client=inv.client,
                recipient_email=recipient,
                recipient_name=inv.client.contact_name or inv.client.company_name or '',
                sender_email=dispatch.get('sender', ''),
                sent_by_user=request.user,
                sent_by_username=request.user.username,
                subject=subject[:255],
                body_text=body_text,
                provider=dispatch.get('provider', 'none'),
                provider_message_id=dispatch.get('provider_message_id', '')[:255],
                delivery_status=dispatch.get('status', 'failed'),
                status_evidence=dispatch.get('status_evidence', '')[:255],
                error_message=dispatch.get('error_message', ''),
            )
            if not dispatch['accepted']:
                inv.last_send_error = dispatch.get('error_message') or 'Email provider failed.'
                inv.save(update_fields=['last_send_error', 'updated_at'])
                _record_invoice_activity(inv, 'Invoice Send Failed', f"Send failed via {dispatch.get('provider')}; status remains '{inv.status}'.", request.user.username)
                return Response({'detail': inv.last_send_error, 'email_log_id': log_entry.id}, status=status.HTTP_502_BAD_GATEWAY)

            inv.sent_at = timezone.now()
            inv.sent_by = request.user.username
            inv.last_send_error = ''
            if inv.status == 'Draft':
                inv.status = 'Sent'
            inv.save(update_fields=['status', 'sent_at', 'sent_by', 'last_send_error', 'updated_at'])
            _record_invoice_activity(inv, 'Invoice Sent', f"Invoice emailed to {recipient} via {dispatch.get('provider')} ({dispatch.get('status')}).", request.user.username)
            AuditLog.objects.create(
                action='CRM Invoice Sent',
                details=f"Invoice {inv.invoice_number} submitted via {dispatch.get('provider')}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        inv = CRMInvoice.objects.select_related('client', 'project', 'deal').prefetch_related('payments', 'activities').get(pk=inv.id)
        return Response({
            'invoice': CRMInvoiceDetailSerializer(inv).data,
            'email_log_id': log_entry.id,
            'delivery_status': log_entry.delivery_status,
        })


class CRMInvoiceCheckOverdueView(APIView):
    """Approved explicit automation endpoint to flag real overdue invoices and emit deduplicated alerts."""

    crm_section = 'invoices'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request):
        today = timezone.localdate()
        candidate_ids = list(
            CRMInvoice.objects.filter(
                status__in=['Sent', 'Unpaid', 'Partially Paid'],
                due_date__lt=today,
                balance__gt=Decimal('0.00'),
            ).values_list('id', flat=True)
        )

        flagged = 0
        notified = 0
        for cid in candidate_ids:
            with transaction.atomic():
                inv = CRMInvoice.objects.select_for_update().select_related('client').filter(pk=cid).first()
                if not inv or inv.status not in ('Sent', 'Unpaid', 'Partially Paid') or inv.balance <= Decimal('0.00'):
                    continue
                old = inv.status
                inv.status = 'Overdue'
                inv.save(update_fields=['status', 'updated_at'])
                _record_invoice_activity(
                    inv, 'Marked Overdue',
                    f"Invoice crossed due date ({inv.due_date.isoformat()}); status '{old}' -> 'Overdue'.",
                    request.user.username,
                )
                flagged += 1
                notified += notify_role_users(
                    ('admin',),
                    event_type='overdue_invoice',
                    title=f"Overdue invoice: {inv.invoice_number}",
                    message=f"{inv.client.company_name or inv.client.contact_name} owes {inv.currency} {inv.balance:,.2f} (due {inv.due_date.isoformat()}).",
                    severity='warning',
                    related_type='invoice',
                    related_id=inv.id,
                    link_path='/admin/crm/invoices',
                    dedupe_key=f"overdue_invoice:{inv.id}:{today.isoformat()}",
                )
                from .automation_engine import enqueue_automation_event
                enqueue_automation_event(
                    'invoice_due_overdue', 'invoice', inv.id,
                    payload={
                        'invoice_number': inv.invoice_number, 'status': 'Overdue',
                        'currency': inv.currency, 'total': str(inv.total),
                        'balance': str(inv.balance),
                        'days_overdue': (today - inv.due_date).days,
                    },
                    dedupe_suffix=today.isoformat(),
                    origin='overdue_scan',
                )

        return Response({'flagged_overdue': flagged, 'notifications_created': notified, 'as_of_date': today.isoformat()})
