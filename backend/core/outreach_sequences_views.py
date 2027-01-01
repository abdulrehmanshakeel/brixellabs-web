"""
Outreach Sequences Builder API views (server-side RBAC via HasOutreachSectionAccess).
- Supports Send Email, Wait/Delay, Create Task, Notify Owner, Condition/Branch, End steps.
- DFS cycle prevention on save + max_steps_per_run infinite loop guard.
- Visual timeline data, dry-run simulation, execution logs, enrollment controls (pause/resume/stop).
"""

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, get_user_crm_profile
from .models import (
    OutreachCampaign,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachSequenceExecutionLog,
    OutreachSequenceStep,
)
from .outreach_campaigns_service import ALLOWED_TEMPLATE_VARS
from .outreach_sequences_service import (
    VALID_STEP_TYPES,
    SequenceError,
    dry_run_sequence,
    enroll_prospect_in_sequence,
    execute_enrollment_step,
    validate_sequence_graph,
    validate_sequence_timezone,
)
from .outreach_utils import is_email_suppressed, record_outreach_audit
from .serializers import sanitize_text


def _serialize_step(s):
    return {
        'id': s.id,
        'step_order': s.step_order,
        'step_type': s.step_type,
        'label': s.label,
        'channel': s.channel,
        'delay_days': s.delay_days,
        'delay_hours': s.delay_hours,
        'subject_template': s.subject_template,
        'body_template': s.body_template,
        'config': s.config or {},
        'next_step_order': s.next_step_order,
        'is_active': s.is_active,
    }


def _serialize_sequence(seq, steps=None, enrollments_count=None):
    return {
        'id': seq.id,
        'name': seq.name,
        'description': seq.description,
        'campaign_id': seq.campaign_id,
        'owner_id': seq.owner_id,
        'owner_username': seq.owner.username if seq.owner_id and seq.owner else None,
        'version': seq.version,
        'is_active': seq.is_active,
        'enrollment_rules': seq.enrollment_rules or {},
        'send_window_start': seq.send_window_start,
        'send_window_end': seq.send_window_end,
        'timezone': seq.timezone,
        'sending_days': seq.sending_days or [0, 1, 2, 3, 4],
        'daily_limit': seq.daily_limit,
        'max_retries': seq.max_retries,
        'max_steps_per_run': seq.max_steps_per_run,
        'stop_on_reply': seq.stop_on_reply,
        'stop_on_bounce': seq.stop_on_bounce,
        'stop_on_unsubscribe': seq.stop_on_unsubscribe,
        'stop_on_invalid': seq.stop_on_invalid,
        'enrollments_count': enrollments_count if enrollments_count is not None else seq.enrollments.count(),
        'steps': [_serialize_step(s) for s in (steps if steps is not None else seq.steps.order_by('step_order'))],
        'created_by': seq.created_by,
        'created_at': seq.created_at.isoformat(),
        'updated_at': seq.updated_at.isoformat(),
    }


def _apply_seq_fields(seq, data):
    if 'name' in data:
        nm = sanitize_text(data['name'], 160)
        if not nm:
            raise SequenceError('Sequence name is required.')
        seq.name = nm
    if 'description' in data:
        seq.description = sanitize_text(data['description'], 2000)
    if 'campaign_id' in data:
        if not data['campaign_id']:
            seq.campaign = None
        else:
            seq.campaign = OutreachCampaign.objects.filter(pk=data['campaign_id']).first()
    if 'owner_id' in data:
        if not data['owner_id']:
            seq.owner = None
        else:
            owner = User.objects.filter(pk=data['owner_id'], is_active=True, is_staff=True).first()
            if not owner:
                raise SequenceError('Valid active staff owner not found.')
            seq.owner = owner
    if 'is_active' in data:
        seq.is_active = bool(data['is_active'])
    if 'enrollment_rules' in data and isinstance(data['enrollment_rules'], dict):
        seq.enrollment_rules = data['enrollment_rules']
    if 'timezone' in data:
        seq.timezone = validate_sequence_timezone(data['timezone'])
    if 'send_window_start' in data:
        seq.send_window_start = max(0, min(int(data['send_window_start']), 23))
    if 'send_window_end' in data:
        seq.send_window_end = max(0, min(int(data['send_window_end']), 23))
    if seq.send_window_end <= seq.send_window_start:
        raise SequenceError('send_window_end must be greater than send_window_start.')
    if 'sending_days' in data and isinstance(data['sending_days'], list):
        seq.sending_days = [int(d) for d in data['sending_days'] if str(d).isdigit() and 0 <= int(d) <= 6]
    if 'daily_limit' in data:
        seq.daily_limit = max(1, min(int(data['daily_limit']), 500))
    if 'max_retries' in data:
        seq.max_retries = max(0, min(int(data['max_retries']), 10))
    if 'max_steps_per_run' in data:
        seq.max_steps_per_run = max(1, min(int(data['max_steps_per_run']), 50))
    for flag in ('stop_on_reply', 'stop_on_bounce', 'stop_on_unsubscribe', 'stop_on_invalid'):
        if flag in data:
            setattr(seq, flag, bool(data[flag]))


def _replace_steps(seq, raw_steps):
    validated = validate_sequence_graph(raw_steps)
    OutreachSequenceStep.objects.filter(sequence=seq).delete()
    created = []
    for item in validated:
        nxt = item.get('next_step_order')
        created.append(OutreachSequenceStep.objects.create(
            sequence=seq,
            step_order=item['step_order'],
            step_type=item['step_type'],
            label=sanitize_text(item.get('label') or '', 160),
            channel=item.get('channel') or 'email',
            delay_days=max(0, int(item.get('delay_days') or 0)),
            delay_hours=max(0, int(item.get('delay_hours') or 0)),
            subject_template=str(item.get('subject_template') or '')[:255],
            body_template=str(item.get('body_template') or ''),
            config=item.get('config') if isinstance(item.get('config'), dict) else {},
            next_step_order=int(nxt) if nxt not in (None, '') else None,
            is_active=bool(item.get('is_active', True)),
        ))
    return created


class OutreachSequenceListView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        seqs = list(OutreachSequence.objects.select_related('owner').annotate(enr_count=Count('enrollments')).order_by('-created_at'))
        return Response({
            'results': [_serialize_sequence(s, enrollments_count=s.enr_count) for s in seqs],
            'step_types': list(VALID_STEP_TYPES),
            'allowed_template_vars': list(ALLOWED_TEMPLATE_VARS),
            'can_write': bool(get_user_crm_profile(request.user)['outreach_can_write']),
        })

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        seq = OutreachSequence(owner=request.user, created_by=request.user.username)
        try:
            with transaction.atomic():
                _apply_seq_fields(seq, data)
                seq.save()
                if 'steps' in data and data['steps'] is not None:
                    _replace_steps(seq, data['steps'])
        except (SequenceError, ValueError, TypeError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        record_outreach_audit(
            action='sequence_created',
            summary=f"Sequence '{seq.name}' v{seq.version} created by {request.user.username}.",
            actor=request.user.username,
            sequence=seq,
            campaign=seq.campaign,
        )
        return Response({'sequence': _serialize_sequence(seq)}, status=status.HTTP_201_CREATED)


class OutreachSequenceDetailView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, sequence_id):
        seq = OutreachSequence.objects.select_related('owner').filter(pk=sequence_id).first()
        if not seq:
            return Response({'detail': 'Sequence not found.'}, status=status.HTTP_404_NOT_FOUND)
        logs = [
            {
                'id': l.id, 'enrollment_id': l.enrollment_id, 'prospect_id': l.prospect_id,
                'step_order': l.step_order, 'step_type': l.step_type, 'outcome': l.outcome,
                'detail': l.detail, 'actor': l.actor, 'created_at': l.created_at.isoformat(),
            }
            for l in OutreachSequenceExecutionLog.objects.filter(sequence=seq).order_by('-created_at')[:50]
        ]
        enrollments = [
            {
                'id': e.id, 'prospect_id': e.prospect_id, 'prospect_name': e.prospect.full_name,
                'prospect_email': e.prospect.email_normalized, 'status': e.status,
                'current_step_order': e.current_step_order, 'retry_count': e.retry_count,
                'execution_count': e.execution_count, 'stopped_reason': e.stopped_reason,
                'next_send_at': e.next_send_at.isoformat() if e.next_send_at else None,
            }
            for e in OutreachSequenceEnrollment.objects.select_related('prospect').filter(sequence=seq).order_by('-enrolled_at')[:50]
        ]
        return Response({'sequence': _serialize_sequence(seq), 'execution_logs': logs, 'enrollments': enrollments})

    def patch(self, request, sequence_id):
        seq = OutreachSequence.objects.filter(pk=sequence_id).first()
        if not seq:
            return Response({'detail': 'Sequence not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        try:
            with transaction.atomic():
                _apply_seq_fields(seq, data)
                if 'steps' in data and data['steps'] is not None:
                    _replace_steps(seq, data['steps'])
                    seq.version += 1
                seq.save()
        except (SequenceError, ValueError, TypeError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        record_outreach_audit(
            action='sequence_updated',
            summary=f"Sequence '{seq.name}' updated to v{seq.version} by {request.user.username}.",
            actor=request.user.username,
            sequence=seq,
        )
        return Response({'sequence': _serialize_sequence(seq)})


class OutreachSequenceDryRunView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, sequence_id):
        seq = OutreachSequence.objects.filter(pk=sequence_id).first()
        if not seq:
            return Response({'detail': 'Sequence not found.'}, status=status.HTTP_404_NOT_FOUND)
        pid = (request.data or {}).get('prospect_id')
        prospect = OutreachProspect.objects.filter(pk=pid).first() if pid else OutreachProspect.objects.first()
        if not prospect:
            return Response({'detail': 'Add at least one prospect to run a dry-run simulation.'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(dry_run_sequence(seq, prospect))


class OutreachSequenceEnrollView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, sequence_id):
        seq = OutreachSequence.objects.filter(pk=sequence_id).first()
        if not seq:
            return Response({'detail': 'Sequence not found.'}, status=status.HTTP_404_NOT_FOUND)
        pid = (request.data or {}).get('prospect_id')
        prospect = OutreachProspect.objects.filter(pk=pid).first()
        if not prospect:
            return Response({'detail': 'Prospect not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            enr, created = enroll_prospect_in_sequence(seq, prospect, actor=request.user.username)
        except SequenceError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({'created': created, 'enrollment_id': enr.id, 'status': enr.status}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class OutreachEnrollmentControlView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]
    control_action = ''

    def post(self, request, enrollment_id):
        with transaction.atomic():
            enr = OutreachSequenceEnrollment.objects.select_for_update().filter(pk=enrollment_id).first()
            if not enr:
                return Response({'detail': 'Enrollment not found.'}, status=status.HTTP_404_NOT_FOUND)
            prospect = OutreachProspect.objects.get(pk=enr.prospect_id)
            if self.control_action == 'pause':
                if enr.status not in ('Active', 'Pending'):
                    return Response({'detail': f"Cannot pause enrollment in '{enr.status}' state."}, status=status.HTTP_409_CONFLICT)
                enr.status = 'Paused'
                enr.stopped_reason = f'Manually paused by {request.user.username}.'
            elif self.control_action == 'resume':
                if enr.status != 'Paused':
                    return Response({'detail': f"Cannot resume enrollment in '{enr.status}' state."}, status=status.HTTP_409_CONFLICT)
                if is_email_suppressed(prospect.email_normalized) or prospect.delivery_blocked:
                    return Response({'detail': 'Cannot resume suppressed or delivery-blocked prospect.'}, status=status.HTTP_409_CONFLICT)
                enr.status = 'Active'
                enr.stopped_reason = ''
            elif self.control_action == 'stop':
                enr.status = 'Stopped'
                enr.stopped_reason = f'Manually stopped by {request.user.username}.'
            enr.save(update_fields=['status', 'stopped_reason', 'updated_at'])
            OutreachSequenceExecutionLog.objects.create(
                sequence_id=enr.sequence_id, enrollment=enr, prospect=prospect,
                step_order=enr.current_step_order, outcome=self.control_action,
                detail=enr.stopped_reason or f'Resumed by {request.user.username}.',
                actor=request.user.username,
            )
        return Response({'id': enr.id, 'status': enr.status, 'stopped_reason': enr.stopped_reason})
