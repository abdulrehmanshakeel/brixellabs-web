"""
Outreach Prospects List, Detail Profile, Archive/Restore, CSV Import (with column mapping),
Authorized CSV Export, Persistent Suppression, and Promote-to-Lead API views.
- Links directly to existing CRMLead, CRMClient, CRMDeal, Inquiry, and CRMTask models.
- Never auto-merges duplicates, never leaks CRMPrivateNote or secrets.
- Uses archive/restore instead of irreversible delete by default.
"""

import csv
import io
import json
import uuid

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.db.models.functions import Lower
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, resolve_crm_role, user_has_outreach_capability
from .crm_views import _get_client_ip, record_lead_activity
from .models import (
    AuditLog,
    CRMClient,
    CRMDeal,
    CRMLead,
    CRMTask,
    Inquiry,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachCompany,
    OutreachConsentRecord,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequenceEnrollment,
    OutreachSuppression,
)
from .outreach_utils import (
    find_duplicate_prospects,
    is_email_suppressed,
    normalize_company_name,
    normalize_domain,
    normalize_email,
    normalize_tags,
    record_outreach_audit,
)
from .serializers import CRMLeadSerializer, sanitize_text

MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_CSV_ROWS = 500
VALID_STAGES = {c[0] for c in OutreachProspect.STAGE_CHOICES}
VALID_PRIORITIES = {c[0] for c in OutreachProspect.PRIORITY_CHOICES}
VALID_SUPPRESSION_REASONS = {c[0] for c in OutreachSuppression.REASON_CHOICES}

SENT_STATUSES = ('queued', 'accepted', 'delivered', 'opened', 'replied')
DELIVERY_ISSUE_STATUSES = ('bounced', 'complained', 'failed', 'suppressed', 'not_configured')
TERMINAL_STAGES = ('Converted', 'Unqualified', 'Unsubscribed', 'Bounced', 'Not Interested', 'Invalid Address', 'Archived')

PRIORITY_RANK = Case(
    When(priority='Urgent', then=Value(4)),
    When(priority='High', then=Value(3)),
    When(priority='Medium', then=Value(2)),
    When(priority='Low', then=Value(1)),
    default=Value(0),
    output_field=IntegerField(),
)

CSV_TARGET_FIELDS = (
    'email', 'first_name', 'last_name', 'full_name', 'company_name',
    'website', 'role_title', 'country', 'phone', 'service_fit', 'source', 'notes', 'tags',
)

DEFAULT_HEADER_ALIASES = {
    'email': ('email', 'e-mail', 'email address', 'work email'),
    'first_name': ('first_name', 'firstname', 'first name', 'given name'),
    'last_name': ('last_name', 'lastname', 'last name', 'surname'),
    'full_name': ('full_name', 'fullname', 'full name', 'name', 'contact', 'contact name'),
    'company_name': ('company_name', 'company', 'organization', 'org', 'account'),
    'website': ('website', 'domain', 'company website', 'url'),
    'role_title': ('role_title', 'role', 'title', 'job title', 'position'),
    'country': ('country', 'location', 'region', 'city'),
    'phone': ('phone', 'whatsapp', 'telephone', 'mobile'),
    'service_fit': ('service_fit', 'service', 'interest', 'category'),
    'source': ('source', 'lead source', 'origin'),
    'notes': ('notes', 'note', 'comments'),
    'tags': ('tags', 'tag', 'labels'),
}


def _csv_safe(value):
    text = str(value if value is not None else '')
    dangerous = ('=', '+', '-', '@', '\t', '\r')
    stripped = text.lstrip(' ')
    if text and (text[0] in dangerous or (stripped and stripped[0] in dangerous)):
        return "'" + text
    return text


def _serialize_prospect(p, suppressed_set=None):
    is_sup = (
        p.email_normalized in suppressed_set
        if suppressed_set is not None
        else is_email_suppressed(p.email_normalized)
    )
    return {
        'id': p.id,
        'email': p.email_normalized,
        'first_name': p.first_name,
        'last_name': p.last_name,
        'full_name': p.full_name,
        'role_title': p.role_title,
        'phone': p.phone,
        'country': p.country,
        'linkedin_url': p.linkedin_url,
        'company_id': p.company_id,
        'company_name': p.company.name if p.company_id else p.company_name,
        'company_domain': p.company.domain_normalized if p.company_id else '',
        'website': p.company.website if p.company_id else '',
        'service_fit': p.service_fit,
        'score': p.score,
        'notes': p.notes,
        'source': p.source,
        'stage': p.stage,
        'stage_reason': p.stage_reason,
        'stage_changed_at': p.stage_changed_at.isoformat() if p.stage_changed_at else None,
        'stage_changed_by': p.stage_changed_by,
        'attention_reason': p.attention_reason,
        'delivery_blocked': p.delivery_blocked,
        'delivery_blocked_reason': p.delivery_blocked_reason,
        'priority': p.priority,
        'tags': p.tags or [],
        'next_action': p.next_action,
        'next_action_at': p.next_action_at.isoformat() if p.next_action_at else None,
        'owner_id': p.owner_id,
        'owner_username': p.owner.username if p.owner_id else None,
        'linked_lead_id': p.linked_lead_id,
        'linked_client_id': p.linked_client_id,
        'matched_inquiry_id': p.matched_inquiry_id,
        'is_archived': p.is_archived,
        'archived_at': p.archived_at.isoformat() if p.archived_at else None,
        'archived_by': p.archived_by,
        'is_suppressed': is_sup,
        'created_by': p.created_by,
        'created_at': p.created_at.isoformat() if p.created_at else None,
        'updated_at': p.updated_at.isoformat() if p.updated_at else None,
    }


def _get_or_create_company(company_name, website='', country='', owner=None):
    clean_name = sanitize_text(company_name, 255)
    norm_dom = normalize_domain(website)
    if not clean_name and not norm_dom:
        return None
    if norm_dom:
        existing = OutreachCompany.objects.filter(domain_normalized=norm_dom).first()
        if existing:
            return existing
    if clean_name:
        existing = OutreachCompany.objects.filter(name_normalized=normalize_company_name(clean_name)).first()
        if existing:
            return existing
    return OutreachCompany.objects.create(
        name=clean_name or norm_dom,
        website=sanitize_text(website, 255),
        country=sanitize_text(country, 128),
        owner=owner,
    )


def _compute_tab_id_sets(base_qs):
    """Returns deduplicated PK sets for each quick tab matching Overview definitions."""
    now = timezone.now()
    base_ids = set(base_qs.values_list('id', flat=True))
    sent_ids = set(
        OutreachEmailMessage.objects.filter(
            direction='outbound', delivery_status__in=SENT_STATUSES, prospect_id__in=base_ids
        ).values_list('prospect_id', flat=True).distinct()
    )
    inbound_ids = set(
        OutreachEmailMessage.objects.filter(
            direction='inbound', prospect_id__in=base_ids
        ).values_list('prospect_id', flat=True).distinct()
    )
    thread_reply_ids = set(
        OutreachEmailThread.objects.filter(
            has_reply=True, prospect_id__in=base_ids
        ).values_list('prospect_id', flat=True).distinct()
    )
    issue_ids = set(
        OutreachEmailMessage.objects.filter(
            direction='outbound', delivery_status__in=DELIVERY_ISSUE_STATUSES, prospect_id__in=base_ids
        ).values_list('prospect_id', flat=True).distinct()
    )
    stage_rows = list(base_qs.values('id', 'stage', 'next_action_at'))
    new_ids = set()
    qualified_ids = set()
    replied_ids = inbound_ids | thread_reply_ids
    waiting_ids = set()
    attention_ids = set(issue_ids)
    for r in stage_rows:
        pid, st, na = r['id'], r['stage'], r['next_action_at']
        if st in ('New', 'New Prospect'):
            new_ids.add(pid)
        if st in ('Qualified', 'Converted'):
            qualified_ids.add(pid)
        if st in ('Replied', 'Reply Received'):
            replied_ids.add(pid)
            attention_ids.add(pid)
        if st == 'Needs Attention' or st in ('Bounced', 'Invalid Address'):
            attention_ids.add(pid)
        if na and na < now and st not in TERMINAL_STAGES:
            attention_ids.add(pid)
        if (pid in sent_ids or st in ('First Outreach', 'Waiting')) and pid not in replied_ids and st not in TERMINAL_STAGES:
            waiting_ids.add(pid)
    return {
        'all': base_ids,
        'new': new_ids,
        'first_outreach': sent_ids,
        'replies': replied_ids,
        'waiting': waiting_ids,
        'needs_attention': attention_ids,
        'qualified': qualified_ids,
        'delivery_issues': issue_ids,
    }


def _apply_prospect_filters(params, suppressed_emails):
    qs = OutreachProspect.objects.select_related('company', 'owner').all()

    archived = (params.get('archived') or 'false').strip().lower()
    if archived == 'true':
        qs = qs.filter(is_archived=True)
    elif archived == 'all':
        pass
    else:
        qs = qs.filter(is_archived=False)

    search = (params.get('q') or params.get('search') or '').strip()
    if search:
        qs = qs.filter(
            Q(full_name__icontains=search)
            | Q(email_normalized__icontains=search)
            | Q(company_name__icontains=search)
            | Q(company__name__icontains=search)
            | Q(company__domain_normalized__icontains=search)
            | Q(country__icontains=search)
            | Q(role_title__icontains=search)
            | Q(service_fit__icontains=search)
            | Q(source__icontains=search)
        )

    stage = (params.get('stage') or '').strip()
    if stage and stage.lower() != 'all':
        qs = qs.filter(stage__iexact=stage)

    priority = (params.get('priority') or '').strip()
    if priority and priority.lower() != 'all':
        qs = qs.filter(priority__iexact=priority)

    source = (params.get('source') or '').strip()
    if source and source.lower() != 'all':
        qs = qs.filter(source__iexact=source)

    owner_id = (params.get('owner') or '').strip()
    if owner_id == 'unassigned':
        qs = qs.filter(owner__isnull=True)
    elif owner_id.isdigit():
        qs = qs.filter(owner_id=int(owner_id))

    campaign_id = (params.get('campaign') or '').strip()
    if campaign_id and campaign_id.lower() != 'all':
        qs = qs.filter(campaign_memberships__campaign_id=campaign_id).distinct()

    sup_filter = (params.get('suppressed') or '').strip().lower()
    if sup_filter == 'true':
        qs = qs.filter(email_normalized__in=suppressed_emails)
    elif sup_filter == 'false':
        qs = qs.exclude(email_normalized__in=suppressed_emails)

    tab_sets = _compute_tab_id_sets(qs)
    tab = (params.get('tab') or 'all').strip().lower()
    if tab in tab_sets and tab != 'all':
        qs = qs.filter(id__in=tab_sets[tab])

    sort_key = (params.get('sort') or '-updated_at').strip()
    if sort_key == 'priority':
        qs = qs.annotate(_prio_rank=PRIORITY_RANK).order_by('-_prio_rank', '-updated_at')
    elif sort_key == '-priority':
        qs = qs.annotate(_prio_rank=PRIORITY_RANK).order_by('_prio_rank', '-updated_at')
    elif sort_key == 'next_step':
        qs = qs.order_by('next_action_at', '-updated_at')
    elif sort_key == 'score':
        qs = qs.order_by('-score', '-updated_at')
    elif sort_key in ('created_at', '-created_at', 'updated_at', '-updated_at', 'full_name', '-full_name', 'stage'):
        qs = qs.order_by(sort_key)
    else:
        qs = qs.order_by('-updated_at')

    tab_counts = {k: len(v) for k, v in tab_sets.items()}
    return qs, tab_counts


def _auto_detect_mapping(headers):
    mapping = {}
    lower_headers = {str(h).strip().lower(): h for h in headers if h}
    for target, aliases in DEFAULT_HEADER_ALIASES.items():
        for alias in aliases:
            if alias in lower_headers:
                mapping[target] = lower_headers[alias]
                break
    return mapping


def _prospect_summary():
    active_qs = OutreachProspect.objects.filter(is_archived=False)
    grouped = {
        row['stage']: row['count']
        for row in active_qs.values('stage').annotate(count=Count('id'))
    }
    return {
        'total': sum(grouped.values()),
        'new': grouped.get('New', 0),
        'contacted': grouped.get('Contacted', 0),
        'replied': grouped.get('Replied', 0),
        'qualified': grouped.get('Qualified', 0),
        'converted': grouped.get('Converted', 0),
        'archived': OutreachProspect.objects.filter(is_archived=True).count(),
        'suppressed': OutreachSuppression.objects.filter(is_active=True).count(),
        'by_stage': grouped,
    }


class OutreachProspectOwnersView(APIView):
    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        users = User.objects.filter(is_active=True, is_staff=True).order_by('username')
        return Response([{'id': u.id, 'username': u.username, 'email': u.email} for u in users])


class OutreachProspectListView(APIView):
    """List, search, filter, quick-tab, sort, paginate, and create OutreachProspects."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        suppressed_emails = set(
            OutreachSuppression.objects.filter(is_active=True).values_list('email_normalized', flat=True)
        )
        qs, tab_counts = _apply_prospect_filters(request.query_params, suppressed_emails)

        try:
            page = max(1, int(request.query_params.get('page') or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(request.query_params.get('page_size') or 20)))
        except (TypeError, ValueError):
            page_size = 20

        total = qs.count()
        total_pages = max(1, (total + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        start = (page - 1) * page_size
        rows = list(qs[start:start + page_size])

        sources = list(
            OutreachProspect.objects.exclude(source='')
            .values_list('source', flat=True)
            .distinct()
            .order_by('source')[:50]
        )
        campaigns = list(
            OutreachCampaign.objects.order_by('name').values('id', 'name')[:100]
        )

        return Response({
            'count': total,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'summary': _prospect_summary(),
            'tab_counts': tab_counts,
            'filter_options': {'sources': sources, 'campaigns': campaigns},
            'results': [_serialize_prospect(r, suppressed_emails) for r in rows],
        })

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            email_norm = normalize_email(data.get('email'))
        except DjangoValidationError as exc:
            return Response({'detail': exc.messages[0]}, status=status.HTTP_400_BAD_REQUEST)

        stage = sanitize_text(data.get('stage') or 'New Prospect', 32)
        if stage not in VALID_STAGES:
            return Response({'detail': f"Invalid stage '{stage}'."}, status=status.HTTP_400_BAD_REQUEST)

        priority = sanitize_text(data.get('priority') or 'Medium', 16)
        if priority not in VALID_PRIORITIES:
            return Response({'detail': f"Invalid priority '{priority}'."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            score = int(data.get('score') or 0)
            if score < 0 or score > 100:
                raise ValueError()
        except (TypeError, ValueError):
            return Response({'detail': 'Score must be an integer between 0 and 100.'}, status=status.HTTP_400_BAD_REQUEST)

        next_action_at = None
        if data.get('next_action_at'):
            next_action_at = parse_datetime(str(data['next_action_at']))
            if next_action_at and timezone.is_naive(next_action_at):
                next_action_at = timezone.make_aware(next_action_at, timezone.get_current_timezone())

        raw_tags = data.get('tags', [])
        if isinstance(raw_tags, str):
            raw_tags = [t.strip() for t in raw_tags.split(',') if t.strip()]
        try:
            tags = normalize_tags(raw_tags)
        except DjangoValidationError as exc:
            return Response({'detail': exc.messages[0]}, status=status.HTTP_400_BAD_REQUEST)

        dup = find_duplicate_prospects(
            email=email_norm,
            domain=data.get('website') or '',
            company_name=data.get('company_name') or '',
        )
        if dup['exact_prospect'] is not None:
            return Response(
                {
                    'detail': f"A prospect with email '{email_norm}' already exists.",
                    'duplicate': True,
                    'existing_prospect': _serialize_prospect(dup['exact_prospect']),
                },
                status=status.HTTP_409_CONFLICT,
            )

        owner = None
        if data.get('owner_id'):
            owner = User.objects.filter(pk=data['owner_id'], is_active=True, is_staff=True).first()
            if not owner:
                return Response({'detail': 'Selected owner is not an active staff user.'}, status=status.HTTP_400_BAD_REQUEST)

        company_obj = _get_or_create_company(
            data.get('company_name') or '',
            website=data.get('website') or '',
            country=data.get('country') or '',
            owner=owner,
        )

        matched_inquiry = dup['existing_inquiries'][0] if dup['existing_inquiries'] else None
        linked_client = dup['existing_clients'][0] if dup['existing_clients'] else None

        try:
            with transaction.atomic():
                prospect = OutreachProspect.objects.create(
                    email=email_norm,
                    first_name=sanitize_text(data.get('first_name') or '', 128),
                    last_name=sanitize_text(data.get('last_name') or '', 128),
                    full_name=sanitize_text(data.get('full_name') or '', 255),
                    role_title=sanitize_text(data.get('role_title') or '', 160),
                    phone=sanitize_text(data.get('phone') or '', 64),
                    country=sanitize_text(data.get('country') or '', 128),
                    linkedin_url=sanitize_text(data.get('linkedin_url') or '', 255),
                    company=company_obj,
                    company_name=company_obj.name if company_obj else sanitize_text(data.get('company_name') or '', 255),
                    service_fit=sanitize_text(data.get('service_fit') or '', 255),
                    score=score,
                    notes=sanitize_text(data.get('notes') or '', 2000),
                    source=sanitize_text(data.get('source') or 'Manual Entry', 128),
                    stage='Unsubscribed' if dup['suppressed'] else stage,
                    priority=priority,
                    tags=tags,
                    next_action=sanitize_text(data.get('next_action') or '', 255),
                    next_action_at=next_action_at,
                    owner=owner,
                    linked_client=linked_client,
                    matched_inquiry=matched_inquiry,
                    created_by=request.user.username,
                )
                lawful_basis = sanitize_text(data.get('lawful_basis') or 'unknown', 32)
                if lawful_basis not in {c[0] for c in OutreachConsentRecord.LAWFUL_BASIS_CHOICES}:
                    lawful_basis = 'unknown'
                OutreachConsentRecord.objects.create(
                    prospect=prospect,
                    email_normalized=email_norm,
                    lawful_basis=lawful_basis,
                    consent_status='withdrawn' if dup['suppressed'] else 'pending',
                    source=prospect.source,
                    captured_by=request.user.username,
                    captured_at=timezone.now(),
                )
                record_outreach_audit(
                    action='prospect_created',
                    summary=f"Created outreach prospect '{prospect.full_name}' ({email_norm}).",
                    actor=request.user.username,
                    prospect=prospect,
                    client=linked_client,
                    metadata={'suppressed': dup['suppressed'], 'matched_inquiry': bool(matched_inquiry)},
                )
                AuditLog.objects.create(
                    action='Outreach Prospect Created',
                    details=f"Prospect #{prospect.id} ({email_norm}) created by {request.user.username}.",
                    user=request.user.username,
                    ip_address=_get_client_ip(request),
                )
        except (DjangoValidationError, IntegrityError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                'prospect': _serialize_prospect(prospect),
                'warnings': {
                    'suppressed': dup['suppressed'],
                    'matched_inquiry_id': matched_inquiry.id if matched_inquiry else None,
                    'existing_client_id': linked_client.id if linked_client else None,
                    'existing_lead_id': dup['existing_leads'][0].id if dup['existing_leads'] else None,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class OutreachProspectDetailView(APIView):
    """Full Prospect Profile with tasks, email timeline, campaign/sequence history, and linked CRM."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, prospect_id):
        prospect = (
            OutreachProspect.objects.select_related('company', 'owner', 'linked_lead', 'linked_client', 'matched_inquiry')
            .filter(pk=prospect_id)
            .first()
        )
        if not prospect:
            return Response({'detail': 'Outreach prospect not found.'}, status=status.HTTP_404_NOT_FOUND)

        data = _serialize_prospect(prospect)
        data['tasks'] = [
            {
                'id': t.id,
                'title': t.title,
                'status': t.status,
                'priority': t.priority,
                'due_at': t.due_at.isoformat() if t.due_at else None,
                'is_overdue': t.is_overdue,
                'assignee': t.assignee.username if t.assignee_id else 'Unassigned',
            }
            for t in CRMTask.objects.select_related('assignee').filter(outreach_prospect=prospect).order_by('due_at', '-created_at')[:30]
        ]
        data['email_timeline'] = [
            {
                'id': m.id,
                'direction': m.direction,
                'subject': m.subject,
                'sender_email': m.sender_email,
                'recipient_email': m.recipient_email_normalized,
                'delivery_status': m.delivery_status,
                'provider': m.provider,
                'sent_at': m.sent_at.isoformat() if m.sent_at else m.created_at.isoformat(),
                'status_evidence': m.status_evidence,
                'error_message': m.error_message,
            }
            for m in OutreachEmailMessage.objects.filter(prospect=prospect).order_by('-created_at')[:50]
        ]
        data['campaign_history'] = [
            {
                'id': cm.id,
                'campaign_id': cm.campaign_id,
                'campaign_name': cm.campaign.name,
                'campaign_status': cm.campaign.status,
                'member_status': cm.status,
                'source': cm.source,
                'added_at': cm.added_at.isoformat(),
            }
            for cm in OutreachCampaignMember.objects.select_related('campaign').filter(prospect=prospect).order_by('-added_at')[:25]
        ]
        data['sequence_history'] = [
            {
                'id': se.id,
                'sequence_id': se.sequence_id,
                'sequence_name': se.sequence.name,
                'current_step_order': se.current_step_order,
                'status': se.status,
                'next_send_at': se.next_send_at.isoformat() if se.next_send_at else None,
                'stopped_reason': se.stopped_reason,
                'enrolled_at': se.enrolled_at.isoformat(),
            }
            for se in OutreachSequenceEnrollment.objects.select_related('sequence').filter(prospect=prospect).order_by('-enrolled_at')[:25]
        ]
        deals_q = Q(pk__in=[])
        if prospect.linked_lead_id:
            deals_q |= Q(lead_id=prospect.linked_lead_id)
        if prospect.linked_client_id:
            deals_q |= Q(client_id=prospect.linked_client_id)
        deals = [
            {
                'id': d.id,
                'title': d.title,
                'stage': d.stage,
                'currency': d.currency,
                'estimated_value': str(d.estimated_value),
            }
            for d in CRMDeal.objects.filter(deals_q).order_by('-created_at')[:10]
        ] if (prospect.linked_lead_id or prospect.linked_client_id) else []

        data['linked_crm'] = {
            'lead': {'id': prospect.linked_lead.id, 'name': prospect.linked_lead.name, 'stage': prospect.linked_lead.stage} if prospect.linked_lead_id else None,
            'client': {'id': prospect.linked_client.id, 'company_name': prospect.linked_client.company_name or prospect.linked_client.contact_name, 'status': prospect.linked_client.status} if prospect.linked_client_id else None,
            'inquiry': {'id': prospect.matched_inquiry.id, 'service': prospect.matched_inquiry.service, 'status': prospect.matched_inquiry.status} if prospect.matched_inquiry_id else None,
            'deals': deals,
        }
        data['audit_events'] = [
            {
                'id': a.id,
                'action': a.action,
                'summary': a.summary,
                'actor': a.actor,
                'created_at': a.created_at.isoformat(),
            }
            for a in prospect.audit_events.order_by('-created_at')[:30]
        ]
        return Response(data)

    def patch(self, request, prospect_id):
        prospect = OutreachProspect.objects.select_related('company', 'owner').filter(pk=prospect_id).first()
        if not prospect:
            return Response({'detail': 'Outreach prospect not found.'}, status=status.HTTP_404_NOT_FOUND)

        data = request.data if isinstance(request.data, dict) else {}
        requested_stage = None
        if 'stage' in data:
            st = sanitize_text(data['stage'], 32)
            if st not in VALID_STAGES:
                return Response({'detail': f"Invalid stage '{st}'."}, status=status.HTTP_400_BAD_REQUEST)
            requested_stage = st

        if 'priority' in data:
            pr = sanitize_text(data['priority'], 16)
            if pr not in VALID_PRIORITIES:
                return Response({'detail': f"Invalid priority '{pr}'."}, status=status.HTTP_400_BAD_REQUEST)
            prospect.priority = pr

        if 'score' in data:
            try:
                sc = int(data['score'])
                if sc < 0 or sc > 100:
                    raise ValueError()
                prospect.score = sc
            except (TypeError, ValueError):
                return Response({'detail': 'Score must be an integer between 0 and 100.'}, status=status.HTTP_400_BAD_REQUEST)

        if 'next_action_at' in data:
            if not data['next_action_at']:
                prospect.next_action_at = None
            else:
                parsed = parse_datetime(str(data['next_action_at']))
                if not parsed:
                    return Response({'detail': 'Invalid next_action_at datetime.'}, status=status.HTTP_400_BAD_REQUEST)
                prospect.next_action_at = (
                    timezone.make_aware(parsed, timezone.get_current_timezone())
                    if timezone.is_naive(parsed)
                    else parsed
                )

        for field, max_len in (
            ('first_name', 128), ('last_name', 128), ('full_name', 255),
            ('role_title', 160), ('phone', 64), ('country', 128),
            ('linkedin_url', 255), ('company_name', 255), ('service_fit', 255),
            ('notes', 2000), ('source', 128), ('next_action', 255),
        ):
            if field in data:
                setattr(prospect, field, sanitize_text(data[field] or '', max_len))

        if 'website' in data and prospect.company_id:
            prospect.company.website = sanitize_text(data['website'] or '', 255)
            prospect.company.save()
        elif data.get('website') and not prospect.company_id:
            comp = _get_or_create_company(prospect.company_name, website=data['website'], country=prospect.country, owner=prospect.owner)
            prospect.company = comp

        if 'tags' in data:
            raw_tags = data['tags']
            if isinstance(raw_tags, str):
                raw_tags = [t.strip() for t in raw_tags.split(',') if t.strip()]
            try:
                prospect.tags = normalize_tags(raw_tags)
            except DjangoValidationError as exc:
                return Response({'detail': exc.messages[0]}, status=status.HTTP_400_BAD_REQUEST)

        if 'owner_id' in data:
            if not data['owner_id']:
                prospect.owner = None
            else:
                owner = User.objects.filter(pk=data['owner_id'], is_active=True, is_staff=True).first()
                if not owner:
                    return Response({'detail': 'Invalid owner user.'}, status=status.HTTP_400_BAD_REQUEST)
                prospect.owner = owner

        try:
            prospect.save()
        except (DjangoValidationError, IntegrityError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if requested_stage is not None and requested_stage != prospect.stage:
            from .outreach_stages import StageError, transition_prospect_stage
            try:
                transition_prospect_stage(
                    prospect_id=prospect.id,
                    to_stage=requested_stage,
                    actor=request.user.username,
                    reason=str(data.get('stage_reason') or data.get('reason') or 'Updated via prospect profile.'),
                    next_action=prospect.next_action,
                    source='profile_edit',
                    expected_stage=data.get('expected_stage'),
                    is_admin=(resolve_crm_role(request.user) == 'admin'),
                    override_compliance=bool(data.get('override_compliance', False)),
                )
                prospect.refresh_from_db()
            except StageError as exc:
                return Response({'detail': str(exc)}, status=exc.http_status)

        record_outreach_audit(
            action='prospect_updated',
            summary=f"Updated prospect '{prospect.full_name}' (stage={prospect.stage}, priority={prospect.priority}, score={prospect.score}).",
            actor=request.user.username,
            prospect=prospect,
            lead=prospect.linked_lead,
            client=prospect.linked_client,
        )
        return Response(_serialize_prospect(prospect))

    def delete(self, request, prospect_id):
        if resolve_crm_role(request.user) != 'admin':
            return Response({'detail': 'Only CRM Admin can permanently delete outreach prospects. Use archive instead.'}, status=status.HTTP_403_FORBIDDEN)
        prospect = OutreachProspect.objects.filter(pk=prospect_id).first()
        if not prospect:
            return Response({'detail': 'Outreach prospect not found.'}, status=status.HTTP_404_NOT_FOUND)
        if prospect.linked_lead_id:
            return Response({'detail': 'Cannot delete a prospect already linked to a CRM Lead. Use archive instead.'}, status=status.HTTP_400_BAD_REQUEST)
        pid, email = prospect.id, prospect.email_normalized
        prospect.delete()
        AuditLog.objects.create(
            action='Outreach Prospect Deleted',
            details=f"Prospect #{pid} ({email}) permanently deleted by {request.user.username}.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class OutreachProspectArchiveView(APIView):
    """Safe reversible archive action (preferred over irreversible delete)."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, prospect_id):
        prospect = OutreachProspect.objects.filter(pk=prospect_id).first()
        if not prospect:
            return Response({'detail': 'Outreach prospect not found.'}, status=status.HTTP_404_NOT_FOUND)
        prospect.is_archived = True
        prospect.archived_at = timezone.now()
        prospect.archived_by = request.user.username
        prospect.save()
        record_outreach_audit('prospect_archived', f"Archived prospect '{prospect.full_name}'.", actor=request.user.username, prospect=prospect)
        return Response(_serialize_prospect(prospect))


class OutreachProspectRestoreView(APIView):
    """Restore an archived OutreachProspect back to active list."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, prospect_id):
        prospect = OutreachProspect.objects.filter(pk=prospect_id).first()
        if not prospect:
            return Response({'detail': 'Outreach prospect not found.'}, status=status.HTTP_404_NOT_FOUND)
        prospect.is_archived = False
        prospect.archived_at = None
        prospect.archived_by = ''
        prospect.save()
        record_outreach_audit('prospect_restored', f"Restored prospect '{prospect.full_name}'.", actor=request.user.username, prospect=prospect)
        return Response(_serialize_prospect(prospect))


class OutreachProspectPromoteToLeadView(APIView):
    """Promotes an OutreachProspect to an existing CRMLead (PostgreSQL-safe select_for_update)."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, prospect_id):
        with transaction.atomic():
            prospect = OutreachProspect.objects.select_for_update().filter(pk=prospect_id).first()
            if not prospect:
                return Response({'detail': 'Outreach prospect not found.'}, status=status.HTTP_404_NOT_FOUND)

            if prospect.linked_lead_id:
                existing = CRMLead.objects.get(pk=prospect.linked_lead_id)
                return Response(
                    {
                        'created': False,
                        'duplicate': True,
                        'detail': 'This prospect is already linked to a CRM Lead.',
                        'lead': CRMLeadSerializer(existing).data,
                        'prospect': _serialize_prospect(prospect),
                    },
                    status=status.HTTP_200_OK,
                )

            existing_by_email = CRMLead.objects.filter(email__iexact=prospect.email_normalized).first()
            if existing_by_email and not hasattr(existing_by_email, 'outreach_prospect'):
                prospect.linked_lead = existing_by_email
                prospect.stage = 'Converted'
                prospect.save()
                record_outreach_audit(
                    action='prospect_linked_existing_lead',
                    summary=f"Linked prospect to existing CRM Lead #{existing_by_email.id}.",
                    actor=request.user.username,
                    prospect=prospect,
                    lead=existing_by_email,
                )
                return Response(
                    {
                        'created': False,
                        'duplicate': True,
                        'linked_existing': True,
                        'detail': f"Linked to existing CRM Lead ({existing_by_email.id}) matching email.",
                        'lead': CRMLeadSerializer(existing_by_email).data,
                        'prospect': _serialize_prospect(prospect),
                    },
                    status=status.HTTP_200_OK,
                )

            lead = CRMLead.objects.create(
                id=f"lead-{uuid.uuid4().hex[:8]}",
                name=prospect.full_name,
                email=prospect.email_normalized,
                phone=prospect.phone,
                company=prospect.company_name,
                country=prospect.country,
                service=sanitize_text(request.data.get('service') or prospect.service_fit or 'Outreach Inquiry', 255),
                source=f"Outreach ({prospect.source})",
                stage='New',
                priority=prospect.priority,
                owner=prospect.owner,
                converted_by=request.user.username,
                converted_at=timezone.now(),
            )
            record_lead_activity(
                lead=lead,
                action='promoted_from_outreach',
                summary=f"Promoted from Outreach prospect #{prospect.id}.",
                actor=request.user.username,
            )
            prospect.linked_lead = lead
            prospect.stage = 'Converted'
            prospect.save()
            record_outreach_audit(
                action='prospect_promoted_to_lead',
                summary=f"Promoted prospect to new CRM Lead #{lead.id}.",
                actor=request.user.username,
                prospect=prospect,
                lead=lead,
            )
            AuditLog.objects.create(
                action='Outreach Prospect Promoted',
                details=f"Prospect #{prospect.id} promoted to CRM Lead #{lead.id} by {request.user.username}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        return Response(
            {
                'created': True,
                'duplicate': False,
                'detail': 'Prospect promoted to CRM Lead.',
                'lead': CRMLeadSerializer(lead).data,
                'prospect': _serialize_prospect(prospect),
            },
            status=status.HTTP_201_CREATED,
        )


class OutreachProspectCSVImportView(APIView):
    """
    In-memory CSV import supporting:
    1) inspect_only=true -> returns headers, sample rows, auto-detected column mapping
    2) dry_run=true -> validates with custom column_map, reports duplicates/invalid/suppressed/CRM matches
    3) dry_run=false -> creates prospects safely in DB (zero disk writes)
    """

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request):
        upload = request.FILES.get('file')
        if not upload:
            return Response({'detail': 'Please attach a CSV file.'}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size == 0:
            return Response({'detail': 'CSV file is empty.'}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size > MAX_CSV_BYTES:
            return Response({'detail': 'CSV file exceeds 2 MB limit.'}, status=status.HTTP_400_BAD_REQUEST)
        if not str(upload.name or '').lower().endswith('.csv'):
            return Response({'detail': 'Only .csv files are supported.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            text = upload.read().decode('utf-8-sig')
        except UnicodeDecodeError:
            return Response({'detail': 'CSV must be UTF-8 encoded.'}, status=status.HTTP_400_BAD_REQUEST)

        if not text.strip():
            return Response({'detail': 'CSV file has no content.'}, status=status.HTTP_400_BAD_REQUEST)

        reader = csv.DictReader(io.StringIO(text))
        headers = [str(h).strip() for h in (reader.fieldnames or []) if h and str(h).strip()]
        if not headers:
            return Response({'detail': 'CSV file has no header row.'}, status=status.HTTP_400_BAD_REQUEST)

        inspect_only = str(request.data.get('inspect_only', 'false')).strip().lower() in ('true', '1', 'yes')
        if inspect_only:
            samples = []
            for idx, r in enumerate(reader):
                if idx >= 5:
                    break
                samples.append({str(k).strip(): str(v or '').strip() for k, v in r.items() if k})
            return Response({
                'inspect_only': True,
                'headers': headers,
                'target_fields': list(CSV_TARGET_FIELDS),
                'suggested_mapping': _auto_detect_mapping(headers),
                'sample_rows': samples,
            })

        dry_run = str(request.data.get('dry_run', 'false')).strip().lower() in ('true', '1', 'yes')
        source_label = sanitize_text(request.data.get('source') or 'CSV Import', 128)

        custom_map = _auto_detect_mapping(headers)
        raw_map = request.data.get('column_map')
        if raw_map:
            try:
                parsed_map = json.loads(raw_map) if isinstance(raw_map, str) else dict(raw_map)
                if not isinstance(parsed_map, dict):
                    raise ValueError()
                for target, header in parsed_map.items():
                    if target in CSV_TARGET_FIELDS:
                        custom_map[target] = str(header or '').strip()
            except Exception:
                return Response({'detail': 'Invalid column_map JSON.'}, status=status.HTTP_400_BAD_REQUEST)

        if not custom_map.get('email'):
            return Response({'detail': "Please map an 'email' column before importing."}, status=status.HTTP_400_BAD_REQUEST)

        # Parse and validate rows first so we can batch-preload all duplicate/suppression/CRM checks
        # in 5 SQL queries total instead of 6 queries per row (eliminates PERF-001 N+1 timeout risk).
        parsed_rows = []
        seen_in_file = set()
        skipped_duplicate = 0
        skipped_invalid = 0
        row_count = 0

        for row in reader:
            row_count += 1
            if row_count > MAX_CSV_ROWS:
                return Response(
                    {'detail': f'CSV exceeds maximum {MAX_CSV_ROWS} rows per import.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            def _val(target):
                col = custom_map.get(target)
                if not col:
                    return ''
                raw = row.get(col)
                if raw is None:
                    for k, v in row.items():
                        if k and str(k).strip() == col:
                            raw = v
                            break
                return str(raw or '').strip()

            raw_email = _val('email')
            try:
                email_norm = normalize_email(raw_email)
            except DjangoValidationError:
                skipped_invalid += 1
                continue

            if email_norm in seen_in_file:
                skipped_duplicate += 1
                continue
            seen_in_file.add(email_norm)

            raw_tags = _val('tags')
            parsed_rows.append({
                'email_norm': email_norm,
                'first_name': sanitize_text(_val('first_name'), 128),
                'last_name': sanitize_text(_val('last_name'), 128),
                'full_name': sanitize_text(_val('full_name'), 255),
                'company_name': sanitize_text(_val('company_name'), 255),
                'website': sanitize_text(_val('website'), 255),
                'role_title': sanitize_text(_val('role_title'), 160),
                'country': sanitize_text(_val('country'), 128),
                'phone': sanitize_text(_val('phone'), 64),
                'service_fit': sanitize_text(_val('service_fit'), 255),
                'row_source': sanitize_text(_val('source') or source_label, 128),
                'notes': sanitize_text(_val('notes'), 2000),
                'tags': normalize_tags([t.strip() for t in raw_tags.split(',') if t.strip()]) if raw_tags else [],
            })

        all_emails = [item['email_norm'] for item in parsed_rows]
        existing_prospect_emails = set()
        suppressed_emails = set()
        inquiry_by_email = {}
        lead_emails = set()
        client_by_email = {}

        if all_emails:
            existing_prospect_emails = set(
                OutreachProspect.objects.filter(email_normalized__in=all_emails)
                .values_list('email_normalized', flat=True)
            )
            suppressed_emails = set(
                OutreachSuppression.objects.filter(email_normalized__in=all_emails, is_active=True)
                .values_list('email_normalized', flat=True)
            )
            for inq in (
                Inquiry.objects.annotate(_email_l=Lower('email'))
                .filter(_email_l__in=all_emails, is_deleted=False)
                .order_by('created_at')
            ):
                inquiry_by_email[inq._email_l] = inq
            lead_emails = set(
                CRMLead.objects.annotate(_email_l=Lower('email'))
                .filter(_email_l__in=all_emails)
                .values_list('_email_l', flat=True)
            )
            for cli in (
                CRMClient.objects.annotate(_email_l=Lower('email'))
                .filter(_email_l__in=all_emails)
                .order_by('created_at')
            ):
                client_by_email[cli._email_l] = cli

        created = 0
        flagged_suppressed = 0
        matched_crm = 0
        preview = []
        company_cache = {}

        for item in parsed_rows:
            email_norm = item['email_norm']
            if email_norm in existing_prospect_emails:
                skipped_duplicate += 1
                continue

            is_sup = email_norm in suppressed_emails
            matched_inq = inquiry_by_email.get(email_norm)
            matched_cli = client_by_email.get(email_norm)
            has_crm_overlap = bool(matched_inq or matched_cli or email_norm in lead_emails)

            if is_sup:
                flagged_suppressed += 1
            if has_crm_overlap:
                matched_crm += 1

            first_name = item['first_name']
            last_name = item['last_name']
            full_name = item['full_name']
            company_name = item['company_name']
            country = item['country']

            if len(preview) < 15:
                preview.append({
                    'email': email_norm,
                    'full_name': full_name or f"{first_name} {last_name}".strip() or email_norm.split('@')[0],
                    'company_name': company_name,
                    'country': country,
                    'suppressed': is_sup,
                    'crm_overlap': has_crm_overlap,
                })

            if dry_run:
                created += 1
                continue

            website = item['website']
            comp_key = (normalize_company_name(company_name), normalize_domain(website))
            if comp_key in company_cache:
                company_obj = company_cache[comp_key]
            else:
                company_obj = _get_or_create_company(company_name, website=website, country=country, owner=request.user)
                company_cache[comp_key] = company_obj

            OutreachProspect.objects.create(
                email=email_norm,
                first_name=first_name,
                last_name=last_name,
                full_name=full_name,
                role_title=item['role_title'],
                phone=item['phone'],
                country=country,
                company=company_obj,
                company_name=company_obj.name if company_obj else company_name,
                service_fit=item['service_fit'],
                notes=item['notes'],
                tags=item['tags'],
                source=item['row_source'],
                stage='Unsubscribed' if is_sup else 'New Prospect',
                owner=request.user,
                matched_inquiry=matched_inq,
                linked_client=matched_cli,
                created_by=request.user.username,
            )
            created += 1

        if not dry_run and created > 0:
            imp_summary = f"Imported {created} prospect(s) ({skipped_duplicate} dup, {skipped_invalid} invalid, {flagged_suppressed} suppressed) by {request.user.username}."
            record_outreach_audit(
                action='prospects_imported',
                summary=imp_summary,
                actor=request.user.username,
                metadata={
                    'created': created,
                    'skipped_duplicate': skipped_duplicate,
                    'skipped_invalid': skipped_invalid,
                    'flagged_suppressed': flagged_suppressed,
                },
            )
            AuditLog.objects.create(
                action='Outreach Prospects CSV Imported',
                details=imp_summary,
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        return Response({
            'dry_run': dry_run,
            'processed_rows': row_count,
            'created': created,
            'skipped_duplicate': skipped_duplicate,
            'skipped_invalid': skipped_invalid,
            'flagged_suppressed': flagged_suppressed,
            'matched_crm': matched_crm,
            'preview': preview,
        })


class OutreachProspectCSVExportView(APIView):
    """
    Authorized CSV export honoring active filters & tab.
    Neutralizes formula injection (CWE-1236) and NEVER exports CRMPrivateNote or secrets.
    """

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        if not user_has_outreach_capability(request.user, 'prospects_export'):
            return Response(
                {'detail': 'Your role is not authorized to export Outreach prospects.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        suppressed_emails = set(
            OutreachSuppression.objects.filter(is_active=True).values_list('email_normalized', flat=True)
        )
        qs, _ = _apply_prospect_filters(request.query_params, suppressed_emails)
        rows = list(qs[:2000])

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            'ID', 'Full Name', 'Email', 'Company', 'Domain', 'Role', 'Country',
            'Service Fit', 'Source', 'Stage', 'Priority', 'Score', 'Owner',
            'Next Action', 'Suppressed', 'Archived', 'Linked Lead ID', 'Linked Client ID',
        ])
        for p in rows:
            writer.writerow([
                _csv_safe(p.id),
                _csv_safe(p.full_name),
                _csv_safe(p.email_normalized),
                _csv_safe(p.company.name if p.company_id else p.company_name),
                _csv_safe(p.company.domain_normalized if p.company_id else ''),
                _csv_safe(p.role_title),
                _csv_safe(p.country),
                _csv_safe(p.service_fit),
                _csv_safe(p.source),
                _csv_safe(p.stage),
                _csv_safe(p.priority),
                _csv_safe(p.score),
                _csv_safe(p.owner.username if p.owner_id else ''),
                _csv_safe(p.next_action),
                'Yes' if p.email_normalized in suppressed_emails else 'No',
                'Yes' if p.is_archived else 'No',
                _csv_safe(p.linked_lead_id or ''),
                _csv_safe(p.linked_client_id or ''),
            ])

        exp_summary = f"Exported {len(rows)} outreach prospect(s) to CSV by {request.user.username}."
        record_outreach_audit(
            action='prospects_exported',
            summary=exp_summary,
            actor=request.user.username,
            metadata={'row_count': len(rows)},
        )
        AuditLog.objects.create(
            action='Outreach Prospects Exported',
            details=exp_summary,
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        resp = HttpResponse(buf.getvalue(), content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = f'attachment; filename="BrixelLabs_Outreach_Prospects_{timezone.localdate().isoformat()}.csv"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-cache, no-store, must-revalidate'
        return resp


class OutreachSuppressionListView(APIView):
    """Manage persistent Do-Not-Contact / unsubscribe / bounce suppression list."""

    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        q = (request.query_params.get('q') or '').strip()
        qs = OutreachSuppression.objects.all()
        if q:
            qs = qs.filter(Q(email_normalized__icontains=q) | Q(source__icontains=q) | Q(reason__icontains=q))
        rows = list(qs.order_by('-created_at')[:100])
        return Response({
            'count': qs.count(),
            'results': [
                {
                    'id': s.id,
                    'email': s.email_normalized,
                    'reason': s.reason,
                    'source': s.source,
                    'is_active': s.is_active,
                    'notes': s.notes,
                    'created_by': s.created_by,
                    'created_at': s.created_at.isoformat(),
                }
                for s in rows
            ],
        })

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            email_norm = normalize_email(data.get('email'))
        except DjangoValidationError as exc:
            return Response({'detail': exc.messages[0]}, status=status.HTTP_400_BAD_REQUEST)

        reason = sanitize_text(data.get('reason') or 'manual_dnc', 32)
        if reason not in VALID_SUPPRESSION_REASONS:
            return Response({'detail': f"Invalid reason '{reason}'."}, status=status.HTTP_400_BAD_REQUEST)

        sup, was_created = OutreachSuppression.objects.update_or_create(
            email_normalized=email_norm,
            defaults={
                'reason': reason,
                'source': sanitize_text(data.get('source') or 'Admin DNC', 128),
                'notes': sanitize_text(data.get('notes') or '', 500),
                'is_active': True,
                'created_by': request.user.username,
            },
        )
        OutreachProspect.objects.filter(email_normalized=email_norm).exclude(stage='Converted').update(stage='Unsubscribed')
        sup_summary = f"Email '{email_norm}' added to suppression list ({reason}) by {request.user.username}."
        record_outreach_audit(
            action='suppression_added',
            summary=sup_summary,
            actor=request.user.username,
            metadata={'reason': reason, 'created': was_created},
        )
        AuditLog.objects.create(
            action='Outreach Email Suppressed',
            details=sup_summary,
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response(
            {
                'created': was_created,
                'id': sup.id,
                'email': sup.email_normalized,
                'reason': sup.reason,
                'is_active': sup.is_active,
            },
            status=status.HTTP_201_CREATED if was_created else status.HTTP_200_OK,
        )
