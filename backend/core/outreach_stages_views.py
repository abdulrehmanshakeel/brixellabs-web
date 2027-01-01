"""
API Views for Outreach Prospect Stage & Exception State Management.
- Strictly enforces server-side RBAC (HasOutreachSectionAccess).
- Only CRM Admin may override compliance / delivery blocks (Unsubscribed, Bounced, Invalid Address)
  and only with an explicit documented reason.
- Every transition uses row locking + optional optimistic concurrency (`expected_stage` -> 409).
- Every stage change writes an append-only OutreachStageHistory row + OutreachAuditEvent.
"""

from django.db.models import Count
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, resolve_crm_role
from .models import OutreachProspect, OutreachStageHistory
from .outreach_stages import (
    CANONICAL_STAGES,
    DELIVERY_BLOCK_STAGES,
    EXCEPTION_STAGES,
    PRIMARY_STAGES,
    STAGE_DESCRIPTIONS,
    StageError,
    allowed_targets_for_stage,
    canonicalize_stage,
    convert_or_link_qualified_prospect,
    record_first_approved_outreach,
    transition_prospect_stage,
)


def _serialize_history(row):
    return {
        'id': row.id,
        'from_stage': row.from_stage,
        'to_stage': row.to_stage,
        'reason': row.reason,
        'next_action': row.next_action,
        'source': row.source,
        'actor': row.actor,
        'metadata': row.metadata or {},
        'created_at': row.created_at.isoformat(),
    }


class OutreachStagesMetaView(APIView):
    """Returns canonical primary stages, exception states, descriptions, and live counts."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        raw_counts = {
            r['stage']: r['count']
            for r in OutreachProspect.objects.values('stage').annotate(count=Count('id'))
        }
        normalized_counts = {s: 0 for s in CANONICAL_STAGES}
        for st, cnt in raw_counts.items():
            canon = canonicalize_stage(st) or st
            normalized_counts[canon] = normalized_counts.get(canon, 0) + cnt

        return Response({
            'primary_stages': [
                {'value': s, 'label': s, 'description': STAGE_DESCRIPTIONS[s], 'count': normalized_counts.get(s, 0)}
                for s in PRIMARY_STAGES
            ],
            'exception_states': [
                {
                    'value': s,
                    'label': s,
                    'description': STAGE_DESCRIPTIONS[s],
                    'blocks_delivery': s in DELIVERY_BLOCK_STAGES,
                    'count': normalized_counts.get(s, 0),
                }
                for s in EXCEPTION_STAGES
            ],
            'counts': normalized_counts,
        })


class OutreachProspectStageTransitionView(APIView):
    """Atomically transition a prospect stage or exception state with full history & guards."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, prospect_id):
        data = request.data if isinstance(request.data, dict) else {}
        to_stage = data.get('stage')
        reason = data.get('reason') or ''
        next_action = data.get('next_action') if 'next_action' in data else None
        raw_na_at = data.get('next_action_at')
        next_action_at = parse_datetime(str(raw_na_at)) if raw_na_at else None
        expected_stage = data.get('expected_stage')
        override_compliance = bool(data.get('override_compliance', False))
        is_admin = resolve_crm_role(request.user) == 'admin'

        if override_compliance and not is_admin:
            return Response(
                {'detail': 'Only CRM Admin can override compliance or delivery-block protections.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            res = transition_prospect_stage(
                prospect_id=prospect_id,
                to_stage=to_stage,
                actor=request.user.username,
                reason=reason,
                next_action=next_action,
                next_action_at=next_action_at,
                source='manual',
                expected_stage=expected_stage,
                is_admin=is_admin,
                override_compliance=override_compliance,
            )
        except StageError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)

        p = res['prospect']
        return Response({
            'changed': res['changed'],
            'prospect': {
                'id': p.id,
                'stage': p.stage,
                'stage_reason': p.stage_reason,
                'stage_changed_at': p.stage_changed_at.isoformat() if p.stage_changed_at else None,
                'stage_changed_by': p.stage_changed_by,
                'attention_reason': p.attention_reason,
                'next_action': p.next_action,
                'next_action_at': p.next_action_at.isoformat() if p.next_action_at else None,
                'is_archived': p.is_archived,
                'delivery_blocked': p.delivery_blocked,
                'delivery_blocked_reason': p.delivery_blocked_reason,
                'allowed_next_stages': allowed_targets_for_stage(p.stage, is_admin=is_admin),
            },
            'paused_enrollments': res['paused_enrollments'],
            'history_entry': _serialize_history(res['history']) if res['history'] else None,
        })


class OutreachProspectStageHistoryView(APIView):
    """Append-only stage change timeline for a prospect."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, prospect_id):
        prospect = OutreachProspect.objects.filter(pk=prospect_id).first()
        if not prospect:
            return Response({'detail': 'Prospect not found.'}, status=status.HTTP_404_NOT_FOUND)
        is_admin = resolve_crm_role(request.user) == 'admin'
        rows = OutreachStageHistory.objects.filter(prospect_id=prospect_id).order_by('-created_at', '-id')[:100]
        return Response({
            'prospect_id': prospect.id,
            'current_stage': prospect.stage,
            'canonical_stage': canonicalize_stage(prospect.stage) or prospect.stage,
            'delivery_blocked': prospect.delivery_blocked,
            'delivery_blocked_reason': prospect.delivery_blocked_reason,
            'allowed_next_stages': allowed_targets_for_stage(prospect.stage, is_admin=is_admin),
            'results': [_serialize_history(r) for r in rows],
        })


class OutreachProspectFirstOutreachView(APIView):
    """Records first approved outreach and advances New Prospect -> First Outreach safely."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, prospect_id):
        reason = str((request.data or {}).get('reason') or 'First approved outreach recorded.').strip()[:255]
        try:
            res = record_first_approved_outreach(
                prospect_id=prospect_id,
                actor=request.user.username,
                reason=reason,
            )
        except StageError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)

        p = res['prospect']
        return Response({
            'changed': res['changed'],
            'stage': p.stage,
            'delivery_blocked': p.delivery_blocked,
            'history_entry': _serialize_history(res['history']) if res['history'] else None,
        })


class OutreachProspectQualifyAndLinkLeadView(APIView):
    """Links or converts a Qualified prospect into existing CRM Leads without duplication."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, prospect_id):
        service = str((request.data or {}).get('service') or 'Outreach Inquiry').strip()[:255]
        try:
            res = convert_or_link_qualified_prospect(
                prospect_id=prospect_id,
                actor=request.user.username,
                service=service,
            )
        except StageError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)

        lead = res['lead']
        p = res['prospect']
        return Response({
            'prospect_id': p.id,
            'stage': p.stage,
            'lead': {
                'id': lead.id,
                'name': lead.name,
                'email': lead.email,
                'stage': lead.stage,
            },
            'created': res['created'],
            'already_linked': res['already_linked'],
            'matched_existing': res['matched_existing'],
        }, status=status.HTTP_201_CREATED if res['created'] else status.HTTP_200_OK)
