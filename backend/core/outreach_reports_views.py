"""
Outreach Reports & Analytics API views.
- GET /api/crm/outreach/reports/         (admin, sales, viewer; delivery 403)
- GET /api/crm/outreach/reports/export/  (admin, sales ONLY; viewer & delivery 403; formula-safe CSV)
"""

from django.http import HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, resolve_crm_role
from .crm_views import _get_client_ip
from .models import AuditLog
from .outreach_reports_service import (
    build_outreach_report,
    build_outreach_reports_csv,
    parse_report_filters,
)
from .outreach_settings_service import get_allowed_export_roles
from .outreach_utils import record_outreach_audit


class OutreachReportsView(APIView):
    outreach_section = 'reports'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        role = resolve_crm_role(request.user)
        filters, err = parse_report_filters(request.query_params)
        if err:
            return Response({'detail': err}, status=status.HTTP_400_BAD_REQUEST)
        data = build_outreach_report(filters, role=role)
        return Response(data)


class OutreachReportsExportCSVView(APIView):
    """
    Authorized Outreach summary CSV export (Admin & Sales only).
    Viewer & Delivery roles are denied (403). Zero emails, private notes, or secrets exported.
    """

    outreach_section = 'reports'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        role = resolve_crm_role(request.user)
        allowed_roles = get_allowed_export_roles()
        if role not in allowed_roles:
            return Response(
                {'detail': 'Your role is not authorized to export Outreach reports under current Outreach Settings.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        filters, err = parse_report_filters(request.query_params)
        if err:
            return Response({'detail': err}, status=status.HTTP_400_BAD_REQUEST)

        report = build_outreach_report(filters, role=role)
        csv_body = build_outreach_reports_csv(report)

        summary = (
            f"Exported Outreach report CSV (from={report['filters']['date_from'] or 'ALL'}, "
            f"to={report['filters']['date_to'] or 'ALL'}, campaign={report['filters']['campaign']}, "
            f"owner={report['filters']['owner']}, channel={report['filters']['channel']}, "
            f"include_archived={report['filters']['include_archived']})."
        )
        record_outreach_audit(action='report_exported', summary=summary, actor=request.user.username)
        AuditLog.objects.create(
            action='Outreach Report Exported',
            details=summary,
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )

        label = f"{report['filters']['date_from'] or 'all'}_to_{report['filters']['date_to'] or 'all'}"
        resp = HttpResponse(csv_body, content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = f'attachment; filename="BrixelLabs_Outreach_Report_{label}.csv"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-cache, no-store, must-revalidate'
        return resp

