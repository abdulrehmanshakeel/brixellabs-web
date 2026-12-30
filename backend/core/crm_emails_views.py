"""
Outgoing CRM Email API views (inbox-independent sent history + reusable safe templates).
- Supports sending from an authorized Inquiry, Lead, Client, or Proposal.
- Uses ONLY the configured outbound email provider; never fakes sending or delivery.
- Distinguishes queued / accepted / delivered / bounced / failed / not_configured truthfully.
- Strictly enforces per-target RBAC and DRF rate limiting ('crm_email_send').
- Never exposes API keys, passwords, or private internal notes.
"""

import html as html_lib
import uuid
from django.db import transaction
from django.db.models import Count, Q
from django.utils.text import slugify
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_deals_views import record_deal_activity
from .crm_permissions import (
    HasCRMSectionAccess,
    resolve_crm_role,
    user_can_email_target,
)
from .crm_views import _get_client_ip, record_lead_activity
from .email_templates import (
    SAFE_EMAIL_VARIABLES,
    STARTER_EMAIL_TEMPLATES,
    VARIABLE_DESCRIPTIONS,
    build_safe_context,
    extract_template_variables,
    render_safe_template,
)
from .emails import get_email_integration_status, send_crm_email
from .models import (
    AuditLog,
    CRMClient,
    CRMEmailLog,
    CRMEmailTemplate,
    CRMLead,
    CRMProposal,
    Inquiry,
)
from .serializers import (
    CRMEmailComposeInputSerializer,
    CRMEmailLogSerializer,
    CRMEmailTemplateSerializer,
)


def _resolve_target(target_type, target_id):
    """Returns dict with model instance, link kwargs, default recipient, and context objects."""
    if target_type == 'inquiry':
        obj = Inquiry.objects.filter(pk=target_id, is_deleted=False).first()
        if not obj:
            return None
        return {
            'obj': obj,
            'links': {'inquiry': obj},
            'ctx_kwargs': {'inquiry': obj},
            'recipient_email': (obj.email or '').strip().lower(),
            'recipient_name': html_lib.unescape(str(obj.name or '')).strip(),
        }
    if target_type == 'lead':
        obj = CRMLead.objects.select_related('source_inquiry').filter(pk=target_id).first()
        if not obj:
            return None
        return {
            'obj': obj,
            'links': {'lead': obj},
            'ctx_kwargs': {'lead': obj, 'inquiry': obj.source_inquiry},
            'recipient_email': (obj.email or '').strip().lower(),
            'recipient_name': html_lib.unescape(str(obj.name or '')).strip(),
        }
    if target_type == 'client':
        obj = CRMClient.objects.select_related('source_lead', 'source_lead__source_inquiry').filter(pk=target_id).first()
        if not obj:
            return None
        return {
            'obj': obj,
            'links': {'client': obj},
            'ctx_kwargs': {'client': obj},
            'recipient_email': (obj.email or '').strip().lower(),
            'recipient_name': html_lib.unescape(str(obj.contact_name or obj.company_name or '')).strip(),
        }
    if target_type == 'proposal':
        obj = CRMProposal.objects.select_related(
            'deal', 'deal__client', 'deal__lead'
        ).filter(pk=target_id).first()
        if not obj:
            return None
        return {
            'obj': obj,
            'links': {
                'proposal': obj,
                'client': obj.deal.client if obj.deal else None,
                'lead': obj.deal.lead if obj.deal else None,
            },
            'ctx_kwargs': {'proposal': obj},
            'recipient_email': (obj.recipient_email or '').strip().lower(),
            'recipient_name': html_lib.unescape(str(obj.recipient_name or '')).strip(),
        }
    return None


class CRMEmailStatusView(APIView):
    """Truthful outbound email provider status & allowlisted variable metadata (zero secrets)."""

    crm_section = 'emails'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        from django.conf import settings
        role = resolve_crm_role(request.user)
        throttle_rate = (
            getattr(settings, 'REST_FRAMEWORK', {})
            .get('DEFAULT_THROTTLE_RATES', {})
            .get('crm_email_send', '20/hour')
        )
        return Response({
            'email_status': get_email_integration_status(),
            'safe_variables': [
                {'key': key, 'description': VARIABLE_DESCRIPTIONS[key]}
                for key in SAFE_EMAIL_VARIABLES
            ],
            'allowed_targets': (
                ['inquiry', 'lead', 'client', 'proposal']
                if role in ('admin', 'sales')
                else ['client']
            ),
            'rate_limit': f"{throttle_rate} per user (env: CRM_EMAIL_SEND_THROTTLE)",
        })


class CRMEmailTemplateListView(APIView):
    """List reusable outbound email templates and create new ones (Admin/Sales)."""

    crm_section = 'emails'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        qs = CRMEmailTemplate.objects.all()
        category = (request.query_params.get('category') or '').strip()
        if category and category.lower() != 'all':
            qs = qs.filter(category__iexact=category)
        active_only = (request.query_params.get('active') or '').strip().lower()
        if active_only == 'true':
            qs = qs.filter(is_active=True)
        return Response(CRMEmailTemplateSerializer(qs, many=True).data)

    def post(self, request):
        role = resolve_crm_role(request.user)
        if role not in ('admin', 'sales'):
            return Response(
                {'detail': 'Only CRM Admin and Sales roles may create email templates.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        payload = request.data.dict() if hasattr(request.data, 'dict') else dict(request.data)
        if not payload.get('slug') and payload.get('name'):
            payload['slug'] = slugify(str(payload['name']))[:64] or f"tpl-{uuid.uuid4().hex[:6]}"
        serializer = CRMEmailTemplateSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        template = serializer.save(
            id=f"etpl-{uuid.uuid4().hex[:8]}",
            created_by=request.user.username,
        )
        AuditLog.objects.create(
            action='CRM Email Template Created',
            details=f"Template #{template.id} ({template.slug}) created.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response(CRMEmailTemplateSerializer(template).data, status=status.HTTP_201_CREATED)


class CRMEmailTemplateDetailView(APIView):
    """Inspect, edit, or delete reusable outbound email templates."""

    crm_section = 'emails'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, template_id):
        tpl = CRMEmailTemplate.objects.filter(pk=template_id).first()
        if not tpl:
            return Response({'detail': 'Email template not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMEmailTemplateSerializer(tpl).data)

    def patch(self, request, template_id):
        if resolve_crm_role(request.user) not in ('admin', 'sales'):
            return Response(
                {'detail': 'Only CRM Admin and Sales roles may modify email templates.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        tpl = CRMEmailTemplate.objects.filter(pk=template_id).first()
        if not tpl:
            return Response({'detail': 'Email template not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = CRMEmailTemplateSerializer(tpl, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        tpl = serializer.save()
        AuditLog.objects.create(
            action='CRM Email Template Updated',
            details=f"Template #{tpl.id} ({tpl.slug}) updated.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response(CRMEmailTemplateSerializer(tpl).data)

    def delete(self, request, template_id):
        if resolve_crm_role(request.user) not in ('admin', 'sales'):
            return Response(
                {'detail': 'Only CRM Admin and Sales roles may delete email templates.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        tpl = CRMEmailTemplate.objects.filter(pk=template_id).first()
        if not tpl:
            return Response({'detail': 'Email template not found.'}, status=status.HTTP_404_NOT_FOUND)
        slug = tpl.slug
        tpl.delete()
        AuditLog.objects.create(
            action='CRM Email Template Deleted',
            details=f"Template #{template_id} ({slug}) deleted.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({'detail': 'Template deleted.'}, status=status.HTTP_200_OK)


class CRMEmailTemplateSeedView(APIView):
    """Non-destructively loads default starter email templates via get_or_create."""

    crm_section = 'emails'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request):
        if resolve_crm_role(request.user) not in ('admin', 'sales'):
            return Response(
                {'detail': 'Only CRM Admin and Sales roles may seed email templates.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        created_count = 0
        for spec in STARTER_EMAIL_TEMPLATES:
            _, created = CRMEmailTemplate.objects.get_or_create(
                slug=spec['slug'],
                defaults={
                    'id': f"etpl-{uuid.uuid4().hex[:8]}",
                    'name': spec['name'],
                    'category': spec['category'],
                    'subject_template': spec['subject_template'],
                    'body_template': spec['body_template'],
                    'allowed_variables': extract_template_variables(
                        f"{spec['subject_template']}\n{spec['body_template']}"
                    ),
                    'is_active': True,
                    'created_by': request.user.username,
                },
            )
            if created:
                created_count += 1
        return Response({
            'created_count': created_count,
            'templates': CRMEmailTemplateSerializer(CRMEmailTemplate.objects.all(), many=True).data,
        })


class CRMEmailPreviewView(APIView):
    """Safely renders a preview of subject/body for a target CRM record without sending."""

    crm_section = 'emails'
    permission_classes = [HasCRMSectionAccess]

    def post(self, request):
        ser = CRMEmailComposeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        target_type = data['target_type']
        if not user_can_email_target(request.user, target_type):
            return Response(
                {'detail': f"You do not have permission to preview emails for '{target_type}' records."},
                status=status.HTTP_403_FORBIDDEN,
            )

        target = _resolve_target(target_type, data['target_id'])
        if not target:
            return Response({'detail': f"{target_type.capitalize()} record not found."}, status=status.HTTP_404_NOT_FOUND)

        template = None
        if data.get('template_id'):
            template = CRMEmailTemplate.objects.filter(pk=data['template_id']).first()
            if not template:
                return Response({'detail': 'Email template not found.'}, status=status.HTTP_404_NOT_FOUND)

        subj_src = data.get('subject') or (template.subject_template if template else '')
        body_src = data.get('body') or (template.body_template if template else '')

        ctx = build_safe_context(
            sender_user=request.user,
            overrides=data.get('variables') or {},
            **target['ctx_kwargs'],
        )
        rendered = render_safe_template(subj_src, body_src, ctx)
        recipient_email = data.get('recipient_email') or target['recipient_email']

        return Response({
            'recipient_email': recipient_email,
            'recipient_name': target['recipient_name'],
            'context': ctx,
            **rendered,
            'can_send': (
                bool(recipient_email)
                and '@' in recipient_email
                and not rendered['missing_variables']
                and not rendered['unknown_variables']
                and not rendered['syntax_errors']
                and bool(rendered['subject'])
                and bool(rendered['body'])
            ),
        })


class CRMEmailSendView(APIView):
    """
    Sends an outgoing email from an authorized CRM record using ONLY the configured provider.
    Rate-limited via DRF 'crm_email_send' scope. Never claims 'delivered' from SMTP/API accept.
    """

    crm_section = 'emails'
    permission_classes = [HasCRMSectionAccess]
    throttle_scope = 'crm_email_send'

    def post(self, request):
        ser = CRMEmailComposeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        target_type = data['target_type']
        if not user_can_email_target(request.user, target_type):
            return Response(
                {'detail': f"You do not have permission to send emails for '{target_type}' records."},
                status=status.HTTP_403_FORBIDDEN,
            )

        target = _resolve_target(target_type, data['target_id'])
        if not target:
            return Response({'detail': f"{target_type.capitalize()} record not found."}, status=status.HTTP_404_NOT_FOUND)

        template = None
        if data.get('template_id'):
            template = CRMEmailTemplate.objects.filter(pk=data['template_id'], is_active=True).first()
            if not template:
                return Response({'detail': 'Active email template not found.'}, status=status.HTTP_404_NOT_FOUND)

        subj_src = data.get('subject') or (template.subject_template if template else '')
        body_src = data.get('body') or (template.body_template if template else '')

        ctx = build_safe_context(
            sender_user=request.user,
            overrides=data.get('variables') or {},
            **target['ctx_kwargs'],
        )
        rendered = render_safe_template(subj_src, body_src, ctx)

        if rendered['syntax_errors']:
            return Response({'detail': rendered['syntax_errors'][0], 'syntax_errors': rendered['syntax_errors']}, status=status.HTTP_400_BAD_REQUEST)
        if rendered['unknown_variables']:
            return Response(
                {
                    'detail': f"Disallowed or unknown variable(s): {', '.join(rendered['unknown_variables'])}.",
                    'unknown_variables': rendered['unknown_variables'],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if rendered['missing_variables']:
            return Response(
                {
                    'detail': f"Missing value(s) for template variable(s): {', '.join(rendered['missing_variables'])}.",
                    'missing_variables': rendered['missing_variables'],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(rendered['subject']) < 2:
            return Response({'detail': 'Email subject must be at least 2 characters.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(rendered['body']) < 5:
            return Response({'detail': 'Email body must be at least 5 characters.'}, status=status.HTTP_400_BAD_REQUEST)

        recipient_email = (data.get('recipient_email') or target['recipient_email']).strip().lower()
        if not recipient_email or '@' not in recipient_email or '\r' in recipient_email or '\n' in recipient_email:
            return Response({'detail': 'A valid recipient email address is required.'}, status=status.HTTP_400_BAD_REQUEST)

        email_status = get_email_integration_status()
        if not email_status['configured']:
            log_entry = CRMEmailLog.objects.create(
                id=f"eml-{uuid.uuid4().hex[:8]}",
                template=template,
                recipient_email=recipient_email,
                recipient_name=target['recipient_name'],
                sender_email='',
                sent_by_user=request.user,
                sent_by_username=request.user.username,
                subject=rendered['subject'],
                body_text=rendered['body'],
                provider='none',
                delivery_status='not_configured',
                status_evidence=email_status['reason'][:255],
                error_message=email_status['reason'],
                **target['links'],
            )
            return Response(
                {
                    'detail': email_status['reason'],
                    'configured': False,
                    'email_log': CRMEmailLogSerializer(log_entry).data,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        dispatch = send_crm_email(
            recipient_email=recipient_email,
            recipient_name=target['recipient_name'],
            subject=rendered['subject'],
            body_text=rendered['body'],
        )

        with transaction.atomic():
            log_entry = CRMEmailLog.objects.create(
                id=f"eml-{uuid.uuid4().hex[:8]}",
                template=template,
                recipient_email=recipient_email,
                recipient_name=target['recipient_name'],
                sender_email=dispatch.get('sender', ''),
                sent_by_user=request.user,
                sent_by_username=request.user.username,
                subject=rendered['subject'],
                body_text=rendered['body'],
                provider=dispatch.get('provider', 'none'),
                provider_message_id=dispatch.get('provider_message_id', '')[:255],
                delivery_status=dispatch.get('status', 'failed'),
                status_evidence=dispatch.get('status_evidence', '')[:255],
                error_message=dispatch.get('error_message', ''),
                **target['links'],
            )

            if target_type == 'lead':
                record_lead_activity(
                    target['obj'],
                    'Email Accepted' if dispatch['accepted'] else 'Email Failed',
                    f"Outbound email '{rendered['subject']}' -> {recipient_email} ({dispatch['status']} via {dispatch['provider']}).",
                    request.user.username,
                )
            elif target_type == 'proposal' and target['obj'].deal:
                record_deal_activity(
                    target['obj'].deal,
                    'Email Accepted' if dispatch['accepted'] else 'Email Failed',
                    f"Proposal email '{rendered['subject']}' -> {recipient_email} ({dispatch['status']} via {dispatch['provider']}).",
                    request.user.username,
                )

            AuditLog.objects.create(
                action='CRM Outbound Email Accepted' if dispatch['accepted'] else 'CRM Outbound Email Failed',
                details=f"Email #{log_entry.id} ({target_type}:{data['target_id']}) status={log_entry.delivery_status} provider={log_entry.provider}.",
                user=request.user.username,
                ip_address=_get_client_ip(request),
            )

        if not dispatch['accepted']:
            from .notifications_service import create_notification_safe
            create_notification_safe(
                recipient=request.user,
                event_type='automation_failure',
                title=f"Outbound email failed: {rendered['subject'][:80]}",
                message=dispatch.get('error_message') or 'Email provider failed to accept message.',
                severity='error',
                related_type='email',
                related_id=log_entry.id,
                link_path='/admin/crm/emails',
                dedupe_key=f"email_fail:{log_entry.id}",
            )
            return Response(
                {
                    'detail': dispatch.get('error_message') or 'Email provider failed to accept message.',
                    'email_log': CRMEmailLogSerializer(log_entry).data,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(CRMEmailLogSerializer(log_entry).data, status=status.HTTP_201_CREATED)


def _scope_history_queryset(user):
    qs = CRMEmailLog.objects.select_related('inquiry', 'lead', 'client', 'proposal', 'template')
    role = resolve_crm_role(user)
    if role == 'delivery':
        # Delivery role ONLY sees client-linked emails and NEVER proposal emails
        return qs.filter(client__isnull=False, proposal__isnull=True)
    return qs


class CRMEmailLogListView(APIView):
    """Inbox-independent sent email history, strictly scoped by CRM role."""

    crm_section = 'emails'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request):
        base_qs = _scope_history_queryset(request.user)
        qs = base_qs
        params = request.query_params

        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(subject__icontains=search)
                | Q(recipient_email__icontains=search)
                | Q(recipient_name__icontains=search)
                | Q(sent_by_username__icontains=search)
                | Q(provider_message_id__icontains=search)
            )

        status_filter = (params.get('status') or '').strip().lower()
        if status_filter and status_filter != 'all':
            qs = qs.filter(delivery_status=status_filter)

        target_type = (params.get('target_type') or '').strip().lower()
        if target_type == 'inquiry':
            qs = qs.filter(inquiry__isnull=False)
        elif target_type == 'lead':
            qs = qs.filter(lead__isnull=False)
        elif target_type == 'client':
            qs = qs.filter(client__isnull=False)
        elif target_type == 'proposal':
            qs = qs.filter(proposal__isnull=False)

        target_id = (params.get('target_id') or '').strip()
        if target_id:
            qs = qs.filter(
                Q(inquiry_id=target_id)
                | Q(lead_id=target_id)
                | Q(client_id=target_id)
                | Q(proposal_id=target_id)
            )

        grouped = {
            row['delivery_status']: row['count']
            for row in base_qs.values('delivery_status').annotate(count=Count('id'))
        }
        summary = {
            'total': sum(grouped.values()),
            'queued': grouped.get('queued', 0),
            'accepted': grouped.get('accepted', 0),
            'delivered': grouped.get('delivered', 0),
            'bounced': grouped.get('bounced', 0),
            'failed': grouped.get('failed', 0),
            'not_configured': grouped.get('not_configured', 0),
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
        items = qs.order_by('-created_at')[offset:offset + page_size]

        return Response({
            'count': total_count,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'summary': summary,
            'email_status': get_email_integration_status(),
            'results': CRMEmailLogSerializer(items, many=True).data,
        })


class CRMEmailLogDetailView(APIView):
    crm_section = 'emails'
    permission_classes = [HasCRMSectionAccess]

    def get(self, request, log_id):
        entry = _scope_history_queryset(request.user).filter(pk=log_id).first()
        if not entry:
            return Response({'detail': 'Email log entry not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CRMEmailLogSerializer(entry).data)
