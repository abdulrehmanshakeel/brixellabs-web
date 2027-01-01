"""
Outreach Role Assignment & Unified Audit Log API views (CRM Admin ONLY).
- Strictly reuses Django's built-in auth.User and auth.Group tables (ZERO competing user system).
- Prevents self-elevation / self-demotion (403).
- Prevents demoting a Django superuser (400).
- Prevents demoting the last active CRM Admin (409).
- Logs every permission change to OutreachAuditEvent & AuditLog with safe metadata only.
"""

from django.contrib.auth.models import Group, User
from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import (
    CRM_ROLE_GROUPS,
    CRM_ROLE_TO_GROUP,
    HasOutreachSectionAccess,
    OUTREACH_CAPABILITY_MATRIX,
    ROLE_ACCESS_MATRIX,
    resolve_crm_role,
)
from .crm_views import _get_client_ip
from .models import AuditLog, OutreachAuditEvent
from .outreach_utils import record_outreach_audit


class OutreachRolesView(APIView):
    """List existing staff accounts with resolved CRM roles and full capability matrix (Admin only)."""

    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        users = (
            User.objects.filter(is_staff=True)
            .prefetch_related('groups')
            .order_by('username')[:200]
        )
        team = []
        for u in users:
            role = resolve_crm_role(u)
            team.append({
                'id': u.id,
                'username': u.username,
                'email': u.email,
                'is_active': u.is_active,
                'is_superuser': u.is_superuser,
                'role': role,
                'role_label': ROLE_ACCESS_MATRIX[role]['label'] if role else 'Inactive / None',
                'is_self': u.id == request.user.id,
            })

        return Response({
            'capability_matrix': OUTREACH_CAPABILITY_MATRIX,
            'role_groups': CRM_ROLE_TO_GROUP,
            'users': team,
        })


class OutreachUserRoleUpdateView(APIView):
    """Assign exactly one existing CRM auth.Group role to a staff user (Admin only)."""

    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def patch(self, request, user_id):
        if request.user.id == user_id:
            return Response(
                {'detail': 'You cannot modify your own role or elevate your own permissions.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        payload = request.data if isinstance(request.data, dict) else {}
        new_role = str(payload.get('role') or '').strip().lower()
        if new_role not in CRM_ROLE_TO_GROUP:
            return Response(
                {'detail': f"Invalid role '{new_role}'. Allowed: {', '.join(CRM_ROLE_TO_GROUP.keys())}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            target = User.objects.select_for_update().filter(pk=user_id, is_staff=True).first()
            if not target:
                return Response({'detail': 'Staff user not found.'}, status=status.HTTP_404_NOT_FOUND)
            if target.is_superuser:
                return Response(
                    {'detail': 'Cannot modify the CRM role of a Django superuser account.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            old_role = resolve_crm_role(target)
            if old_role == 'admin' and new_role != 'admin':
                # Lockout guard: ensure at least 1 other active admin remains
                other_admins = [
                    u for u in User.objects.filter(is_staff=True, is_active=True).exclude(pk=target.pk)
                    if resolve_crm_role(u) == 'admin'
                ]
                if not other_admins:
                    return Response(
                        {'detail': 'Cannot demote the last active CRM Admin account.'},
                        status=status.HTTP_409_CONFLICT,
                    )

            target_group, _ = Group.objects.get_or_create(name=CRM_ROLE_TO_GROUP[new_role])
            crm_groups = Group.objects.filter(name__in=CRM_ROLE_GROUPS)
            target.groups.remove(*crm_groups)
            target.groups.add(target_group)

        summary = (
            f"Changed CRM role for '{target.username}' from '{old_role or 'none'}' to '{new_role}' "
            f"by '{request.user.username}'."
        )
        record_outreach_audit(
            action='permission_changed',
            summary=summary,
            actor=request.user.username,
            metadata={'target_user_id': target.id, 'target_username': target.username, 'old_role': old_role, 'new_role': new_role},
        )
        AuditLog.objects.create(
            action='CRM Role Changed',
            details=summary,
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({
            'id': target.id,
            'username': target.username,
            'old_role': old_role,
            'new_role': new_role,
            'role_label': ROLE_ACCESS_MATRIX[new_role]['label'],
        })


class OutreachAuditListView(APIView):
    """Filterable append-only Outreach audit trail (CRM Admin only; zero secrets/email bodies)."""

    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        qs = OutreachAuditEvent.objects.all()
        action_f = (request.query_params.get('action') or '').strip()
        actor_f = (request.query_params.get('actor') or '').strip()
        q = (request.query_params.get('q') or '').strip()
        if action_f and action_f != 'all':
            qs = qs.filter(action=action_f)
        if actor_f and actor_f != 'all':
            qs = qs.filter(actor__iexact=actor_f)
        if q:
            qs = qs.filter(Q(summary__icontains=q) | Q(action__icontains=q) | Q(actor__icontains=q))

        rows = list(qs.order_by('-created_at')[:100])
        actions = list(
            OutreachAuditEvent.objects.values_list('action', flat=True).distinct().order_by('action')[:60]
        )
        return Response({
            'actions': actions,
            'results': [
                {
                    'id': e.id,
                    'action': e.action,
                    'summary': e.summary,
                    'actor': e.actor,
                    'metadata': e.metadata,
                    'prospect_id': e.prospect_id,
                    'campaign_id': e.campaign_id,
                    'sequence_id': e.sequence_id,
                    'created_at': e.created_at.isoformat(),
                }
                for e in rows
            ],
        })

