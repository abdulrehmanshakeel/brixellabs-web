"""
Database-driven Automation Center API views (strictly CRM Admin only).
- Zero arbitrary code execution; strictly declarative allowlisted rules.
- Supports workflow CRUD, enable/disable, seeding 6 approved workflows,
  zero-side-effect dry-run preview, DB-backed execution queue runner,
  execution history log, and authorized manual retry / cancel.
"""

import uuid
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .automation_engine import (
    dry_run_workflow,
    execute_run,
    get_automation_metadata,
    process_due_runs,
    seed_default_workflows,
    validate_workflow_definition,
)
from .crm_permissions import HasCRMSectionAccess
from .crm_views import _get_client_ip
from .models import AuditLog, CRMAutomationRun, CRMAutomationWorkflow
from .serializers import sanitize_text


class CRMAutomationWorkflowSerializer(serializers.ModelSerializer):
    run_count = serializers.SerializerMethodField()
    dead_letter_count = serializers.SerializerMethodField()

    class Meta:
        model = CRMAutomationWorkflow
        fields = (
            'id', 'name', 'description', 'trigger_event',
            'is_enabled', 'is_system', 'requires_integration',
            'conditions', 'actions', 'delay_minutes',
            'respect_business_hours', 'business_hours_start', 'business_hours_end',
            'business_days', 'max_retries',
            'run_count', 'dead_letter_count',
            'created_by', 'updated_by', 'created_at', 'updated_at',
        )
        read_only_fields = (
            'id', 'is_system', 'requires_integration',
            'run_count', 'dead_letter_count',
            'created_by', 'updated_by', 'created_at', 'updated_at',
        )

    def get_run_count(self, obj):
        if hasattr(obj, '_run_count'):
            return obj._run_count
        return obj.runs.count()

    def get_dead_letter_count(self, obj):
        if hasattr(obj, '_dead_letter_count'):
            return obj._dead_letter_count
        return obj.runs.filter(status='dead_letter').count()

    def validate_name(self, value):
        cleaned = sanitize_text(value, 160)
        if len(cleaned) < 2:
            raise serializers.ValidationError("Workflow name must be at least 2 characters.")
        return cleaned

    def validate_description(self, value):
        return sanitize_text(value, 1500)

    def validate(self, attrs):
        trigger = attrs.get('trigger_event', getattr(self.instance, 'trigger_event', None))
        conditions = attrs.get('conditions', getattr(self.instance, 'conditions', []))
        actions = attrs.get('actions', getattr(self.instance, 'actions', []))
        delay_minutes = attrs.get('delay_minutes', getattr(self.instance, 'delay_minutes', 0))
        respect_bh = attrs.get('respect_business_hours', getattr(self.instance, 'respect_business_hours', False))
        bh_start = attrs.get('business_hours_start', getattr(self.instance, 'business_hours_start', 9))
        bh_end = attrs.get('business_hours_end', getattr(self.instance, 'business_hours_end', 18))
        bh_days = attrs.get('business_days', getattr(self.instance, 'business_days', [0, 1, 2, 3, 4]))
        max_retries = attrs.get('max_retries', getattr(self.instance, 'max_retries', 3))

        try:
            clean = validate_workflow_definition(
                trigger, conditions, actions,
                delay_minutes=delay_minutes,
                respect_business_hours=respect_bh,
                bh_start=bh_start, bh_end=bh_end,
                business_days=bh_days,
                max_retries=max_retries,
            )
        except ValueError as exc:
            raise serializers.ValidationError({'detail': str(exc)})
        attrs.update(clean)
        return attrs


class CRMAutomationRunSerializer(serializers.ModelSerializer):
    workflow_name = serializers.CharField(source='workflow.name', read_only=True)

    class Meta:
        model = CRMAutomationRun
        fields = (
            'id', 'workflow', 'workflow_name', 'trigger_event',
            'entity_type', 'entity_id', 'idempotency_key',
            'status', 'scheduled_for', 'next_attempt_at',
            'attempt_count', 'max_retries', 'depth', 'origin',
            'action_results', 'error_message', 'cancel_reason',
            'started_at', 'completed_at', 'created_at', 'updated_at',
        )
        read_only_fields = fields


class CRMAutomationListView(APIView):
    crm_section = 'automations'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        from django.db.models import Q
        wf_qs = CRMAutomationWorkflow.objects.annotate(
            _run_count=Count('runs'),
            _dead_letter_count=Count('runs', filter=Q(runs__status='dead_letter')),
        )
        grouped = {
            row['status']: row['count']
            for row in CRMAutomationRun.objects.values('status').annotate(count=Count('id'))
        }
        return Response({
            'metadata': get_automation_metadata(),
            'summary': {
                'total_workflows': wf_qs.count(),
                'enabled_workflows': wf_qs.filter(is_enabled=True).count(),
                'queued': grouped.get('queued', 0),
                'completed': grouped.get('completed', 0),
                'skipped': grouped.get('skipped', 0),
                'failed': grouped.get('failed', 0),
                'cancelled': grouped.get('cancelled', 0),
                'dead_letter': grouped.get('dead_letter', 0),
            },
            'results': CRMAutomationWorkflowSerializer(wf_qs, many=True).data,
        })

    def post(self, request):
        ser = CRMAutomationWorkflowSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        wf = ser.save(
            id=f"wf-{uuid.uuid4().hex[:8]}",
            is_system=False,
            created_by=request.user.username,
            updated_by=request.user.username,
        )
        AuditLog.objects.create(
            action='CRM Automation Created',
            details=f"Workflow '{wf.name}' ({wf.trigger_event}) created.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response(CRMAutomationWorkflowSerializer(wf).data, status=status.HTTP_201_CREATED)


class CRMAutomationSeedView(APIView):
    crm_section = 'automations'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request):
        created = seed_default_workflows()
        if created:
            AuditLog.objects.create(
                action='CRM Automations Seeded',
                details=f"Seeded {created} approved default workflow(s).",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
        return Response({'created': created, 'total': CRMAutomationWorkflow.objects.count()})


class CRMAutomationDetailView(APIView):
    crm_section = 'automations'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, workflow_id):
        wf = CRMAutomationWorkflow.objects.filter(pk=workflow_id).first()
        if not wf:
            return Response({'detail': 'Workflow not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMAutomationWorkflowSerializer(wf).data)

    def patch(self, request, workflow_id):
        wf = CRMAutomationWorkflow.objects.filter(pk=workflow_id).first()
        if not wf:
            return Response({'detail': 'Workflow not found.'}, status=status.HTTP_404_NOT_FOUND)
        ser = CRMAutomationWorkflowSerializer(wf, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        wf = ser.save(updated_by=request.user.username)
        AuditLog.objects.create(
            action='CRM Automation Updated',
            details=f"Workflow '{wf.name}' updated (enabled={wf.is_enabled}, delay={wf.delay_minutes}m).",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response(CRMAutomationWorkflowSerializer(wf).data)

    def delete(self, request, workflow_id):
        wf = CRMAutomationWorkflow.objects.filter(pk=workflow_id).first()
        if not wf:
            return Response({'detail': 'Workflow not found.'}, status=status.HTTP_404_NOT_FOUND)
        if wf.is_system:
            return Response(
                {'detail': 'Approved system workflows cannot be deleted; disable them instead.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        name = wf.name
        wf.delete()
        AuditLog.objects.create(
            action='CRM Automation Deleted',
            details=f"Custom workflow '{name}' deleted.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({'detail': 'Workflow deleted.'})


class CRMAutomationDryRunView(APIView):
    """Zero-side-effect dry-run simulation for any workflow."""
    crm_section = 'automations'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, workflow_id):
        wf = CRMAutomationWorkflow.objects.filter(pk=workflow_id).first()
        if not wf:
            return Response({'detail': 'Workflow not found.'}, status=status.HTTP_404_NOT_FOUND)
        payload = request.data.get('payload') if isinstance(request.data, dict) else {}
        if payload is None or not isinstance(payload, dict):
            return Response({'detail': 'payload must be a JSON object.'}, status=status.HTTP_400_BAD_REQUEST)
        result = dry_run_workflow(wf, payload)
        return Response(result)


class CRMAutomationRunDueView(APIView):
    """Explicit authorized batch runner for due queued/retryable automation jobs."""
    crm_section = 'automations'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request):
        try:
            limit = int(request.data.get('limit') or 50)
        except (TypeError, ValueError):
            limit = 50
        summary = process_due_runs(limit=limit)
        AuditLog.objects.create(
            action='CRM Automations Executed',
            details=f"Processed {summary['processed']} due automation run(s) (completed={summary['completed']}, dead_letter={summary['dead_letter']}).",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response(summary)


class CRMAutomationRunListView(APIView):
    crm_section = 'automations'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        qs = CRMAutomationRun.objects.select_related('workflow')
        params = request.query_params
        status_f = (params.get('status') or '').strip().lower()
        if status_f and status_f != 'all':
            qs = qs.filter(status=status_f)
        wf_id = (params.get('workflow') or '').strip()
        if wf_id:
            qs = qs.filter(workflow_id=wf_id)
        entity_f = (params.get('entity_type') or '').strip()
        if entity_f:
            qs = qs.filter(entity_type=entity_f)

        try:
            page = max(1, int(params.get('page') or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(params.get('page_size') or 25)))
        except (TypeError, ValueError):
            page_size = 25

        total_count = qs.count()
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * page_size
        return Response({
            'count': total_count,
            'page': page,
            'total_pages': total_pages,
            'results': CRMAutomationRunSerializer(qs[offset:offset + page_size], many=True).data,
        })


class CRMAutomationRunRetryView(APIView):
    crm_section = 'automations'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, run_id):
        with transaction.atomic():
            run = CRMAutomationRun.objects.select_for_update().select_related('workflow').filter(pk=run_id).first()
            if not run:
                return Response({'detail': 'Automation run not found.'}, status=status.HTTP_404_NOT_FOUND)
            if run.status not in ('failed', 'dead_letter', 'cancelled'):
                return Response(
                    {'detail': f"Only failed, dead_letter, or cancelled runs can be retried (current: '{run.status}')."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            run.status = 'queued'
            run.next_attempt_at = None
            run.cancel_reason = ''
            run.error_message = ''
            # Grant 1 extra retry when an admin manually retries a dead-letter run
            if run.attempt_count >= run.max_retries:
                run.max_retries = run.attempt_count + 1
            run.save(update_fields=['status', 'next_attempt_at', 'cancel_reason', 'error_message', 'max_retries', 'updated_at'])
            AuditLog.objects.create(
                action='CRM Automation Run Retried',
                details=f"Admin manually re-queued run #{run.id} for workflow '{run.workflow.name}'.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        execute_now = bool(request.data.get('execute_now', True))
        if execute_now:
            run = execute_run(run.id)
        return Response(CRMAutomationRunSerializer(run).data)


class CRMAutomationRunCancelView(APIView):
    crm_section = 'automations'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, run_id):
        reason = sanitize_text(request.data.get('reason') or 'Cancelled manually by admin.', 255)
        with transaction.atomic():
            run = CRMAutomationRun.objects.select_for_update().select_related('workflow').filter(pk=run_id).first()
            if not run:
                return Response({'detail': 'Automation run not found.'}, status=status.HTTP_404_NOT_FOUND)
            if run.status not in ('queued', 'failed'):
                return Response(
                    {'detail': f"Cannot cancel a run in '{run.status}' state."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            run.status = 'cancelled'
            run.cancel_reason = reason
            run.completed_at = timezone.now()
            run.next_attempt_at = None
            run.save(update_fields=['status', 'cancel_reason', 'completed_at', 'next_attempt_at', 'updated_at'])
            AuditLog.objects.create(
                action='CRM Automation Run Cancelled',
                details=f"Run #{run.id} cancelled: {reason}",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
        return Response(CRMAutomationRunSerializer(run).data)
