"""
Outreach Unified Multichannel Timeline API views.
- Channels: Email, LinkedIn, WhatsApp, SMS, Calls.
- Server-side RBAC enforced via HasOutreachSectionAccess (outreach_section='tasks').
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, get_user_crm_profile
from .models import OutreachProspect
from .outreach_channels_service import (
    ChannelError,
    get_channel_provider_status,
    get_unified_timeline,
    log_channel_activity,
)


class OutreachChannelStatusView(APIView):
    outreach_section = 'tasks'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        return Response({'channels': get_channel_provider_status()})


class OutreachTimelineView(APIView):
    outreach_section = 'tasks'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        prospect_id = (request.query_params.get('prospect_id') or '').strip() or None
        channel = (request.query_params.get('channel') or 'all').strip().lower()
        return Response({
            'channels': get_channel_provider_status(),
            'results': get_unified_timeline(prospect_id=prospect_id, channel_filter=channel),
            'can_write': bool(get_user_crm_profile(request.user)['outreach_can_write']),
        })

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        prospect = OutreachProspect.objects.filter(pk=data.get('prospect_id')).first() if data.get('prospect_id') else None
        try:
            act = log_channel_activity(data, actor=request.user.username, owner=request.user, prospect=prospect)
        except ChannelError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({
            'activity': {
                'id': act.id,
                'channel': act.channel,
                'mode': act.mode,
                'direction': act.direction,
                'status': act.status,
                'summary': act.summary,
                'notes': act.notes,
                'external_url': act.external_url,
                'template_name': act.template_name,
                'provider': act.provider,
                'timestamp': act.occurred_at.isoformat(),
            }
        }, status=status.HTTP_201_CREATED)
