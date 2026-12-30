"""
Internal CRM Projects Management API views.
- Strictly separated from public PortfolioItem case studies (zero internal field leakage).
- Reuses existing CRMClient, CRMDeal, CRMProposal, TeamMember, and upload_security engine.
- Enforces server-side RBAC ('projects' section: admin & delivery write, viewer read-only metadata,
  sales & non-staff & anon blocked). Protected file upload/download/delete restricted to admin & delivery.
"""

import uuid
from pathlib import Path
from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasCRMSectionAccess, resolve_crm_role
from .crm_views import _get_client_ip
from .models import (
    AuditLog,
    CRMProject,
    CRMProjectActivity,
    CRMProjectFile,
    TeamMember,
)
from .serializers import (
    CRMProjectDetailSerializer,
    CRMProjectFileSerializer,
    CRMProjectSerializer,
)
from .upload_security import (
    create_secure_file_response,
    validate_and_sanitize_upload,
)

PROJECT_ALLOWED_SORTS = {
    'created_at': 'created_at',
    '-created_at': '-created_at',
    'deadline': 'deadline',
    '-deadline': '-deadline',
    'name': 'name',
    '-name': '-name',
    'progress': 'progress',
    '-progress': '-progress',
    'status': 'status',
}


def _get_private_project_storage_path(safe_filename):
    """
    Strictly resolves internal CRM project files inside SECURE_MEDIA_ROOT/crm_projects/
    and prevents path traversal or sibling-prefix escape.
    """
    base = Path(getattr(settings, 'SECURE_MEDIA_ROOT', None) or getattr(settings, 'MEDIA_ROOT', settings.BASE_DIR / 'media')).resolve()
    subdir = (base / 'crm_projects').resolve()
    subdir.mkdir(parents=True, exist_ok=True)
    target = (subdir / safe_filename).resolve()
    if target.parent != subdir:
        raise ValueError("Invalid storage path.")
    return target


def _record_project_activity(project, action, summary, actor):
    return CRMProjectActivity.objects.create(
        id=f"pact-{uuid.uuid4().hex[:8]}",
        project=project,
        action=action,
        summary=summary,
        actor=actor or 'System',
    )


class CRMProjectListView(APIView):
    crm_section = 'projects'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        qs = CRMProject.objects.select_related(
            'client', 'originating_deal', 'originating_proposal',
            'assigned_member', 'owner_user', 'portfolio_item',
        ).annotate(_file_count=Count('files'))

        params = request.query_params
        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(id__icontains=search)
                | Q(name__icontains=search)
                | Q(category__icontains=search)
                | Q(client__company_name__icontains=search)
                | Q(client__contact_name__icontains=search)
                | Q(originating_deal__title__icontains=search)
            )

        status_filter = (params.get('status') or '').strip()
        if status_filter and status_filter.lower() != 'all':
            qs = qs.filter(status__iexact=status_filter)

        category = (params.get('category') or '').strip()
        if category and category.lower() != 'all':
            qs = qs.filter(category__iexact=category)

        client_id = (params.get('client') or '').strip()
        if client_id:
            qs = qs.filter(client_id=client_id)

        assigned = (params.get('assigned_member') or '').strip()
        if assigned and assigned.lower() != 'all':
            qs = qs.filter(assigned_member_id=assigned)

        sort_key = (params.get('sort') or '-created_at').strip()
        qs = qs.order_by(PROJECT_ALLOWED_SORTS.get(sort_key, '-created_at'))

        grouped = {
            row['status']: row['count']
            for row in CRMProject.objects.values('status').annotate(count=Count('id'))
        }
        summary = {
            'total': sum(grouped.values()),
            'planned': grouped.get('Planned', 0),
            'active': grouped.get('Active', 0),
            'on_hold': grouped.get('On Hold', 0),
            'completed': grouped.get('Completed', 0),
            'delivered': grouped.get('Delivered', 0),
            'cancelled': grouped.get('Cancelled', 0),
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
            'results': CRMProjectSerializer(items, many=True).data,
        })

    def post(self, request):
        role = resolve_crm_role(request.user)
        if role == 'delivery' and (request.data.get('originating_deal') or request.data.get('originating_proposal')):
            return Response(
                {'detail': 'Delivery role cannot link projects to sales deals or proposals.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = CRMProjectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            proj = serializer.save(
                id=f"prj-{uuid.uuid4().hex[:8]}",
                owner_user=serializer.validated_data.get('owner_user') or request.user,
                created_by=request.user.username,
            )
            _record_project_activity(
                proj, 'Project Created',
                f"Project '{proj.name}' created (status={proj.status}, progress={proj.progress}%).",
                request.user.username,
            )
            AuditLog.objects.create(
                action='CRM Project Created',
                details=f"CRM Project #{proj.id} created (client={proj.client_id or 'none'}).",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        proj = CRMProject.objects.select_related(
            'client', 'originating_deal', 'originating_proposal',
            'assigned_member', 'owner_user', 'portfolio_item',
        ).prefetch_related('activities', 'files').get(pk=proj.id)
        return Response(CRMProjectDetailSerializer(proj, context={'request': request}).data, status=status.HTTP_201_CREATED)


class CRMProjectDetailView(APIView):
    crm_section = 'projects'
    permission_classes = [HasCRMSectionAccess]

    def _get(self, project_id):
        return (
            CRMProject.objects.select_related(
                'client', 'originating_deal', 'originating_proposal',
                'assigned_member', 'owner_user', 'portfolio_item',
            )
            .prefetch_related('activities', 'files')
            .filter(pk=project_id)
            .first()
        )

    def get(self, request, project_id):
        proj = self._get(project_id)
        if not proj:
            return Response({'detail': 'Project not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMProjectDetailSerializer(proj, context={'request': request}).data)

    def patch(self, request, project_id):
        proj = CRMProject.objects.filter(pk=project_id).first()
        if not proj:
            return Response({'detail': 'Project not found.'}, status=status.HTTP_404_NOT_FOUND)

        role = resolve_crm_role(request.user)
        if role == 'delivery' and ('originating_deal' in request.data or 'originating_proposal' in request.data):
            return Response(
                {'detail': 'Delivery role cannot modify sales deal or proposal links.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        old_status = proj.status
        old_progress = proj.progress
        old_deadline = proj.deadline
        old_member = proj.assigned_member_id
        old_name = proj.name
        old_budget = (proj.currency, str(proj.budget))
        old_delivery = proj.delivery_date
        old_start = proj.start_date
        old_links = list(proj.external_links or [])

        serializer = CRMProjectSerializer(proj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            extra = {}
            new_status = serializer.validated_data.get('status', old_status)
            if new_status == 'Delivered' and not serializer.validated_data.get('delivery_date') and not proj.delivery_date:
                extra['delivery_date'] = timezone.localdate()
            proj = serializer.save(**extra)

            changes = []
            if proj.name != old_name:
                changes.append('name updated')
            if proj.status != old_status:
                changes.append(f"status {old_status} -> {proj.status}")
            if proj.progress != old_progress:
                changes.append(f"progress {old_progress}% -> {proj.progress}%")
            if (proj.currency, str(proj.budget)) != old_budget:
                changes.append('budget updated')
            if proj.start_date != old_start:
                changes.append('start date updated')
            if proj.deadline != old_deadline:
                changes.append('deadline updated')
            if proj.delivery_date != old_delivery:
                changes.append('delivery date updated')
            if proj.assigned_member_id != old_member:
                changes.append('assigned member updated')
            if list(proj.external_links or []) != old_links:
                changes.append('external links updated')
            if changes:
                _record_project_activity(proj, 'Project Updated', f"Updated: {', '.join(changes)}.", request.user.username)
            AuditLog.objects.create(
                action='CRM Project Updated',
                details=f"CRM Project #{proj.id} updated (status={proj.status}, progress={proj.progress}%).",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        return Response(CRMProjectDetailSerializer(self._get(proj.id), context={'request': request}).data)

    def delete(self, request, project_id):
        if resolve_crm_role(request.user) != 'admin':
            return Response(
                {'detail': 'Only CRM Admin can delete project records.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        proj = CRMProject.objects.prefetch_related('files').filter(pk=project_id).first()
        if not proj:
            return Response({'detail': 'Project not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Clean up private files on disk safely
        for f in proj.files.all():
            try:
                path = _get_private_project_storage_path(f.stored_filename)
                if path.exists():
                    path.unlink()
            except Exception:
                pass
        pid = proj.id
        proj.delete()
        AuditLog.objects.create(
            action='CRM Project Deleted',
            details=f"CRM Project #{pid} deleted.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({'detail': 'Project deleted.'}, status=status.HTTP_200_OK)


class CRMProjectFileUploadView(APIView):
    """Protected internal file upload for CRM Projects (reuses upload_security pipeline)."""

    crm_section = 'projects'
    permission_classes = [HasCRMSectionAccess]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, project_id):
        role = resolve_crm_role(request.user)
        if role not in ('admin', 'delivery'):
            return Response(
                {'detail': 'Only CRM Admin and Delivery roles can upload project files.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        proj = CRMProject.objects.filter(pk=project_id).first()
        if not proj:
            return Response({'detail': 'Project not found.'}, status=status.HTTP_404_NOT_FOUND)

        uploaded = request.FILES.get('file')
        if not uploaded:
            return Response({'detail': 'No file supplied.'}, status=status.HTTP_400_BAD_REQUEST)

        # Strict multi-layer screening (size, extension, magic bytes, PDF active scan, Pillow EXIF strip)
        screened = validate_and_sanitize_upload(uploaded, sanitize_image=True)
        safe_filename = screened['safe_filename']
        target_path = _get_private_project_storage_path(safe_filename)

        stream = screened['processed_file']
        if hasattr(stream, 'seek'):
            stream.seek(0)
        with open(target_path, 'wb') as out:
            if hasattr(stream, 'chunks'):
                for chunk in stream.chunks():
                    out.write(chunk)
            else:
                out.write(stream.read())

        size_bytes = target_path.stat().st_size if target_path.exists() else screened['size']
        original_display = Path(getattr(uploaded, 'name', 'file')).name[:255]

        try:
            rec = CRMProjectFile.objects.create(
                id=f"pfil-{uuid.uuid4().hex[:8]}",
                project=proj,
                original_name=original_display,
                stored_filename=safe_filename,
                content_type=screened['content_type'],
                size_bytes=size_bytes,
                uploaded_by=request.user.username,
            )
        except Exception:
            if target_path.exists():
                target_path.unlink()
            raise
        _record_project_activity(proj, 'File Uploaded', f"Uploaded internal file '{original_display}' ({size_bytes} bytes).", request.user.username)
        AuditLog.objects.create(
            action='CRM Project File Uploaded',
            details=f"File #{rec.id} uploaded to Project #{proj.id}.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response(CRMProjectFileSerializer(rec).data, status=status.HTTP_201_CREATED)


class CRMProjectFileDetailView(APIView):
    """Protected download/delete for internal CRM Project files (NEVER public)."""

    crm_section = 'projects'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, project_id, file_id):
        role = resolve_crm_role(request.user)
        # Confidential project files are restricted to admin & delivery roles only
        if role not in ('admin', 'delivery'):
            return Response(
                {'detail': 'You do not have permission to download internal project files.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        rec = CRMProjectFile.objects.filter(pk=file_id, project_id=project_id).first()
        if not rec:
            return Response({'detail': 'File not found.'}, status=status.HTTP_404_NOT_FOUND)

        target_path = _get_private_project_storage_path(rec.stored_filename)
        if not target_path.exists():
            return Response({'detail': 'Stored file is missing on server.'}, status=status.HTTP_404_NOT_FOUND)
        return create_secure_file_response(
            target_path,
            download_name=rec.original_name,
            content_type=rec.content_type,
            as_attachment=True,
        )

    def delete(self, request, project_id, file_id):
        role = resolve_crm_role(request.user)
        if role not in ('admin', 'delivery'):
            return Response(
                {'detail': 'Only CRM Admin and Delivery roles can delete project files.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        rec = CRMProjectFile.objects.select_related('project').filter(pk=file_id, project_id=project_id).first()
        if not rec:
            return Response({'detail': 'File not found.'}, status=status.HTTP_404_NOT_FOUND)

        target_path = _get_private_project_storage_path(rec.stored_filename)
        if target_path.exists():
            target_path.unlink()
        name = rec.original_name
        proj = rec.project
        rec.delete()
        _record_project_activity(proj, 'File Deleted', f"Deleted internal file '{name}'.", request.user.username)
        AuditLog.objects.create(
            action='CRM Project File Deleted',
            details=f"File #{file_id} deleted from Project #{proj.id}.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({'detail': 'File deleted.'}, status=status.HTTP_200_OK)


class CRMProjectTeamOptionsView(APIView):
    crm_section = 'projects'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        members = TeamMember.objects.filter(status='Active').order_by('order', 'name')
        return Response([{'id': m.id, 'name': m.name, 'role': m.role} for m in members])

