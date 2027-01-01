"""
Minimal CRM foundation API views.
Reuses existing Django models (Inquiry, Service, PortfolioItem, TeamMember, AuditLog)
with strict server-side role/section authorization and audit logging.
No new database tables or migrations are introduced in this foundation phase.
"""

import re
import uuid
from decimal import Decimal
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import (
    CRM_SECTIONS,
    HasCRMSectionAccess,
    IsCRMUser,
    get_user_crm_profile,
    user_can_access_section,
)
from .models import AuditLog, CRMClient, CRMLead, CRMLeadActivity, Inquiry, PortfolioItem, Service, TeamMember
from .serializers import CRMLeadDetailSerializer, CRMLeadSerializer, CRMLeadStageSerializer


def _get_client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip() or None
    return request.META.get('REMOTE_ADDR')


class CRMMeView(APIView):
    """Returns the authenticated staff user's verified CRM role and allowed sections."""

    permission_classes = [IsCRMUser]

    def get(self, request):
        profile = get_user_crm_profile(request.user)
        if profile is None:
            return Response(
                {'detail': 'You do not have permission to access BrixelLabs CRM.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        sections = [
            {
                'slug': slug,
                **meta,
            }
            for slug, meta in CRM_SECTIONS.items()
            if slug in profile['allowed_sections']
        ]
        can_view_leads = 'leads' in profile['allowed_sections']
        return Response({
            **profile,
            'sections': sections,
            'crm_leads_count': CRMLead.objects.count() if can_view_leads else None,
            'server_time': timezone.now().isoformat(),
        })


class CRMOverviewView(APIView):
    """
    Live CRM foundation overview powered by existing database records.
    Enforces server-side RBAC for the 'overview' section.
    """

    crm_section = 'overview'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        profile = get_user_crm_profile(request.user)
        allowed = set(profile['allowed_sections'])

        can_view_leads = 'leads' in allowed
        can_view_audit = profile['role'] == 'admin'

        active_inquiries = Inquiry.objects.filter(is_deleted=False)
        total_inquiries = active_inquiries.count() if can_view_leads else None
        new_inquiries = (
            active_inquiries.filter(status__iexact='New').count()
            if can_view_leads
            else None
        )
        in_review = (
            active_inquiries.filter(status__iexact='In Review').count()
            if can_view_leads
            else None
        )
        won_inquiries = (
            active_inquiries.filter(status__iexact='Closed / Won').count()
            if can_view_leads
            else None
        )
        converted_leads_count = CRMLead.objects.count() if can_view_leads else None
        clients_count = CRMClient.objects.count() if 'clients' in allowed else None

        recent_leads = []
        if can_view_leads:
            for item in active_inquiries.order_by('-created_at')[:5]:
                recent_leads.append({
                    'id': item.id,
                    'name': item.name,
                    'company': item.company,
                    'service': item.service,
                    'status': item.status,
                    'priority': item.priority,
                    'created_at': item.created_at.isoformat() if item.created_at else None,
                })

        # Restrict global AuditLog entries (may contain lead/GDPR PII) to CRM Admin role
        recent_activity = []
        if can_view_audit:
            for log in AuditLog.objects.order_by('-timestamp')[:6]:
                recent_activity.append({
                    'id': log.id,
                    'action': log.action,
                    'user': log.user,
                    'details': log.details,
                    'timestamp': log.timestamp.isoformat() if log.timestamp else None,
                })

        return Response({
            'role': profile['role'],
            'role_label': profile['role_label'],
            'canViewLeads': can_view_leads,
            'canViewAudit': can_view_audit,
            'metrics': {
                'totalLeads': total_inquiries,
                'newLeads': new_inquiries,
                'inReviewLeads': in_review,
                'wonLeads': won_inquiries,
                'crmLeadsCount': converted_leads_count,
                'clientsCount': clients_count,
                'activeServices': Service.objects.filter(active=True).count(),
                'portfolioItems': PortfolioItem.objects.count(),
                'activeTeamMembers': TeamMember.objects.filter(status='Active').count(),
            },
            'recentLeads': recent_leads,
            'recentActivity': recent_activity,
            'availableSections': [
                {'slug': slug, **meta}
                for slug, meta in CRM_SECTIONS.items()
                if slug in allowed and slug != 'overview'
            ],
            'server_time': timezone.now().isoformat(),
        })


class CRMSectionFoundationView(APIView):
    """
    Permission-enforced foundation endpoint for upcoming CRM modules.
    Blocks unauthorized direct URL/API access on the server and records denied attempts.
    """

    permission_classes = [IsCRMUser]

    def get(self, request, section):
        clean_section = str(section or '').strip().lower()
        if clean_section not in CRM_SECTIONS:
            return Response(
                {'detail': 'CRM section not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not user_can_access_section(request.user, clean_section, write=False):
            AuditLog.objects.create(
                action='CRM Access Denied',
                details=(
                    f"User '{request.user.username}' attempted unauthorized access "
                    f"to CRM section '{clean_section}'."
                ),
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
            return Response(
                {'detail': 'You do not have permission to access this CRM section.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        profile = get_user_crm_profile(request.user)
        meta = CRM_SECTIONS[clean_section]

        existing_count = 0
        if clean_section == 'leads':
            existing_count = Inquiry.objects.filter(is_deleted=False).count()
        elif clean_section == 'clients':
            existing_count = CRMClient.objects.count()

        return Response({
            'section': clean_section,
            **meta,
            'status': 'foundation',
            'role': profile['role'],
            'role_label': profile['role_label'],
            'can_write': profile['can_write'],
            'existing_record_count': existing_count,
            'server_time': timezone.now().isoformat(),
        })


LEAD_STAGE_ORDER = [choice[0] for choice in CRMLead.STAGE_CHOICES]

LEAD_ALLOWED_SORTS = {
    'created_at': 'created_at',
    '-created_at': '-created_at',
    'updated_at': 'updated_at',
    '-updated_at': '-updated_at',
    'name': 'name',
    '-name': '-name',
    'stage': 'stage',
    '-stage': '-stage',
    'priority': 'priority',
    '-priority': '-priority',
    'estimated_budget': 'estimated_budget',
    '-estimated_budget': '-estimated_budget',
    'next_follow_up_date': 'next_follow_up_date',
    '-next_follow_up_date': '-next_follow_up_date',
}


def _normalize_company(value):
    return re.sub(r'\s+', ' ', str(value or '').strip().lower())


def find_duplicate_leads(email, company='', exclude_id=None):
    """
    Detect exact or potential duplicate leads by normalized email + company context.
    Never merges records automatically.
    Returns dict: { 'match_type': 'exact'|'potential'|None, 'matches': [...] }
    """
    norm_email = str(email or '').strip().lower()
    if not norm_email:
        return {'match_type': None, 'matches': []}
    norm_company = _normalize_company(company)

    qs = CRMLead.objects.filter(email__iexact=norm_email)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)

    candidates = list(qs.order_by('-created_at')[:10])
    if not candidates:
        return {'match_type': None, 'matches': []}

    exact_matches = []
    potential_matches = []
    for item in candidates:
        existing_comp = _normalize_company(item.company)
        if existing_comp == norm_company:
            exact_matches.append(item)
        else:
            potential_matches.append(item)

    if exact_matches:
        return {'match_type': 'exact', 'matches': exact_matches}
    return {'match_type': 'potential', 'matches': potential_matches}


def record_lead_activity(lead, action, summary, actor, field_name='', old_value='', new_value=''):
    return CRMLeadActivity.objects.create(
        id=f"lact-{uuid.uuid4().hex[:8]}",
        lead=lead,
        action=action,
        field_name=field_name,
        old_value=str(old_value if old_value is not None else ''),
        new_value=str(new_value if new_value is not None else ''),
        summary=summary,
        actor=actor or 'System',
    )


def _build_pipeline_summary():
    today = timezone.localdate()
    grouped = {
        row['stage']: row
        for row in CRMLead.objects.values('stage').annotate(
            count=Count('id'),
            budget_total=Sum('estimated_budget'),
        )
    }
    pipeline = []
    total_leads = 0
    total_budget = Decimal('0.00')
    for stage_name in LEAD_STAGE_ORDER:
        row = grouped.get(stage_name)
        cnt = row['count'] if row else 0
        b_total = row['budget_total'] if (row and row['budget_total'] is not None) else Decimal('0.00')
        total_leads += cnt
        total_budget += b_total
        pipeline.append({
            'stage': stage_name,
            'count': cnt,
            'budget_total': str(b_total),
        })

    overdue_follow_ups = CRMLead.objects.filter(
        next_follow_up_date__lt=today
    ).exclude(stage__in=('Won', 'Lost')).count()

    return {
        'stages': pipeline,
        'total_leads': total_leads,
        'total_estimated_budget': str(total_budget),
        'overdue_follow_ups': overdue_follow_ups,
    }


class CRMLeadOwnersView(APIView):
    """Returns active staff users eligible for lead ownership assignment."""

    crm_section = 'leads'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        users = User.objects.filter(is_active=True).filter(
            Q(is_staff=True) | Q(is_superuser=True)
        ).order_by('username')
        return Response([
            {'id': u.id, 'username': u.username, 'email': u.email}
            for u in users
        ])


class CRMLeadDuplicateCheckView(APIView):
    """Checks for exact or potential duplicate leads without modifying or merging records."""

    crm_section = 'leads'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        email = (request.query_params.get('email') or '').strip()
        company = (request.query_params.get('company') or '').strip()
        exclude_id = (request.query_params.get('exclude_id') or '').strip() or None
        result = find_duplicate_leads(email, company, exclude_id=exclude_id)
        return Response({
            'match_type': result['match_type'],
            'requires_confirmation': result['match_type'] == 'potential',
            'matches': CRMLeadSerializer(result['matches'], many=True).data,
        })


class CRMLeadListView(APIView):
    """
    Lists CRM leads (with search, filters, sorting, pagination & pipeline summary)
    and creates manual leads with duplicate prevention and activity history.
    Protected by server-side 'leads' section RBAC.
    """

    crm_section = 'leads'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        today = timezone.localdate()
        qs = CRMLead.objects.select_related('source_inquiry', 'owner', 'converted_client').annotate(
            _activity_count=Count('activities')
        )
        params = request.query_params

        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(id__icontains=search)
                | Q(name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone__icontains=search)
                | Q(company__icontains=search)
                | Q(country__icontains=search)
                | Q(service__icontains=search)
                | Q(source__icontains=search)
                | Q(source_inquiry__id__icontains=search)
            )

        stage = (params.get('stage') or '').strip()
        if stage and stage.lower() != 'all':
            qs = qs.filter(stage__iexact=stage)

        priority = (params.get('priority') or '').strip()
        if priority and priority.lower() != 'all':
            qs = qs.filter(priority__iexact=priority)

        source = (params.get('source') or '').strip()
        if source and source.lower() != 'all':
            qs = qs.filter(source__icontains=source)

        owner = (params.get('owner') or '').strip()
        if owner and owner.lower() != 'all':
            if owner.lower() == 'me':
                qs = qs.filter(owner=request.user)
            elif owner.lower() == 'unassigned':
                qs = qs.filter(owner__isnull=True)
            else:
                try:
                    qs = qs.filter(owner_id=int(owner))
                except (TypeError, ValueError):
                    qs = qs.none()

        follow_up = (params.get('follow_up') or '').strip().lower()
        if follow_up == 'overdue':
            qs = qs.filter(next_follow_up_date__lt=today).exclude(stage__in=('Won', 'Lost'))
        elif follow_up == 'today':
            qs = qs.filter(next_follow_up_date=today)
        elif follow_up == 'upcoming':
            qs = qs.filter(next_follow_up_date__gt=today)
        elif follow_up == 'none':
            qs = qs.filter(next_follow_up_date__isnull=True)

        sort_key = (params.get('sort') or params.get('ordering') or '-created_at').strip()
        qs = qs.order_by(LEAD_ALLOWED_SORTS.get(sort_key, '-created_at'))

        page_param = params.get('page')
        page_size_param = params.get('page_size')
        if page_param is None and page_size_param is None:
            return Response(CRMLeadSerializer(qs, many=True).data)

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
            'pipeline_summary': _build_pipeline_summary(),
            'results': CRMLeadSerializer(items, many=True).data,
        })

    def post(self, request):
        serializer = CRMLeadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data.get('email', '')
        company = serializer.validated_data.get('company', '')
        raw_confirm = request.data.get('confirm_create_separate', False)
        confirm_separate = raw_confirm is True or (
            isinstance(raw_confirm, str) and raw_confirm.strip().lower() == 'true'
        )

        dup = find_duplicate_leads(email, company)
        if dup['match_type'] == 'exact':
            return Response(
                {
                    'detail': 'A lead with the same email and company/context already exists.',
                    'match_type': 'exact',
                    'requires_confirmation': False,
                    'matches': CRMLeadSerializer(dup['matches'], many=True).data,
                },
                status=status.HTTP_409_CONFLICT,
            )
        if dup['match_type'] == 'potential' and not confirm_separate:
            return Response(
                {
                    'detail': (
                        'An existing lead uses this email with a different company/context. '
                        'Review before creating a separate lead (records are never auto-merged).'
                    ),
                    'match_type': 'potential',
                    'requires_confirmation': True,
                    'matches': CRMLeadSerializer(dup['matches'], many=True).data,
                },
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            lead = serializer.save(
                id=f"lead-{uuid.uuid4().hex[:8]}",
                owner=serializer.validated_data.get('owner') or request.user,
                source=serializer.validated_data.get('source') or 'Manual Entry',
            )
            record_lead_activity(
                lead=lead,
                action='Lead Created',
                summary=f"Manual lead created in stage '{lead.stage}' (source: {lead.source}).",
                actor=request.user.username,
                field_name='stage',
                old_value='',
                new_value=lead.stage,
            )
            AuditLog.objects.create(
                action='CRM Lead Created',
                details=f"CRM Lead #{lead.id} ('{lead.name}') created manually in stage '{lead.stage}'.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )
        lead = CRMLead.objects.select_related('source_inquiry', 'owner').prefetch_related('activities').get(pk=lead.id)
        return Response(CRMLeadDetailSerializer(lead).data, status=status.HTTP_201_CREATED)


class CRMLeadDetailView(APIView):
    """Retrieves or updates a CRM lead with activity history without altering its source inquiry."""

    crm_section = 'leads'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, lead_id):
        lead = (
            CRMLead.objects.select_related('source_inquiry', 'owner')
            .prefetch_related('activities')
            .filter(pk=lead_id)
            .first()
        )
        if not lead:
            return Response({'detail': 'CRM lead not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMLeadDetailSerializer(lead).data)

    def patch(self, request, lead_id):
        lead = CRMLead.objects.select_related('source_inquiry', 'owner').filter(pk=lead_id).first()
        if not lead:
            return Response({'detail': 'CRM lead not found.'}, status=status.HTTP_404_NOT_FOUND)

        old_stage = lead.stage
        old_owner_id = lead.owner_id
        old_owner_name = lead.owner.username if lead.owner else 'Unassigned'
        old_follow_up = lead.next_follow_up_date.isoformat() if lead.next_follow_up_date else ''
        old_budget = str(lead.estimated_budget) if lead.estimated_budget is not None else ''
        old_deal_ref = lead.linked_deal_ref
        old_proposal_ref = lead.linked_proposal_ref
        general_fields = ('name', 'email', 'phone', 'company', 'country', 'service', 'budget', 'source', 'priority', 'notes', 'lost_reason')
        old_general = {f: getattr(lead, f) for f in general_fields}

        serializer = CRMLeadSerializer(lead, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        # Check duplicate only when email or company changes
        new_email = serializer.validated_data.get('email', lead.email)
        new_company = serializer.validated_data.get('company', lead.company)
        if new_email.lower() != lead.email.lower() or _normalize_company(new_company) != _normalize_company(lead.company):
            dup = find_duplicate_leads(new_email, new_company, exclude_id=lead.id)
            if dup['match_type'] == 'exact':
                return Response(
                    {
                        'detail': 'Another lead already exists with this email and company/context.',
                        'match_type': 'exact',
                        'matches': CRMLeadSerializer(dup['matches'], many=True).data,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

        with transaction.atomic():
            extra_save = {}
            new_stage_val = serializer.validated_data.get('stage', old_stage)
            if old_stage == 'Lost' and new_stage_val != 'Lost':
                extra_save['lost_reason'] = ''
            lead = serializer.save(**extra_save)
            actor = request.user.username
            logged_any = False

            if lead.stage != old_stage:
                record_lead_activity(
                    lead, 'Stage Changed',
                    f"Stage changed from '{old_stage}' to '{lead.stage}'.",
                    actor, field_name='stage', old_value=old_stage, new_value=lead.stage,
                )
                logged_any = True
            if lead.owner_id != old_owner_id:
                new_owner_name = lead.owner.username if lead.owner else 'Unassigned'
                record_lead_activity(
                    lead, 'Owner Assigned',
                    f"Owner changed from '{old_owner_name}' to '{new_owner_name}'.",
                    actor, field_name='owner', old_value=old_owner_name, new_value=new_owner_name,
                )
                logged_any = True
            new_follow_up = lead.next_follow_up_date.isoformat() if lead.next_follow_up_date else ''
            if new_follow_up != old_follow_up:
                record_lead_activity(
                    lead, 'Follow-Up Updated',
                    f"Next follow-up date updated to {new_follow_up or 'none'}.",
                    actor, field_name='next_follow_up_date', old_value=old_follow_up, new_value=new_follow_up,
                )
                logged_any = True
            new_budget = str(lead.estimated_budget) if lead.estimated_budget is not None else ''
            if new_budget != old_budget:
                record_lead_activity(
                    lead, 'Budget Updated',
                    f"Estimated budget updated from '{old_budget or 'unset'}' to '{new_budget or 'unset'}'.",
                    actor, field_name='estimated_budget', old_value=old_budget, new_value=new_budget,
                )
                logged_any = True
            if lead.linked_deal_ref != old_deal_ref or lead.linked_proposal_ref != old_proposal_ref:
                record_lead_activity(
                    lead, 'Link Updated',
                    f"Linked refs updated (Deal: '{lead.linked_deal_ref or 'none'}', Proposal: '{lead.linked_proposal_ref or 'none'}').",
                    actor, field_name='links',
                    old_value=f"deal={old_deal_ref};proposal={old_proposal_ref}",
                    new_value=f"deal={lead.linked_deal_ref};proposal={lead.linked_proposal_ref}",
                )
                logged_any = True

            changed_general = [f for f in general_fields if getattr(lead, f) != old_general[f]]
            if changed_general:
                record_lead_activity(
                    lead, 'Lead Updated',
                    f"Lead details updated ({', '.join(changed_general)}).",
                    actor,
                )
                logged_any = True

            if logged_any:
                AuditLog.objects.create(
                    action='CRM Lead Updated',
                    details=f"CRM Lead #{lead.id} updated (stage: {lead.stage}).",
                    user=actor,
                    ip_address=_get_client_ip(request),
                )
        lead = CRMLead.objects.select_related('source_inquiry', 'owner').prefetch_related('activities').get(pk=lead.id)
        return Response(CRMLeadDetailSerializer(lead).data)


class CRMLeadStageView(APIView):
    """Explicit stage transition endpoint recording immutable lead history."""

    crm_section = 'leads'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request, lead_id):
        lead = CRMLead.objects.select_related('source_inquiry', 'owner').filter(pk=lead_id).first()
        if not lead:
            return Response({'detail': 'CRM lead not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = CRMLeadStageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_stage = serializer.validated_data['stage']
        lost_reason = serializer.validated_data.get('lost_reason', '')

        old_stage = lead.stage
        if new_stage == old_stage and (new_stage != 'Lost' or lost_reason == lead.lost_reason):
            lead = CRMLead.objects.select_related('source_inquiry', 'owner').prefetch_related('activities').get(pk=lead.id)
            return Response(CRMLeadDetailSerializer(lead).data, status=status.HTTP_200_OK)

        lead.stage = new_stage
        if new_stage == 'Lost':
            lead.lost_reason = lost_reason
        elif old_stage == 'Lost':
            lead.lost_reason = ''
        lead.save(update_fields=['stage', 'lost_reason', 'updated_at'])

        summary = f"Stage changed from '{old_stage}' to '{new_stage}'."
        if new_stage == 'Lost' and lost_reason:
            summary += f" Reason: {lost_reason}"
        record_lead_activity(
            lead, 'Stage Changed', summary, request.user.username,
            field_name='stage', old_value=old_stage, new_value=new_stage,
        )
        AuditLog.objects.create(
            action='CRM Lead Stage Changed',
            details=f"CRM Lead #{lead.id}: {old_stage} -> {new_stage}.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        lead = CRMLead.objects.select_related('source_inquiry', 'owner').prefetch_related('activities').get(pk=lead.id)
        return Response(CRMLeadDetailSerializer(lead).data, status=status.HTTP_200_OK)
