"""
Outreach Template Library, Reusable Snippets, and A/B Testing API views.
- Enforces server-side RBAC via HasOutreachSectionAccess (reuses 'sequences' access level).
- AI-written copy defaults to human_reviewed=False until explicit human review action.
- Every template save creates an immutable OutreachTemplateVersion snapshot.
- Preview escapes HTML, expands snippets, validates missing variables, and never invents facts.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess, get_user_crm_profile
from .models import (
    OutreachABAssignment,
    OutreachABTest,
    OutreachProspect,
    OutreachSnippet,
    OutreachTemplate,
    OutreachTemplateVersion,
)
from .outreach_templates_service import (
    SAFE_PERSONALIZATION_VARS,
    TemplateError,
    assign_ab_variant,
    render_safe_preview,
    sanitize_template_html,
    validate_safe_template,
)
from .outreach_utils import record_outreach_audit
from .serializers import sanitize_text


def _serialize_template(t, include_versions=False):
    data = {
        'id': t.id,
        'name': t.name,
        'subject': t.subject,
        'body': t.body,
        'purpose': t.purpose,
        'language': t.language,
        'category': t.category,
        'version': t.version,
        'is_ai_generated': t.is_ai_generated,
        'human_reviewed': t.human_reviewed,
        'reviewed_by': t.reviewed_by,
        'reviewed_at': t.reviewed_at.isoformat() if t.reviewed_at else None,
        'owner_id': t.owner_id,
        'owner_username': t.owner.username if t.owner_id and t.owner else None,
        'is_active': t.is_active,
        'created_by': t.created_by,
        'updated_at': t.updated_at.isoformat(),
    }
    if include_versions:
        data['versions'] = [
            {
                'version': v.version, 'subject': v.subject, 'body': v.body,
                'change_note': v.change_note, 'changed_by': v.changed_by,
                'is_ai_generated': v.is_ai_generated, 'human_reviewed': v.human_reviewed,
                'created_at': v.created_at.isoformat(),
            }
            for v in t.versions.order_by('-version')[:30]
        ]
    return data


def _serialize_ab_test(t):
    counts = OutreachABAssignment.objects.filter(ab_test=t).aggregate(
        total=Count('id'),
        a=Count('id', filter=Q(variant='A')),
        b=Count('id', filter=Q(variant='B')),
    )
    return {
        'id': t.id,
        'name': t.name,
        'template_id': t.template_id,
        'campaign_id': t.campaign_id,
        'status': t.status,
        'variant_a_subject': t.variant_a_subject,
        'variant_a_body': t.variant_a_body,
        'variant_b_subject': t.variant_b_subject,
        'variant_b_body': t.variant_b_body,
        'split_percent_a': t.split_percent_a,
        'split_percent_b': 100 - t.split_percent_a,
        'sample_size': t.sample_size,
        'duration_days': t.duration_days,
        'metric': t.metric,
        'started_at': t.started_at.isoformat() if t.started_at else None,
        'ends_at': t.ends_at.isoformat() if t.ends_at else None,
        'assignments': {'total': counts['total'] or 0, 'A': counts['a'] or 0, 'B': counts['b'] or 0},
        'created_by': t.created_by,
        'created_at': t.created_at.isoformat(),
    }


class OutreachTemplateListView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        qs = OutreachTemplate.objects.select_related('owner')
        category = (request.query_params.get('category') or '').strip()
        lang = (request.query_params.get('language') or '').strip()
        if category and category.lower() != 'all':
            qs = qs.filter(category__iexact=category)
        if lang and lang.lower() != 'all':
            qs = qs.filter(language__iexact=lang)
        return Response({
            'results': [_serialize_template(t) for t in qs],
            'allowed_variables': list(SAFE_PERSONALIZATION_VARS),
            'can_write': bool(get_user_crm_profile(request.user)['outreach_can_write']),
        })

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        name = sanitize_text(data.get('name') or '', 160)
        subject = str(data.get('subject') or '')[:255]
        body = str(data.get('body') or '')
        if not name or not subject.strip() or not body.strip():
            return Response({'detail': 'name, subject, and body are required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_safe_template(subject, body)
        except TemplateError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)

        is_ai = bool(data.get('is_ai_generated', False))
        # AI-written copy ALWAYS requires human review by default
        human_reviewed = False if is_ai else True

        with transaction.atomic():
            t = OutreachTemplate.objects.create(
                name=name,
                subject=sanitize_template_html(subject),
                body=sanitize_template_html(body),
                purpose=sanitize_text(data.get('purpose') or 'First Outreach', 128),
                language=sanitize_text(data.get('language') or 'en', 16).lower(),
                category=sanitize_text(data.get('category') or 'Cold Outreach', 64),
                version=1,
                is_ai_generated=is_ai,
                human_reviewed=human_reviewed,
                reviewed_by='' if is_ai else request.user.username,
                reviewed_at=None if is_ai else timezone.now(),
                owner=request.user,
                created_by=request.user.username,
            )
            OutreachTemplateVersion.objects.create(
                template=t, version=1, subject=t.subject, body=t.body,
                purpose=t.purpose, language=t.language, category=t.category,
                is_ai_generated=is_ai, human_reviewed=human_reviewed,
                change_note='Initial version', changed_by=request.user.username,
            )
        record_outreach_audit('template_created', f"Template '{t.name}' v1 created (ai={is_ai}).", actor=request.user.username)
        return Response({'template': _serialize_template(t, include_versions=True)}, status=status.HTTP_201_CREATED)


class OutreachTemplateDetailView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request, template_id):
        t = OutreachTemplate.objects.select_related('owner').filter(pk=template_id).first()
        if not t:
            return Response({'detail': 'Template not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response({'template': _serialize_template(t, include_versions=True)})

    def patch(self, request, template_id):
        t = OutreachTemplate.objects.filter(pk=template_id).first()
        if not t:
            return Response({'detail': 'Template not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        new_subj = data.get('subject', t.subject)
        new_body = data.get('body', t.body)
        try:
            validate_safe_template(new_subj, new_body)
        except TemplateError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)

        with transaction.atomic():
            if 'name' in data:
                t.name = sanitize_text(data['name'], 160) or t.name
            t.subject = sanitize_template_html(new_subj)[:255]
            t.body = sanitize_template_html(new_body)
            if 'purpose' in data:
                t.purpose = sanitize_text(data['purpose'], 128)
            if 'language' in data:
                t.language = sanitize_text(data['language'], 16).lower()
            if 'category' in data:
                t.category = sanitize_text(data['category'], 64)
            if 'is_ai_generated' in data:
                t.is_ai_generated = bool(data['is_ai_generated'])
            # Any content edit to AI-generated copy resets human_reviewed to False
            if t.is_ai_generated:
                t.human_reviewed = False
                t.reviewed_by = ''
                t.reviewed_at = None
            t.version += 1
            t.save()
            OutreachTemplateVersion.objects.create(
                template=t, version=t.version, subject=t.subject, body=t.body,
                purpose=t.purpose, language=t.language, category=t.category,
                is_ai_generated=t.is_ai_generated, human_reviewed=t.human_reviewed,
                change_note=sanitize_text(data.get('change_note') or 'Updated template', 255),
                changed_by=request.user.username,
            )
        return Response({'template': _serialize_template(t, include_versions=True)})


class OutreachTemplatePreviewView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, template_id):
        t = OutreachTemplate.objects.filter(pk=template_id).first()
        if not t:
            return Response({'detail': 'Template not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        ctx = data.get('context') if isinstance(data.get('context'), dict) else {}
        if data.get('prospect_id'):
            p = OutreachProspect.objects.filter(pk=data['prospect_id']).first()
            if p:
                ctx = {
                    'first_name': p.first_name,
                    'last_name': p.last_name,
                    'full_name': p.full_name,
                    'company_name': p.company_name,
                    'service_area': p.service_fit,
                    'service_fit': p.service_fit,
                    'country': p.country,
                    'role_title': p.role_title,
                    'email': p.email_normalized,
                    **ctx,
                }
        try:
            rendered = render_safe_preview(t.subject, t.body, ctx, escape_values=bool(data.get('escape_values', True)))
        except TemplateError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        rendered['requires_human_review'] = bool(t.is_ai_generated and not t.human_reviewed)
        return Response(rendered)


class OutreachTemplateReviewView(APIView):
    """Explicit human approval for AI-generated template copy."""

    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, template_id):
        t = OutreachTemplate.objects.filter(pk=template_id).first()
        if not t:
            return Response({'detail': 'Template not found.'}, status=status.HTTP_404_NOT_FOUND)
        t.human_reviewed = True
        t.reviewed_by = request.user.username
        t.reviewed_at = timezone.now()
        t.save(update_fields=['human_reviewed', 'reviewed_by', 'reviewed_at', 'updated_at'])
        record_outreach_audit('template_reviewed', f"Template '{t.name}' v{t.version} human-reviewed by {request.user.username}.", actor=request.user.username)
        return Response({'template': _serialize_template(t, include_versions=True)})


class OutreachSnippetListView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        rows = OutreachSnippet.objects.all()
        return Response({
            'results': [
                {'id': s.id, 'key': s.key, 'label': s.label, 'category': s.category, 'body': s.body, 'is_active': s.is_active}
                for s in rows
            ]
        })

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        key = sanitize_text(data.get('key') or '', 64).lower().replace(' ', '_')
        label = sanitize_text(data.get('label') or '', 128)
        body = sanitize_template_html(data.get('body') or '')
        if not key or not label or not body:
            return Response({'detail': 'key, label, and body are required.'}, status=status.HTTP_400_BAD_REQUEST)
        if OutreachSnippet.objects.filter(key=key).exists():
            return Response({'detail': f"Snippet key '{key}' already exists."}, status=status.HTTP_409_CONFLICT)
        s = OutreachSnippet.objects.create(
            key=key, label=label, category=sanitize_text(data.get('category') or 'General', 64),
            body=body, owner=request.user, created_by=request.user.username,
        )
        return Response({'snippet': {'id': s.id, 'key': s.key, 'label': s.label, 'category': s.category, 'body': s.body, 'is_active': s.is_active}}, status=status.HTTP_201_CREATED)


class OutreachABTestListView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        tests = OutreachABTest.objects.all()
        return Response({'results': [_serialize_ab_test(t) for t in tests]})

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        name = sanitize_text(data.get('name') or '', 160)
        va_s = str(data.get('variant_a_subject') or '')
        va_b = str(data.get('variant_a_body') or '')
        vb_s = str(data.get('variant_b_subject') or '')
        vb_b = str(data.get('variant_b_body') or '')
        if not name or not va_s or not va_b or not vb_s or not vb_b:
            return Response({'detail': 'name and both Variant A & B subject/body are required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_safe_template(va_s, va_b)
            validate_safe_template(vb_s, vb_b)
            split_a = int(data.get('split_percent_a', 50))
            if split_a < 1 or split_a > 99:
                raise TemplateError('split_percent_a must be between 1 and 99.')
            sample = max(2, int(data.get('sample_size', 100)))
            dur = max(1, int(data.get('duration_days', 14)))
        except (TemplateError, ValueError, TypeError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        ab_status = data.get('status') if data.get('status') in ('Draft', 'Active') else 'Draft'
        t = OutreachABTest.objects.create(
            name=name,
            status=ab_status,
            variant_a_subject=sanitize_template_html(va_s)[:255],
            variant_a_body=sanitize_template_html(va_b),
            variant_b_subject=sanitize_template_html(vb_s)[:255],
            variant_b_body=sanitize_template_html(vb_b),
            split_percent_a=split_a,
            sample_size=sample,
            duration_days=dur,
            metric=data.get('metric') if data.get('metric') in ('reply_rate', 'positive_reply_rate', 'meeting_rate', 'delivery_rate') else 'reply_rate',
            started_at=now if ab_status == 'Active' else None,
            ends_at=(now + timedelta(days=dur)) if ab_status == 'Active' else None,
            owner=request.user,
            created_by=request.user.username,
        )
        return Response({'ab_test': _serialize_ab_test(t)}, status=status.HTTP_201_CREATED)


class OutreachABTestAssignView(APIView):
    outreach_section = 'sequences'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request, test_id):
        pid = (request.data or {}).get('prospect_id')
        prospect = OutreachProspect.objects.filter(pk=pid).first()
        if not prospect:
            return Response({'detail': 'Prospect not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            asgn, created = assign_ab_variant(test_id, prospect)
        except TemplateError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response({'created': created, 'variant': asgn.variant, 'ab_test_id': asgn.ab_test_id, 'prospect_id': asgn.prospect_id})
