"""
Outreach Global Settings API views (CRM Admin ONLY).
- GET / PUT / PATCH /api/crm/outreach/settings/
- POST /api/crm/outreach/settings/check-dns/
- GET /api/crm/outreach/settings/audit/
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess
from .crm_views import _get_client_ip
from .models import AuditLog
from .outreach_settings_service import (
    SettingsValidationError,
    get_settings_audit_entries,
    get_webhook_health_summary,
    load_outreach_settings,
    run_dns_auth_check,
    save_outreach_settings,
    validate_and_merge_settings,
)
from .outreach_utils import record_outreach_audit


class OutreachSettingsView(APIView):
    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        settings_data, updated_at = load_outreach_settings()
        return Response({
            'settings': settings_data,
            'updated_at': updated_at,
            'webhook_health': get_webhook_health_summary(),
            'locked_safeguards': [
                'stop_defaults.stop_on_unsubscribe',
                'stop_defaults.stop_on_hard_bounce',
                'stop_defaults.stop_on_complaint',
                'suppression.auto_suppress_unsubscribe',
                'suppression.include_unsubscribe_header',
                'bounce_handling.hard_bounce_auto_block',
                'bounce_handling.complaint_auto_suppress',
                'retention_export.export_require_audit_log',
            ],
            'rate_limit_ceilings': {
                'daily_send_cap': {'min': 1, 'max': 500},
                'per_minute_cap': {'min': 1, 'max': 30},
                'min_gap_seconds': {'min': 10, 'max': 3600},
                'max_retries': {'min': 0, 'max': 5},
            },
            'recent_audit': get_settings_audit_entries(15),
            'credentials_masked': True,
        })

    def put(self, request):
        return self._save(request)

    def patch(self, request):
        return self._save(request)

    def _save(self, request):
        current, _ = load_outreach_settings()
        try:
            updated, changes = validate_and_merge_settings(current, request.data)
        except SettingsValidationError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        updated_at = save_outreach_settings(updated)
        summary = (
            f"Updated Outreach settings ({len(changes)} change(s)): " + '; '.join(changes[:10])
            if changes
            else 'Saved Outreach settings (no effective value changes).'
        )
        record_outreach_audit(
            action='settings_updated',
            summary=summary[:1000],
            actor=request.user.username,
            metadata={'changed_count': len(changes)},
        )
        AuditLog.objects.create(
            action='Outreach Settings Updated',
            details=summary[:1000],
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({
            'settings': updated,
            'updated_at': updated_at,
            'changes': changes,
            'webhook_health': get_webhook_health_summary(),
            'recent_audit': get_settings_audit_entries(15),
        })


class OutreachSettingsDNSCheckView(APIView):
    """Run real SPF, DKIM, and DMARC DNS TXT lookup (CRM Admin ONLY)."""

    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        domain = payload.get('domain') or ''
        selector = payload.get('dkim_selector') or 'default'
        try:
            result = run_dns_auth_check(domain=domain, dkim_selector=selector, actor=request.user.username)
        except SettingsValidationError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        AuditLog.objects.create(
            action='Outreach DNS Auth Checked',
            details=(
                f"DNS check on {result['domain']} (selector={result['dkim_selector']}): "
                f"SPF={result['spf']['status']}, DKIM={result['dkim']['status']}, DMARC={result['dmarc']['status']}."
            ),
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({'dns_verification': result})


class OutreachSettingsAuditView(APIView):
    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        return Response({'results': get_settings_audit_entries(50)})

