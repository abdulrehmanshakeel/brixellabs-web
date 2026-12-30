"""
Clients Management & Private Client Notes API views.
Strictly enforces server-side RBAC for both clients and internal private notes.
Private notes are NEVER embedded in public pages, client emails, CSV exports,
lead/client serializers, or unauthorized role responses.
"""

import re
import uuid
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import (
    HasCRMSectionAccess,
    IsCRMUser,
    resolve_crm_role,
    user_can_access_private_notes,
    user_can_create_client,
)
from .crm_views import _get_client_ip, record_lead_activity
from .models import AuditLog, CRMClient, CRMLead, CRMPrivateNote
from .serializers import (
    CRMClientDetailSerializer,
    CRMClientSerializer,
    CRMLeadDetailSerializer,
    CRMPrivateNoteInputSerializer,
    CRMPrivateNoteSerializer,
)

CLIENT_ALLOWED_SORTS = {
    'created_at': 'created_at',
    '-created_at': '-created_at',
    'updated_at': 'updated_at',
    '-updated_at': '-updated_at',
    'company_name': 'company_name',
    '-company_name': '-company_name',
    'contact_name': 'contact_name',
    '-contact_name': '-contact_name',
    'status': 'status',
    '-status': '-status',
}


def _normalize_company(value):
    return re.sub(r'\s+', ' ', str(value or '').strip().lower())


def _parse_bool_flag(raw):
    return raw is True or (isinstance(raw, str) and raw.strip().lower() == 'true')


def find_duplicate_clients(email, company_name='', exclude_id=None):
    """
    Detect exact or potential duplicate CRM clients by normalized email + company name.
    Never auto-merges records.
    """
    norm_email = str(email or '').strip().lower()
    if not norm_email:
        return {'match_type': None, 'matches': []}
    norm_company = _normalize_company(company_name)

    qs = CRMClient.objects.filter(email__iexact=norm_email)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)

    candidates = list(qs.order_by('-created_at')[:10])
    if not candidates:
        return {'match_type': None, 'matches': []}

    exact = [c for c in candidates if _normalize_company(c.company_name) == norm_company]
    if exact:
        return {'match_type': 'exact', 'matches': exact}
    return {'match_type': 'potential', 'matches': candidates}


def _build_client_summary():
    grouped = {
        row['status']: row['count']
        for row in CRMClient.objects.values('status').annotate(count=Count('id'))
    }
    return {
        'total': sum(grouped.values()),
        'active': grouped.get('Active', 0),
        'onboarding': grouped.get('Onboarding', 0),
        'paused': grouped.get('Paused', 0),
        'inactive': grouped.get('Inactive', 0),
    }


class CRMClientOwnersView(APIView):
    """Lists active staff users eligible as client relationship owners."""

    crm_section = 'clients'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        users = User.objects.filter(is_active=True).filter(
            Q(is_staff=True) | Q(is_superuser=True)
        ).order_by('username')
        return Response([
            {'id': u.id, 'username': u.username, 'email': u.email}
            for u in users
        ])


class CRMClientListView(APIView):
    """
    Lists CRM clients (search, filter, sort, paginate) and allows authorized
    Admin/Sales staff to create clients manually with duplicate prevention.
    """

    crm_section = 'clients'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        qs = CRMClient.objects.select_related('source_lead', 'source_lead__source_inquiry', 'owner')
        params = request.query_params

        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(id__icontains=search)
                | Q(company_name__icontains=search)
                | Q(contact_name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone__icontains=search)
                | Q(country__icontains=search)
                | Q(source_lead__id__icontains=search)
            )

        status_filter = (params.get('status') or '').strip()
        if status_filter and status_filter.lower() != 'all':
            qs = qs.filter(status__iexact=status_filter)

        country_filter = (params.get('country') or '').strip()
        if country_filter and country_filter.lower() != 'all':
            qs = qs.filter(country__icontains=country_filter)

        owner_filter = (params.get('owner') or '').strip()
        if owner_filter and owner_filter.lower() != 'all':
            if owner_filter.lower() == 'me':
                qs = qs.filter(owner=request.user)
            elif owner_filter.lower() == 'unassigned':
                qs = qs.filter(owner__isnull=True)
            else:
                try:
                    qs = qs.filter(owner_id=int(owner_filter))
                except (TypeError, ValueError):
                    qs = qs.none()

        sort_key = (params.get('sort') or '-created_at').strip()
        qs = qs.order_by(CLIENT_ALLOWED_SORTS.get(sort_key, '-created_at'))

        page_param = params.get('page')
        page_size_param = params.get('page_size')
        if page_param is None and page_size_param is None:
            return Response(CRMClientSerializer(qs, many=True).data)

        try:
            page = max(1, int(page_param or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(page_size_param or 12)))
        except (TypeError, ValueError):
            page_size = 12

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
            'next': page + 1 if page < total_pages else None,
            'previous': page - 1 if page > 1 else None,
            'summary': _build_client_summary(),
            'can_create_client': user_can_create_client(request.user),
            'results': CRMClientSerializer(items, many=True).data,
        })

    def post(self, request):
        if not user_can_create_client(request.user):
            return Response(
                {'detail': 'Only CRM Admin and Sales roles can create clients.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = CRMClientSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data.get('email', '')
        company_name = serializer.validated_data.get('company_name', '')
        confirm_separate = _parse_bool_flag(request.data.get('confirm_create_separate', False))

        dup = find_duplicate_clients(email, company_name)
        if dup['match_type'] == 'exact':
            return Response(
                {
                    'detail': 'A client with the same email and company name already exists.',
                    'match_type': 'exact',
                    'requires_confirmation': False,
                    'matches': CRMClientSerializer(dup['matches'], many=True).data,
                },
                status=status.HTTP_409_CONFLICT,
            )
        if dup['match_type'] == 'potential' and not confirm_separate:
            return Response(
                {
                    'detail': (
                        'An existing client uses this email with a different company name. '
                        'Review before creating a separate client (records are never auto-merged).'
                    ),
                    'match_type': 'potential',
                    'requires_confirmation': True,
                    'matches': CRMClientSerializer(dup['matches'], many=True).data,
                },
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            client_obj = serializer.save(
                id=f"cli-{uuid.uuid4().hex[:8]}",
                owner=serializer.validated_data.get('owner') or request.user,
            )
            AuditLog.objects.create(
                action='CRM Client Created',
                details=f"CRM Client #{client_obj.id} ('{client_obj.company_name or client_obj.contact_name}') created manually.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
        client_obj = CRMClient.objects.select_related('source_lead', 'source_lead__source_inquiry', 'owner').get(pk=client_obj.id)
        return Response(CRMClientDetailSerializer(client_obj).data, status=status.HTTP_201_CREATED)


class CRMClientDetailView(APIView):
    """Retrieves or updates a CRM client profile (never embeds private notes)."""

    crm_section = 'clients'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, client_id):
        client_obj = (
            CRMClient.objects.select_related('source_lead', 'source_lead__source_inquiry', 'owner')
            .filter(pk=client_id)
            .first()
        )
        if not client_obj:
            return Response({'detail': 'CRM client not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMClientDetailSerializer(client_obj, context={'request': request}).data)

    def patch(self, request, client_id):
        client_obj = CRMClient.objects.select_related('source_lead', 'source_lead__source_inquiry', 'owner').filter(pk=client_id).first()
        if not client_obj:
            return Response({'detail': 'CRM client not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = CRMClientSerializer(client_obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        new_email = serializer.validated_data.get('email', client_obj.email)
        new_company = serializer.validated_data.get('company_name', client_obj.company_name)
        if new_email.lower() != client_obj.email.lower() or _normalize_company(new_company) != _normalize_company(client_obj.company_name):
            dup = find_duplicate_clients(new_email, new_company, exclude_id=client_obj.id)
            if dup['match_type'] == 'exact':
                return Response(
                    {
                        'detail': 'Another client already exists with this email and company name.',
                        'match_type': 'exact',
                        'matches': CRMClientSerializer(dup['matches'], many=True).data,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

        with transaction.atomic():
            client_obj = serializer.save()
            AuditLog.objects.create(
                action='CRM Client Updated',
                details=f"CRM Client #{client_obj.id} updated (status: {client_obj.status}).",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
        client_obj = CRMClient.objects.select_related('source_lead', 'source_lead__source_inquiry', 'owner').get(pk=client_obj.id)
        return Response(CRMClientDetailSerializer(client_obj, context={'request': request}).data)


class CRMLeadConvertToClientView(APIView):
    """
    Converts a Won CRMLead into a CRMClient with DB-enforced duplicate prevention.
    Preserves the original lead and inquiry history intact.
    """

    permission_classes = [IsCRMUser]

    def post(self, request, lead_id):
        if not user_can_create_client(request.user):
            return Response(
                {'detail': 'Only CRM Admin and Sales roles can convert leads to clients.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            with transaction.atomic():
                lead = (
                    CRMLead.objects.select_for_update()
                    .select_related('source_inquiry', 'owner')
                    .filter(pk=lead_id)
                    .first()
                )
                if not lead:
                    return Response({'detail': 'CRM lead not found.'}, status=status.HTTP_404_NOT_FOUND)

                existing_client = CRMClient.objects.filter(source_lead=lead).first()
                if existing_client is not None:
                    lead_full = CRMLead.objects.select_related('source_inquiry', 'owner').prefetch_related('activities').get(pk=lead.id)
                    return Response(
                        {
                            'created': False,
                            'duplicate': True,
                            'detail': 'This lead has already been converted to a client.',
                            'client': CRMClientDetailSerializer(existing_client).data,
                            'lead': CRMLeadDetailSerializer(lead_full).data,
                        },
                        status=status.HTTP_200_OK,
                    )

                if lead.stage != 'Won':
                    return Response(
                        {'detail': "Only leads in the 'Won' stage can be converted to a client."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                # Guard against creating duplicate client when another lead/manual entry already created same exact client
                dup = find_duplicate_clients(lead.email, lead.company)
                if dup['match_type'] == 'exact':
                    return Response(
                        {
                            'detail': 'An existing client already matches this lead email and company name.',
                            'match_type': 'exact',
                            'matches': CRMClientSerializer(dup['matches'], many=True).data,
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                services_list = [lead.service] if lead.service else []
                now = timezone.now()
                client_obj = CRMClient.objects.create(
                    id=f"cli-{uuid.uuid4().hex[:8]}",
                    source_lead=lead,
                    company_name=lead.company,
                    contact_name=lead.name,
                    email=lead.email,
                    phone=lead.phone,
                    country=lead.country,
                    services=services_list,
                    status='Onboarding',
                    owner=lead.owner or request.user,
                    converted_by=request.user.username,
                    converted_at=now,
                )

                record_lead_activity(
                    lead=lead,
                    action='Converted to Client',
                    summary=f"Won lead converted to CRM Client #{client_obj.id} ({client_obj.company_name or client_obj.contact_name}).",
                    actor=request.user.username,
                    field_name='converted_client',
                    old_value='',
                    new_value=client_obj.id,
                )
                AuditLog.objects.create(
                    action='Lead Converted to Client',
                    details=f"CRM Lead #{lead.id} converted to Client #{client_obj.id}.",
                    user=request.user.username,
                    ip_address=_get_client_ip(request),
                )
        except IntegrityError:
            existing_client = CRMClient.objects.filter(source_lead_id=lead_id).first()
            lead_full = CRMLead.objects.select_related('source_inquiry', 'owner').prefetch_related('activities').get(pk=lead_id)
            return Response(
                {
                    'created': False,
                    'duplicate': True,
                    'detail': 'This lead has already been converted to a client.',
                    'client': CRMClientDetailSerializer(existing_client).data if existing_client else None,
                    'lead': CRMLeadDetailSerializer(lead_full).data,
                },
                status=status.HTTP_200_OK,
            )

        lead_full = CRMLead.objects.select_related('source_inquiry', 'owner').prefetch_related('activities').get(pk=lead_id)
        client_full = CRMClient.objects.select_related('source_lead', 'source_lead__source_inquiry', 'owner').get(pk=client_obj.id)
        return Response(
            {
                'created': True,
                'duplicate': False,
                'detail': 'Won lead converted to client.',
                'client': CRMClientDetailSerializer(client_full).data,
                'lead': CRMLeadDetailSerializer(lead_full).data,
            },
            status=status.HTTP_201_CREATED,
        )


def _deny_private_note_access(request, target_type, target_id):
    AuditLog.objects.create(
        action='Private Note Access Denied',
        details=f"User '{request.user.username}' denied private note access on {target_type} '{target_id}'.",
        user=request.user.username,
        ip_address=_get_client_ip(request),
    )
    return Response(
        {'detail': 'You do not have permission to access private internal notes.'},
        status=status.HTTP_403_FORBIDDEN,
    )


class CRMLeadPrivateNoteListView(APIView):
    """Strictly protected private notes endpoint for CRM Leads (Admin & Sales only)."""

    permission_classes = [IsCRMUser]

    def get(self, request, lead_id):
        if not user_can_access_private_notes(request.user, 'lead', write=False):
            return _deny_private_note_access(request, 'lead', lead_id)
        if not CRMLead.objects.filter(pk=lead_id).exists():
            return Response({'detail': 'CRM lead not found.'}, status=status.HTTP_404_NOT_FOUND)
        notes = CRMPrivateNote.objects.filter(lead_id=lead_id).order_by('-created_at')
        return Response(CRMPrivateNoteSerializer(notes, many=True).data)

    def post(self, request, lead_id):
        if not user_can_access_private_notes(request.user, 'lead', write=True):
            return _deny_private_note_access(request, 'lead', lead_id)
        lead = CRMLead.objects.filter(pk=lead_id).first()
        if not lead:
            return Response({'detail': 'CRM lead not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = CRMPrivateNoteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            note = CRMPrivateNote.objects.create(
                id=f"note-{uuid.uuid4().hex[:8]}",
                lead=lead,
                body=serializer.validated_data['body'],
                author=request.user,
                author_username=request.user.username,
            )
            # Record action metadata ONLY — never leak private note text into global AuditLog
            AuditLog.objects.create(
                action='Private Note Created',
                details=f"Private note #{note.id} added to CRM Lead #{lead.id}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
        return Response(CRMPrivateNoteSerializer(note).data, status=status.HTTP_201_CREATED)


class CRMClientPrivateNoteListView(APIView):
    """Strictly protected private notes endpoint for CRM Clients (Admin, Sales & Delivery only)."""

    permission_classes = [IsCRMUser]

    def get(self, request, client_id):
        if not user_can_access_private_notes(request.user, 'client', write=False):
            return _deny_private_note_access(request, 'client', client_id)
        if not CRMClient.objects.filter(pk=client_id).exists():
            return Response({'detail': 'CRM client not found.'}, status=status.HTTP_404_NOT_FOUND)
        notes = CRMPrivateNote.objects.filter(client_id=client_id).order_by('-created_at')
        return Response(CRMPrivateNoteSerializer(notes, many=True).data)

    def post(self, request, client_id):
        if not user_can_access_private_notes(request.user, 'client', write=True):
            return _deny_private_note_access(request, 'client', client_id)
        client_obj = CRMClient.objects.filter(pk=client_id).first()
        if not client_obj:
            return Response({'detail': 'CRM client not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = CRMPrivateNoteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            note = CRMPrivateNote.objects.create(
                id=f"note-{uuid.uuid4().hex[:8]}",
                client=client_obj,
                body=serializer.validated_data['body'],
                author=request.user,
                author_username=request.user.username,
            )
            AuditLog.objects.create(
                action='Private Note Created',
                details=f"Private note #{note.id} added to CRM Client #{client_obj.id}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
        return Response(CRMPrivateNoteSerializer(note).data, status=status.HTTP_201_CREATED)


class CRMPrivateNoteDetailView(APIView):
    """Retrieves or edits a single private note while preserving full edit history."""

    permission_classes = [IsCRMUser]

    def get(self, request, note_id):
        note = CRMPrivateNote.objects.filter(pk=note_id).first()
        if not note:
            return Response({'detail': 'Private note not found.'}, status=status.HTTP_404_NOT_FOUND)
        target_type = 'lead' if note.lead_id else 'client'
        target_id = note.lead_id or note.client_id
        if not user_can_access_private_notes(request.user, target_type, write=False):
            return _deny_private_note_access(request, target_type, target_id)
        return Response(CRMPrivateNoteSerializer(note).data)

    def patch(self, request, note_id):
        note = CRMPrivateNote.objects.filter(pk=note_id).first()
        if not note:
            return Response({'detail': 'Private note not found.'}, status=status.HTTP_404_NOT_FOUND)

        target_type = 'lead' if note.lead_id else 'client'
        target_id = note.lead_id or note.client_id
        if not user_can_access_private_notes(request.user, target_type, write=True):
            return _deny_private_note_access(request, target_type, target_id)

        serializer = CRMPrivateNoteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_body = serializer.validated_data['body']

        if new_body == note.body:
            return Response(CRMPrivateNoteSerializer(note).data, status=status.HTTP_200_OK)

        with transaction.atomic():
            history = list(note.edit_history or [])
            history.append({
                'editor': request.user.username,
                'edited_at': timezone.now().isoformat(),
                'previous_body': note.body,
            })
            note.body = new_body
            note.last_edited_by = request.user.username
            note.edit_history = history
            note.save(update_fields=['body', 'last_edited_by', 'edit_history', 'updated_at'])

            AuditLog.objects.create(
                action='Private Note Edited',
                details=f"Private note #{note.id} edited on {target_type} #{target_id}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
        return Response(CRMPrivateNoteSerializer(note).data, status=status.HTTP_200_OK)
