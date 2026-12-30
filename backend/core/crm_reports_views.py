"""
CRM Reports & Analytics API — strictly verified database records only.
- Zero fabricated/demo values.
- Efficient SQL aggregations (Count, Sum, TruncDate, TruncMonth) — zero N+1 queries.
- Timezone-aware date boundaries using settings.TIME_ZONE (Asia/Karachi).
- Strict separation of invoiced_amount vs payments_received (cash received) vs
  pending_balance vs overdue_balance, grouped per currency (never mixes currencies).
- Role-based visibility enforced server-side.
- Admin-only formula-sanitized CSV export with AuditLog trail (excludes private notes).
"""

import csv
import io
from collections import Counter
from datetime import datetime, time as dt_time, timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasCRMSectionAccess, resolve_crm_role
from .crm_views import _get_client_ip
from .models import (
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
from .views import _csv_safe

LEAD_STAGES = ('New', 'Contacted', 'Interested', 'Qualified', 'Proposal Sent', 'Won', 'Lost')
PROPOSAL_STATUSES = ('Draft', 'Sent', 'Pending Response', 'Accepted', 'Rejected')
PROJECT_STATUSES = ('Planned', 'Active', 'On Hold', 'Completed', 'Delivered', 'Cancelled')

METRIC_DEFINITIONS = {
    'inquiries_total': 'Non-deleted website inquiries created within the selected date range (local timezone).',
    'inquiry_conversion_rate_pct': 'Percentage of inquiries in range that have a linked CRM Lead (converted / total * 100).',
    'lead_to_won_rate_pct': 'Percentage of leads in range currently in stage Won (won / total * 100).',
    'lead_to_client_rate_pct': 'Percentage of leads in range converted to a CRM Client (converted / total * 100).',
    'proposal_acceptance_rate_pct': 'Accepted proposals divided by decided proposals (Accepted + Rejected) * 100. Null if none decided.',
    'invoiced_amount': 'Sum of CRMInvoice.total for issued invoices (excludes Draft and Cancelled) with issue_date in range. NOT cash received.',
    'payments_received': 'Sum of authorized recorded CRMPayment.amount with payment_date in range. Represents actual cash received.',
    'pending_balance': 'Sum of CRMInvoice.balance for open issued invoices (Sent, Unpaid, Partially Paid) with due_date >= today (balance > 0).',
    'overdue_balance': 'Sum of CRMInvoice.balance for open invoices marked Overdue or past due_date < today (balance > 0).',
    'popular_services': 'Combined count of non-empty service names across visible Inquiry, CRMLead, and CRMDeal records in range.',
}


def _parse_date_range(params):
    """Returns (date_from: date|None, date_to: date|None, start_dt: aware|None, end_dt: aware|None, error: str|None)."""
    tz = timezone.get_current_timezone()
    raw_from = (params.get('date_from') or '').strip()
    raw_to = (params.get('date_to') or '').strip()

    d_from = None
    d_to = None
    if raw_from:
        d_from = parse_date(raw_from)
        if not d_from:
            return None, None, None, None, "Invalid date_from format. Use YYYY-MM-DD."
    if raw_to:
        d_to = parse_date(raw_to)
        if not d_to:
            return None, None, None, None, "Invalid date_to format. Use YYYY-MM-DD."
    if d_from and d_to and d_to < d_from:
        return None, None, None, None, "date_to cannot be earlier than date_from."

    start_dt = timezone.make_aware(datetime.combine(d_from, dt_time.min), tz) if d_from else None
    end_dt = timezone.make_aware(datetime.combine(d_to, dt_time.max), tz) if d_to else None
    return d_from, d_to, start_dt, end_dt, None


def _pct(numerator, denominator):
    if not denominator:
        return None
    return round((numerator / denominator) * 100.0, 2)


def _compute_reports(role, d_from, d_to, start_dt, end_dt):
    tz = timezone.get_current_timezone()
    today = timezone.localdate()
    use_monthly = (d_from is None or d_to is None or (d_to - d_from).days > 62)

    can_view_inquiries = role in ('admin', 'sales', 'viewer')
    can_view_leads = role in ('admin', 'sales', 'viewer')
    can_view_proposals = role in ('admin', 'sales')
    can_view_projects = role in ('admin', 'delivery', 'viewer')
    can_view_revenue = role == 'admin'

    payload = {
        'role': role,
        'timezone': str(tz),
        'as_of_date': today.isoformat(),
        'date_from': d_from.isoformat() if d_from else None,
        'date_to': d_to.isoformat() if d_to else None,
        'granularity': 'month' if use_monthly else 'day',
        'visibility': {
            'inquiries': can_view_inquiries,
            'leads': can_view_leads,
            'proposals': can_view_proposals,
            'projects': can_view_projects,
            'revenue': can_view_revenue,
            'export_csv': role == 'admin',
        },
        'definitions': METRIC_DEFINITIONS,
        'inquiries': None,
        'leads': None,
        'proposals': None,
        'projects': None,
        'revenue': None,
        'popular_services': [],
    }

    service_counter = Counter()
    service_labels = {}

    def _add_service_count(raw_name, cnt):
        name = (raw_name or '').strip()
        if not name:
            return
        key = name.lower()
        service_counter[key] += cnt
        service_labels.setdefault(key, name)

    # 1. Inquiries (single aggregate + grouped breakdowns, zero N+1)
    if can_view_inquiries:
        inq_qs = Inquiry.objects.filter(is_deleted=False)
        if start_dt:
            inq_qs = inq_qs.filter(created_at__gte=start_dt)
        if end_dt:
            inq_qs = inq_qs.filter(created_at__lte=end_dt)

        agg = inq_qs.aggregate(
            total=Count('id'),
            unread=Count('id', filter=Q(is_read=False)),
            archived=Count('id', filter=Q(Q(status__iexact='Archived') | Q(archived_at__isnull=False))),
            converted=Count('id', filter=Q(crm_lead__isnull=False)),
        )
        trunc_expr = TruncMonth('created_at', tzinfo=tz) if use_monthly else TruncDate('created_at', tzinfo=tz)
        by_period = [
            {
                'period': (row['period'].strftime('%Y-%m') if use_monthly else row['period'].isoformat()) if row['period'] else 'Unknown',
                'count': row['count'],
            }
            for row in inq_qs.annotate(period=trunc_expr).values('period').annotate(count=Count('id')).order_by('period')
        ]
        by_source = [
            {'source': (row['source'] or 'Unspecified').strip() or 'Unspecified', 'count': row['count']}
            for row in inq_qs.values('source').annotate(count=Count('id')).order_by('-count', 'source')[:12]
        ]
        by_service_rows = list(inq_qs.values('service').annotate(count=Count('id')).order_by('-count', 'service'))
        by_service = []
        for row in by_service_rows:
            name = (row['service'] or '').strip()
            if name:
                by_service.append({'service': name, 'count': row['count']})
                _add_service_count(name, row['count'])

        payload['inquiries'] = {
            'total': agg['total'],
            'unread': agg['unread'],
            'archived': agg['archived'],
            'converted_to_lead': agg['converted'],
            'conversion_rate_pct': _pct(agg['converted'], agg['total']),
            'by_period': by_period,
            'by_source': by_source,
            'by_service': by_service[:12],
        }

    # 2. Leads & conversion
    if can_view_leads:
        lead_qs = CRMLead.objects.all()
        if start_dt:
            lead_qs = lead_qs.filter(created_at__gte=start_dt)
        if end_dt:
            lead_qs = lead_qs.filter(created_at__lte=end_dt)

        lead_agg = lead_qs.aggregate(
            total=Count('id'),
            won=Count('id', filter=Q(stage='Won')),
            lost=Count('id', filter=Q(stage='Lost')),
            converted_to_client=Count('id', filter=Q(converted_client__isnull=False)),
        )
        stage_counts = {
            row['stage']: row['count']
            for row in lead_qs.values('stage').annotate(count=Count('id'))
        }
        for row in lead_qs.values('service').annotate(count=Count('id')):
            _add_service_count(row['service'], row['count'])

        payload['leads'] = {
            'total': lead_agg['total'],
            'won_count': lead_agg['won'],
            'lost_count': lead_agg['lost'],
            'converted_to_client_count': lead_agg['converted_to_client'],
            'lead_to_won_rate_pct': _pct(lead_agg['won'], lead_agg['total']),
            'lead_to_client_rate_pct': _pct(lead_agg['converted_to_client'], lead_agg['total']),
            'by_stage': [{'stage': st, 'count': stage_counts.get(st, 0)} for st in LEAD_STAGES],
        }

    # 3. Proposals outcomes (admin & sales only)
    if can_view_proposals:
        prop_qs = CRMProposal.objects.all()
        if start_dt:
            prop_qs = prop_qs.filter(created_at__gte=start_dt)
        if end_dt:
            prop_qs = prop_qs.filter(created_at__lte=end_dt)

        p_counts = {
            row['status']: row['count']
            for row in prop_qs.values('status').annotate(count=Count('id'))
        }
        accepted = p_counts.get('Accepted', 0)
        rejected = p_counts.get('Rejected', 0)
        payload['proposals'] = {
            'total': sum(p_counts.values()),
            'accepted': accepted,
            'rejected': rejected,
            'decided': accepted + rejected,
            'acceptance_rate_pct': _pct(accepted, accepted + rejected),
            'by_status': [{'status': st, 'count': p_counts.get(st, 0)} for st in PROPOSAL_STATUSES],
        }

        deal_qs = CRMDeal.objects.all()
        if start_dt:
            deal_qs = deal_qs.filter(created_at__gte=start_dt)
        if end_dt:
            deal_qs = deal_qs.filter(created_at__lte=end_dt)
        for row in deal_qs.values('service').annotate(count=Count('id')):
            _add_service_count(row['service'], row['count'])

    # 4. Projects (admin, delivery, viewer)
    if can_view_projects:
        prj_qs = CRMProject.objects.all()
        if start_dt:
            prj_qs = prj_qs.filter(created_at__gte=start_dt)
        if end_dt:
            prj_qs = prj_qs.filter(created_at__lte=end_dt)

        prj_counts = {
            row['status']: row['count']
            for row in prj_qs.values('status').annotate(count=Count('id'))
        }
        active_total = prj_counts.get('Active', 0)
        completed_total = prj_counts.get('Completed', 0) + prj_counts.get('Delivered', 0)
        payload['projects'] = {
            'total': sum(prj_counts.values()),
            'active': active_total,
            'planned': prj_counts.get('Planned', 0),
            'on_hold': prj_counts.get('On Hold', 0),
            'completed': completed_total,
            'cancelled': prj_counts.get('Cancelled', 0),
            'by_status': [{'status': st, 'count': prj_counts.get(st, 0)} for st in PROJECT_STATUSES],
        }

    # 5. Revenue & Balances (strictly CRM Admin only, separated per currency!)
    if can_view_revenue:
        issued_qs = CRMInvoice.objects.exclude(status__in=['Draft', 'Cancelled'])
        if d_from:
            issued_qs = issued_qs.filter(issue_date__gte=d_from)
        if d_to:
            issued_qs = issued_qs.filter(issue_date__lte=d_to)

        pay_qs = CRMPayment.objects.all()
        if d_from:
            pay_qs = pay_qs.filter(payment_date__gte=d_from)
        if d_to:
            pay_qs = pay_qs.filter(payment_date__lte=d_to)

        received_by_cur = {
            row['invoice__currency']: (row['s'] or Decimal('0.00'))
            for row in pay_qs.values('invoice__currency').annotate(s=Sum('amount'))
        }
        # Open balances & invoiced totals in one grouped query (zero N+1)
        pending_filter = Q(status__in=['Sent', 'Unpaid', 'Partially Paid'], balance__gt=0, due_date__gte=today)
        overdue_filter = (Q(status='Overdue') | Q(status__in=['Sent', 'Unpaid', 'Partially Paid'], due_date__lt=today)) & Q(balance__gt=0)
        balance_rows = list(issued_qs.values('currency').annotate(
            invoiced=Sum('total'),
            pending=Sum('balance', filter=pending_filter),
            overdue=Sum('balance', filter=overdue_filter),
            invoice_count=Count('id'),
        ))
        invoiced_by_cur = {row['currency']: (row['invoiced'] or Decimal('0.00')) for row in balance_rows}
        pending_by_cur = {row['currency']: (row['pending'] or Decimal('0.00')) for row in balance_rows}
        overdue_by_cur = {row['currency']: (row['overdue'] or Decimal('0.00')) for row in balance_rows}
        count_by_cur = {row['currency']: row['invoice_count'] for row in balance_rows}

        excl_qs = CRMInvoice.objects.all()
        if d_from:
            excl_qs = excl_qs.filter(issue_date__gte=d_from)
        if d_to:
            excl_qs = excl_qs.filter(issue_date__lte=d_to)
        excluded_agg = excl_qs.aggregate(
            draft_cnt=Count('id', filter=Q(status='Draft')),
            cancelled_cnt=Count('id', filter=Q(status='Cancelled')),
        )

        currencies = sorted(set(invoiced_by_cur.keys()) | set(received_by_cur.keys()) | set(pending_by_cur.keys()) | set(overdue_by_cur.keys()))
        by_currency = []
        for cur in currencies:
            inv_amt = invoiced_by_cur.get(cur, Decimal('0.00'))
            rec_amt = received_by_cur.get(cur, Decimal('0.00'))
            pend_amt = pending_by_cur.get(cur, Decimal('0.00'))
            ovd_amt = overdue_by_cur.get(cur, Decimal('0.00'))
            by_currency.append({
                'currency': cur,
                'issued_invoice_count': count_by_cur.get(cur, 0),
                'invoiced_amount': f"{inv_amt:.2f}",
                'payments_received': f"{rec_amt:.2f}",
                'pending_balance': f"{pend_amt:.2f}",
                'overdue_balance': f"{ovd_amt:.2f}",
                'total_outstanding': f"{(pend_amt + ovd_amt):.2f}",
            })

        payload['revenue'] = {
            'note': 'invoiced_amount reflects issued invoices (excluding Draft/Cancelled). payments_received reflects ONLY authorized recorded manual payments (cash received). Unpaid invoices are NEVER counted as cash received.',
            'draft_invoices_excluded': excluded_agg['draft_cnt'],
            'cancelled_invoices_excluded': excluded_agg['cancelled_cnt'],
            'by_currency': by_currency,
        }

    # Popular services (top 10 across visible entities, case-insensitive)
    payload['popular_services'] = [
        {'service': service_labels[key], 'count': cnt}
        for key, cnt in service_counter.most_common(10)
    ]

    return payload


class CRMReportsOverviewView(APIView):
    """Role-scoped, DB-aggregated Reports & Analytics endpoint (zero N+1)."""

    crm_section = 'reports'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        role = resolve_crm_role(request.user)
        d_from, d_to, start_dt, end_dt, err = _parse_date_range(request.query_params)
        if err:
            return Response({'detail': err}, status=status.HTTP_400_BAD_REQUEST)
        data = _compute_reports(role, d_from, d_to, start_dt, end_dt)
        return Response(data)


class CRMReportsExportCSVView(APIView):
    """
    Sensitive summary CSV export — strictly CRM Admin only.
    Formula-injection neutralized (CWE-1236) and audited in AuditLog.
    Never exports private notes, secrets, or card details.
    """

    crm_section = 'reports'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        role = resolve_crm_role(request.user)
        if role != 'admin':
            return Response(
                {'detail': 'Only CRM Admin accounts may export CRM reports.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        d_from, d_to, start_dt, end_dt, err = _parse_date_range(request.query_params)
        if err:
            return Response({'detail': err}, status=status.HTTP_400_BAD_REQUEST)

        report = _compute_reports(role, d_from, d_to, start_dt, end_dt)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(['Section', 'Metric', 'Currency_or_Group', 'Value'])
        writer.writerow(['Meta', 'Timezone', '', _csv_safe(report['timezone'])])
        writer.writerow(['Meta', 'Date From', '', _csv_safe(report['date_from'] or 'ALL')])
        writer.writerow(['Meta', 'Date To', '', _csv_safe(report['date_to'] or 'ALL')])

        if report['inquiries']:
            inq = report['inquiries']
            writer.writerow(['Inquiries', 'Total', '', inq['total']])
            writer.writerow(['Inquiries', 'Unread', '', inq['unread']])
            writer.writerow(['Inquiries', 'Converted to Lead', '', inq['converted_to_lead']])
            writer.writerow(['Inquiries', 'Conversion Rate (%)', '', inq['conversion_rate_pct'] if inq['conversion_rate_pct'] is not None else ''])
            for row in inq['by_source']:
                writer.writerow(['Inquiries by Source', 'Count', _csv_safe(row['source']), row['count']])

        if report['leads']:
            ld = report['leads']
            writer.writerow(['Leads', 'Total', '', ld['total']])
            writer.writerow(['Leads', 'Won', '', ld['won_count']])
            writer.writerow(['Leads', 'Converted to Client', '', ld['converted_to_client_count']])
            for row in ld['by_stage']:
                writer.writerow(['Leads by Stage', 'Count', _csv_safe(row['stage']), row['count']])

        if report['proposals']:
            pr = report['proposals']
            writer.writerow(['Proposals', 'Total', '', pr['total']])
            writer.writerow(['Proposals', 'Acceptance Rate (%)', '', pr['acceptance_rate_pct'] if pr['acceptance_rate_pct'] is not None else ''])
            for row in pr['by_status']:
                writer.writerow(['Proposals by Status', 'Count', _csv_safe(row['status']), row['count']])

        if report['projects']:
            pj = report['projects']
            writer.writerow(['Projects', 'Total', '', pj['total']])
            writer.writerow(['Projects', 'Active', '', pj['active']])
            writer.writerow(['Projects', 'Completed (incl. Delivered)', '', pj['completed']])

        if report['revenue']:
            for cur in report['revenue']['by_currency']:
                c = _csv_safe(cur['currency'])
                writer.writerow(['Revenue', 'Invoiced Amount (Issued)', c, cur['invoiced_amount']])
                writer.writerow(['Revenue', 'Payments Received (Cash)', c, cur['payments_received']])
                writer.writerow(['Revenue', 'Pending Balance', c, cur['pending_balance']])
                writer.writerow(['Revenue', 'Overdue Balance', c, cur['overdue_balance']])
                writer.writerow(['Revenue', 'Total Outstanding', c, cur['total_outstanding']])

        for svc in report['popular_services']:
            writer.writerow(['Popular Services', 'Count', _csv_safe(svc['service']), svc['count']])

        AuditLog.objects.create(
            action='CRM Report Exported',
            details=f"Admin exported CRM report CSV (from={report['date_from'] or 'ALL'}, to={report['date_to'] or 'ALL'}).",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )

        label = f"{report['date_from'] or 'all'}_to_{report['date_to'] or 'all'}"
        resp = HttpResponse(buf.getvalue(), content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = f'attachment; filename="BrixelLabs_CRM_Report_{label}.csv"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-cache, no-store, must-revalidate'
        return resp
