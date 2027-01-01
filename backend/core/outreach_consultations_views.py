"""
Consultation & Signed Cal.com Webhook API views.
- Webhook endpoint verifies HMAC-SHA256 signature (X-Cal-Signature-256).
- Private calendar details (meeting_url, private_notes, invitee_email) strictly RBAC-protected.
- Never fabricates production bookings.
"""

from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, resolve_crm_role
from .models import Consultation
from .outreach_consultations_service import (
    ConsultationError,
    VALID_CONSULTATION_STATUSES,
    WebhookSignatureError,
    get_calcom_integration_status,
    process_calcom_webhook,
    verify_calcom_signature,
)
from .outreach_utils import record_outreach_audit
from .serializers import sanitize_text


def _serialize_consultation(c, include_private=True):
    data = {
        'id': c.id,
        'provider': c.provider,
        'provider_booking_id': c.provider_booking_id,
        'event_type': c.event_type,
        'invitee_name': c.invitee_name,
        'start_at': c.start_at.isoformat(),
        'end_at': c.end_at.isoformat(),
        'timezone': c.timezone,
        'status': c.status,
        'outcome': c.outcome,
        'prospect_id': c.prospect_id,
        'lead_id': c.lead_id,
        'client_id': c.client_id,
        'followup_task_id': c.followup_task_id,
        'confirmation_status': c.confirmation_status,
        'reminder_status': c.reminder_status,
    }
    if include_private:
        data['invitee_email'] = c.invitee_email
        data['meeting_url'] = c.meeting_url
        data['private_notes'] = c.private_notes
    return data


class CalcomWebhookView(APIView):
    """Public signed Cal.com webhook receiver (strictly HMAC-SHA256 verified)."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        sig = request.headers.get('X-Cal-Signature-256') or request.META.get('HTTP_X_CAL_SIGNATURE_256', '')
        try:
            verify_calcom_signature(request.body, sig)
        except WebhookSignatureError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_401_UNAUTHORIZED)

        event_id = request.headers.get('X-Cal-Event-Id') or ''
        try:
            res = process_calcom_webhook(request.data, event_id=event_id)
        except ConsultationError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)

        return Response({
            'duplicate': res['duplicate'],
            'ignored_out_of_order': res['ignored_out_of_order'],
            'consultation_id': res['consultation'].id if res['consultation'] else None,
        })


class ConsultationListView(APIView):
    outreach_section = 'tasks'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        role = resolve_crm_role(request.user)
        include_private = role in ('admin', 'sales')
        qs = Consultation.objects.all()
        status_f = (request.query_params.get('status') or '').strip().lower()
        if status_f and status_f != 'all':
            qs = qs.filter(status=status_f)
        return Response({
            'integration': get_calcom_integration_status(),
            'results': [_serialize_consultation(c, include_private=include_private) for c in qs[:100]],
        })


class ConsultationDetailView(APIView):
    outreach_section = 'tasks'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, consultation_id):
        c = Consultation.objects.filter(pk=consultation_id).first()
        if not c:
            return Response({'detail': 'Consultation not found.'}, status=status.HTTP_404_NOT_FOUND)
        role = resolve_crm_role(request.user)
        return Response(_serialize_consultation(c, include_private=(role in ('admin', 'sales'))))

    def patch(self, request, consultation_id):
        c = Consultation.objects.filter(pk=consultation_id).first()
        if not c:
            return Response({'detail': 'Consultation not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        if 'status' in data:
            st = str(data['status']).strip().lower()
            if st not in VALID_CONSULTATION_STATUSES:
                return Response({'detail': f"Invalid status '{st}'."}, status=status.HTTP_400_BAD_REQUEST)
            c.status = st
        if 'outcome' in data:
            c.outcome = sanitize_text(data['outcome'], 2000)
        if 'private_notes' in data:
            c.private_notes = sanitize_text(data['private_notes'], 2000)
        c.save()
        record_outreach_audit('consultation_updated', f"Consultation {c.id} updated (status={c.status}).", actor=request.user.username, prospect=c.prospect)
        return Response(_serialize_consultation(c, include_private=True))
