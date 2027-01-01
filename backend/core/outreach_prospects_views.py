"""
Outreach Phase 2 API views:
- OutreachProspects & OutreachCompany CRUD (linked to existing CRMLead, CRMClient, Inquiry)
- In-memory CSV Import (size-capped, formula-safe, duplicate + CRM + suppression cross-check)
- Persistent OutreachSuppression list management (Do-Not-Contact / unsubscribe / bounce)
- Promote Prospect -> existing CRMLead (OneToOneField, PostgreSQL-safe select_for_update)
- Strict server-side RBAC via HasOutreachSectionAccess & zero secret exposure.
"""

import csv
import io
import uuid

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, resolve_crm_role
from .crm_views import _get_client_ip, record_lead_activity
from .models import (
    AuditLog,
    CRMClient,
    CRMLead,
    Inquiry,
    OutreachCompany,
    OutreachConsentRecord,
    OutreachProspect,
    OutreachSuppression,
)
from .outreach_utils import (
    find_duplicate_prospects,
    is_email_suppressed,
    normalize_domain,
    normalize_email,
    normalize_tags,
    record_outreach_audit,
)
from .serializers import CRMLeadSerializer, sanitize_text

MAX_CSV_BYTES = 2 * 1024 * 1024  # 2 MB hard cap (in-memory only — no disk write)
MAX_CSV_ROWS = 500
VALID_STAGES = {c[0] for c in OutreachProspect.STAGE_CHOICES}
VALID_PRIORITIES = {c[0] for c in OutreachProspect.PRIORITY_CHOICES}
VALID_SUPPRESSION_REASONS = {c[0] for c in OutreachSuppression.REASON_CHOICES}

ALLOWED_SORTS = {
    'created_at': 'created_at',
    '-created_at': '-created_at',
    'updated_at': 'updated_at',
    '-updated_at': '-updated_at',
    'full_name': 'full_name',
    '-full_name': '-full_name',
    'stage': 'stage',
    '-stage': '-stage',
    'priority': 'priority',
    '-priority': '-priority',
}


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
        'source': p.source,
        'stage': p.stage,
        'priority': p.priority,
        'tags': p.tags or [],
        'next_action': p.next_action,
        'next_action_at': p.next_action_at.isoformat() if p.next_action_at else None,
        'owner_id': p.owner_id,
        'owner_username': p.owner.username if p.owner_id else None,
        'linked_lead_id': p.linked_lead_id,
        'linked_client_id': p.linked_client_id,
        'matched_inquiry_id': p.matched_inquiry_id,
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
        existing = OutreachCompany.objects.filter(name_normalized=clean_name.lower()).first()
        if existing:
            return existing
    return OutreachCompany.objects.create(
        name=clean_name or norm_dom,
        website=sanitize_text(website, 255),
        country=sanitize_text(country, 128),
        owner=owner,
    )


def _prospect_summary():
    grouped = {
        row['stage']: row['count']
        for row in OutreachProspect.objects.values('stage').annotate(count=Count('id'))
    }
    return {
        'total': sum(grouped.values()),
        'new': grouped.get('New', 0),
        'contacted': grouped.get('Contacted', 0),
        'replied': grouped.get('Replied', 0),
        'qualified': grouped.get('Qualified', 0),
        'converted': grouped.get('Converted', 0),
        'suppressed': OutreachSuppression.objects.filter(is_active=True).count(),
        'by_stage': grouped,
    }


class OutreachProspectOwnersView(APIView):
    """Lists active staff users eligible as prospect owners."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        users = User.objects.filter(is_active=True, is_staff=True).order_by('username')
        return Response([
            {'id': u.id, 'username': u.username, 'email': u.email}
            for u in users
        ])


class OutreachProspectListView(APIView):
    """List, search, filter, sort, paginate, and create OutreachProspects."""

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        p = request.query_params
        qs = OutreachProspect.objects.select_related('company', 'owner').all()

        search = (p.get('q') or p.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(full_name__icontains=search)
                | Q(email_normalized__icontains=search)
                | Q(company_name__icontains=search)
                | Q(company__name__icontains=search)
                | Q(company__domain_normalized__icontains=search)
                | Q(role_title__icontains=search)
                | Q(source__icontains=search)
            )

        stage = (p.get('stage') or '').strip()
        if stage and stage.lower() != 'all':
            qs = qs.filter(stage__iexact=stage)

        priority = (p.get('priority') or '').strip()
        if priority and priority.lower() != 'all':
            qs = qs.filter(priority__iexact=priority)

        owner_id = (p.get('owner') or '').strip()
        if owner_id == 'unassigned':
            qs = qs.filter(owner__isnull=True)
        elif owner_id.isdigit():
            qs = qs.filter(owner_id=int(owner_id))

        sup_filter = (p.get('suppressed') or '').strip().lower()
        suppressed_emails = set(
            OutreachSuppression.objects.filter(is_active=True).values_list('email_normalized', flat=True)
        )
        if sup_filter == 'true':
            qs = qs.filter(email_normalized__in=suppressed_emails)
        elif sup_filter == 'false':
            qs = qs.exclude(email_normalized__in=suppressed_emails)

        sort_key = (p.get('sort') or '-created_at').strip()
        qs = qs.order_by(ALLOWED_SORTS.get(sort_key, '-created_at'))

        try:
            page = max(1, int(p.get('page') or 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(100, max(1, int(p.get('page_size') or 20)))
        except (TypeError, ValueError):
            page_size = 20

        total = qs.count()
        total_pages = max(1, (total + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        start = (page - 1) * page_size
        rows = list(qs[start:start + page_size])

        return Response({
            'count': total,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'summary': _prospect_summary(),
            'results': [_serialize_prospect(r, suppressed_emails) for r in rows],
        })

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            email_norm = normalize_email(data.get('email'))
        except DjangoValidationError as exc:
            return Response({'detail': exc.messages[0]}, status=status.HTTP_400_BAD_REQUEST)

        stage = sanitize_text(data.get('stage') or 'New', 32)
        if stage not in VALID_STAGES:
            return Response({'detail': f"Invalid stage '{stage}'."}, status=status.HTTP_400_BAD_REQUEST)

        priority = sanitize_text(data.get('priority') or 'Medium', 16)
        if priority not in VALID_PRIORITIES:
            return Response({'detail': f"Invalid priority '{priority}'."}, status=status.HTTP_400_BAD_REQUEST)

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
                    source=sanitize_text(data.get('source') or 'Manual Entry', 128),
                    stage='Unsubscribed' if dup['suppressed'] else stage,
                    priority=priority,
                    tags=tags,
                    next_action=sanitize_text(data.get('next_action') or '', 255),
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
    """Retrieve, update, or delete (admin only) a single OutreachProspect."""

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

        audit = [
            {
                'id': a.id,
                'action': a.action,
                'summary': a.summary,
                'actor': a.actor,
                'created_at': a.created_at.isoformat(),
            }
            for a in prospect.audit_events.order_by('-created_at')[:25]
        ]
        data = _serialize_prospect(prospect)
        data['audit_events'] = audit
        return Response(data)

    def patch(self, request, prospect_id):
        prospect = OutreachProspect.objects.select_related('company', 'owner').filter(pk=prospect_id).first()
        if not prospect:
            return Response({'detail': 'Outreach prospect not found.'}, status=status.HTTP_404_NOT_FOUND)

        data = request.data if isinstance(request.data, dict) else {}
        if 'stage' in data:
            st = sanitize_text(data['stage'], 32)
            if st not in VALID_STAGES:
                return Response({'detail': f"Invalid stage '{st}'."}, status=status.HTTP_400_BAD_REQUEST)
            prospect.stage = st

        if 'priority' in data:
            pr = sanitize_text(data['priority'], 16)
            if pr not in VALID_PRIORITIES:
                return Response({'detail': f"Invalid priority '{pr}'."}, status=status.HTTP_400_BAD_REQUEST)
            prospect.priority = pr

        for field, max_len in (
            ('first_name', 128),
            ('last_name', 128),
            ('full_name', 255),
            ('role_title', 160),
            ('phone', 64),
            ('country', 128),
            ('linkedin_url', 255),
            ('company_name', 255),
            ('source', 128),
            ('next_action', 255),
        ):
            if field in data:
                setattr(prospect, field, sanitize_text(data[field] or '', max_len))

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

        record_outreach_audit(
            action='prospect_updated',
            summary=f"Updated prospect '{prospect.full_name}' (stage={prospect.stage}, priority={prospect.priority}).",
            actor=request.user.username,
            prospect=prospect,
            lead=prospect.linked_lead,
            client=prospect.linked_client,
        )
        return Response(_serialize_prospect(prospect))

    def delete(self, request, prospect_id):
        if resolve_crm_role(request.user) != 'admin':
            return Response({'detail': 'Only CRM Admin can delete outreach prospects.'}, status=status.HTTP_403_FORBIDDEN)
        prospect = OutreachProspect.objects.filter(pk=prospect_id).first()
        if not prospect:
            return Response({'detail': 'Outreach prospect not found.'}, status=status.HTTP_404_NOT_FOUND)
        if prospect.linked_lead_id:
            return Response(
                {'detail': 'Cannot delete a prospect already linked to a CRM Lead.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        pid, email = prospect.id, prospect.email_normalized
        prospect.delete()
        AuditLog.objects.create(
            action='Outreach Prospect Deleted',
            details=f"Prospect #{pid} ({email}) deleted by {request.user.username}.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class OutreachProspectPromoteToLeadView(APIView):
    """
    Promotes an OutreachProspect to an existing CRMLead via OneToOneField.
    PostgreSQL-safe: select_for_update() has NO nullable select_related().
    Never creates duplicate CRMLeads on repeated clicks.
    """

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
                service=sanitize_text(request.data.get('service') or 'Outreach Inquiry', 255),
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
    In-memory CSV prospect import (no disk writes — Vercel serverless safe).
    Neutralizes formula prefixes, deduplicates emails, cross-checks suppression
    and existing CRM records, and supports dry_run preview mode.
    """

    outreach_section = 'prospects'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request):
        upload = request.FILES.get('file')
        if not upload:
            return Response({'detail': 'Please attach a CSV file.'}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size > MAX_CSV_BYTES:
            return Response({'detail': 'CSV file exceeds 2 MB limit.'}, status=status.HTTP_400_BAD_REQUEST)
        if not str(upload.name or '').lower().endswith('.csv'):
            return Response({'detail': 'Only .csv files are supported.'}, status=status.HTTP_400_BAD_REQUEST)

        dry_run = str(request.data.get('dry_run', 'false')).strip().lower() in ('true', '1', 'yes')
        source_label = sanitize_text(request.data.get('source') or 'CSV Import', 128)

        try:
            text = upload.read().decode('utf-8-sig')
        except UnicodeDecodeError:
            return Response({'detail': 'CSV must be UTF-8 encoded.'}, status=status.HTTP_400_BAD_REQUEST)

        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            return Response({'detail': 'CSV file has no header row.'}, status=status.HTTP_400_BAD_REQUEST)

        field_map = {str(h).strip().lower(): h for h in reader.fieldnames if h}
        if 'email' not in field_map:
            return Response({'detail': "CSV must contain an 'email' column."}, status=status.HTTP_400_BAD_REQUEST)

        created = 0
        skipped_duplicate = 0
        skipped_invalid = 0
        flagged_suppressed = 0
        matched_crm = 0
        seen_in_file = set()
        preview = []
        row_count = 0

        for row in reader:
            row_count += 1
            if row_count > MAX_CSV_ROWS:
                return Response(
                    {'detail': f'CSV exceeds maximum {MAX_CSV_ROWS} rows per import.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            def _col(*names):
                for n in names:
                    key = field_map.get(n)
                    if key:
                        return str(row.get(key) or '').strip()
                return ''

            raw_email = _col('email')
            try:
                email_norm = normalize_email(raw_email)
            except DjangoValidationError:
                skipped_invalid += 1
                continue

            if email_norm in seen_in_file:
                skipped_duplicate += 1
                continue
            seen_in_file.add(email_norm)

            first_name = sanitize_text(_col('first_name', 'firstname'), 128)
            last_name = sanitize_text(_col('last_name', 'lastname'), 128)
            full_name = sanitize_text(_col('full_name', 'name'), 255)
            company_name = sanitize_text(_col('company', 'company_name', 'organization'), 255)
            website = sanitize_text(_col('website', 'domain'), 255)
            role_title = sanitize_text(_col('role', 'title', 'role_title', 'position'), 160)
            country = sanitize_text(_col('country', 'location'), 128)
            phone = sanitize_text(_col('phone', 'whatsapp'), 64)

            dup = find_duplicate_prospects(email=email_norm, domain=website, company_name=company_name)
            if dup['exact_prospect'] is not None:
                skipped_duplicate += 1
                continue

            if dup['suppressed']:
                flagged_suppressed += 1
            if dup['existing_inquiries'] or dup['existing_leads'] or dup['existing_clients']:
                matched_crm += 1

            if len(preview) < 15:
                preview.append({
                    'email': email_norm,
                    'full_name': full_name or f"{first_name} {last_name}".strip() or email_norm.split('@')[0],
                    'company_name': company_name,
                    'suppressed': dup['suppressed'],
                    'crm_overlap': bool(dup['existing_inquiries'] or dup['existing_leads'] or dup['existing_clients']),
                })

            if dry_run:
                created += 1
                continue

            company_obj = _get_or_create_company(company_name, website=website, country=country, owner=request.user)
            OutreachProspect.objects.create(
                email=email_norm,
                first_name=first_name,
                last_name=last_name,
                full_name=full_name,
                role_title=role_title,
                phone=phone,
                country=country,
                company=company_obj,
                company_name=company_obj.name if company_obj else company_name,
                source=source_label,
                stage='Unsubscribed' if dup['suppressed'] else 'New',
                owner=request.user,
                matched_inquiry=dup['existing_inquiries'][0] if dup['existing_inquiries'] else None,
                linked_client=dup['existing_clients'][0] if dup['existing_clients'] else None,
                created_by=request.user.username,
            )
            created += 1

        if not dry_run and created > 0:
            AuditLog.objects.create(
                action='Outreach Prospects CSV Imported',
                details=f"Imported {created} prospect(s) ({skipped_duplicate} duplicate, {skipped_invalid} invalid, {flagged_suppressed} suppressed) by {request.user.username}.",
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
        # Keep any matching prospect stage truthful
        OutreachProspect.objects.filter(email_normalized=email_norm).exclude(stage='Converted').update(stage='Unsubscribed')
        AuditLog.objects.create(
            action='Outreach Email Suppressed',
            details=f"Email '{email_norm}' added to suppression list ({reason}) by {request.user.username}.",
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

