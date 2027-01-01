import html
import re
import uuid
from rest_framework import serializers
from .models import (
    Inquiry, InquiryReply, CRMLead, CRMLeadActivity, CRMClient, CRMPrivateNote,
    CRMDeal, CRMDealActivity, CRMProposal, CRMProposalVersion,
    CRMEmailTemplate, CRMEmailLog, CRMTask, CRMNotification,
    CRMProject, CRMProjectActivity, CRMProjectFile,
    CRMInvoice, CRMPayment, CRMInvoiceActivity,
    Service, PortfolioItem, TeamMember, SiteSetting,
    AuditLog, NewsletterSubscriber, CrashReport, AppVersion
)
from .phone_utils import build_whatsapp_url, normalize_phone_digits

EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$')


def sanitize_text(value: str, max_length: int = 500) -> str:
    """Strip, escape HTML entities, and truncate excessive input strings."""
    if not value:
        return ''
    cleaned = html.escape(str(value).strip())
    # Remove null bytes or control characters
    cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', cleaned)
    return cleaned[:max_length]


class InquiryReplySerializer(serializers.ModelSerializer):
    class Meta:
        model = InquiryReply
        fields = (
            'id', 'inquiry', 'recipient_email', 'subject', 'body',
            'sent_by', 'provider', 'status', 'error_message', 'created_at',
        )
        read_only_fields = fields


class CRMLeadActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = CRMLeadActivity
        fields = (
            'id', 'lead', 'action', 'field_name', 'old_value',
            'new_value', 'summary', 'actor', 'created_at',
        )
        read_only_fields = fields


class CRMLeadSerializer(serializers.ModelSerializer):
    source_inquiry_id = serializers.CharField(source='source_inquiry.id', read_only=True, default=None)
    source_inquiry_status = serializers.CharField(source='source_inquiry.status', read_only=True, default=None)
    owner_username = serializers.CharField(source='owner.username', read_only=True, default=None)
    whatsapp_url = serializers.SerializerMethodField()
    activity_count = serializers.SerializerMethodField()
    converted_client_id = serializers.SerializerMethodField()
    converted_client_company = serializers.SerializerMethodField()

    class Meta:
        model = CRMLead
        fields = (
            'id', 'source_inquiry', 'source_inquiry_id', 'source_inquiry_status',
            'name', 'email', 'phone', 'company', 'country', 'service', 'budget',
            'estimated_budget', 'project_brief', 'source', 'stage', 'priority',
            'owner', 'owner_username', 'next_follow_up_date', 'lost_reason',
            'linked_deal_ref', 'linked_proposal_ref', 'notes',
            'converted_by', 'converted_at', 'created_at', 'updated_at',
            'whatsapp_url', 'activity_count',
            'converted_client_id', 'converted_client_company',
        )
        read_only_fields = (
            'id', 'source_inquiry', 'source_inquiry_id', 'source_inquiry_status',
            'converted_by', 'converted_at', 'created_at', 'updated_at',
            'whatsapp_url', 'activity_count',
            'converted_client_id', 'converted_client_company',
        )

    def _get_converted_client(self, obj):
        try:
            return obj.converted_client
        except CRMClient.DoesNotExist:
            return None

    def get_converted_client_id(self, obj):
        client = self._get_converted_client(obj)
        return client.id if client else None

    def get_converted_client_company(self, obj):
        client = self._get_converted_client(obj)
        return (client.company_name or client.contact_name) if client else None

    def get_whatsapp_url(self, obj):
        return build_whatsapp_url(obj.phone, obj.name)

    def get_activity_count(self, obj):
        if hasattr(obj, '_activity_count'):
            return obj._activity_count
        return obj.activities.count()

    def validate_name(self, value):
        cleaned = sanitize_text(value, 255)
        if len(cleaned) < 2:
            raise serializers.ValidationError("Full name must be at least 2 characters.")
        return cleaned

    def validate_email(self, value):
        cleaned = str(value or '').strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise serializers.ValidationError("Please provide a valid email address.")
        if len(cleaned) > 254:
            raise serializers.ValidationError("Email address cannot exceed 254 characters.")
        return cleaned

    def validate_phone(self, value):
        return sanitize_text(value, 64)

    def validate_company(self, value):
        return sanitize_text(value, 255)

    def validate_country(self, value):
        return sanitize_text(value, 128)

    def validate_service(self, value):
        return sanitize_text(value, 255)

    def validate_budget(self, value):
        return sanitize_text(value, 128)

    def validate_estimated_budget(self, value):
        if value is None:
            return None
        from decimal import Decimal
        if value < Decimal('0'):
            raise serializers.ValidationError("Estimated budget cannot be negative.")
        if value > Decimal('9999999999.99'):
            raise serializers.ValidationError("Estimated budget exceeds allowed maximum.")
        return value

    def validate_project_brief(self, value):
        return sanitize_text(value, 5000)

    def validate_source(self, value):
        return sanitize_text(value, 128) or 'Manual Entry'

    def validate_lost_reason(self, value):
        return sanitize_text(value, 255)

    def validate_linked_deal_ref(self, value):
        return sanitize_text(value, 64)

    def validate_linked_proposal_ref(self, value):
        return sanitize_text(value, 64)

    def validate_notes(self, value):
        return sanitize_text(value, 5000)

    def validate_owner(self, value):
        if value is None:
            return None
        if not (value.is_active and (value.is_staff or value.is_superuser)):
            raise serializers.ValidationError("Lead owner must be an active staff member.")
        return value


class CRMLeadDetailSerializer(CRMLeadSerializer):
    activities = CRMLeadActivitySerializer(many=True, read_only=True)

    class Meta(CRMLeadSerializer.Meta):
        fields = CRMLeadSerializer.Meta.fields + ('activities',)


class CRMLeadStageSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=CRMLead.STAGE_CHOICES)
    lost_reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')

    def validate_lost_reason(self, value):
        return sanitize_text(value, 255)


class CRMClientSerializer(serializers.ModelSerializer):
    source_lead_id = serializers.CharField(source='source_lead.id', read_only=True, default=None)
    source_lead_stage = serializers.CharField(source='source_lead.stage', read_only=True, default=None)
    source_inquiry_id = serializers.SerializerMethodField()
    owner_username = serializers.CharField(source='owner.username', read_only=True, default=None)
    whatsapp_url = serializers.SerializerMethodField()

    class Meta:
        model = CRMClient
        fields = (
            'id', 'source_lead', 'source_lead_id', 'source_lead_stage',
            'source_inquiry_id', 'company_name', 'contact_name', 'email',
            'phone', 'country', 'website', 'services', 'status',
            'owner', 'owner_username', 'converted_by', 'converted_at',
            'created_at', 'updated_at', 'whatsapp_url',
        )
        read_only_fields = (
            'id', 'source_lead', 'source_lead_id', 'source_lead_stage',
            'source_inquiry_id', 'converted_by', 'converted_at',
            'created_at', 'updated_at', 'whatsapp_url',
        )

    def get_source_inquiry_id(self, obj):
        if obj.source_lead and obj.source_lead.source_inquiry_id:
            return obj.source_lead.source_inquiry_id
        return None

    def get_whatsapp_url(self, obj):
        return build_whatsapp_url(obj.phone, obj.contact_name)

    def validate_contact_name(self, value):
        cleaned = sanitize_text(value, 255)
        if len(cleaned) < 2:
            raise serializers.ValidationError("Contact name must be at least 2 characters.")
        return cleaned

    def validate_company_name(self, value):
        return sanitize_text(value, 255)

    def validate_email(self, value):
        cleaned = str(value or '').strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise serializers.ValidationError("Please provide a valid email address.")
        if len(cleaned) > 254:
            raise serializers.ValidationError("Email address cannot exceed 254 characters.")
        return cleaned

    def validate_phone(self, value):
        return sanitize_text(value, 64)

    def validate_country(self, value):
        return sanitize_text(value, 128)

    def validate_website(self, value):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from django.core.validators import URLValidator
        cleaned = str(value or '').strip()
        if not cleaned:
            return ''
        validator = URLValidator(schemes=['http', 'https'])
        try:
            validator(cleaned)
        except DjangoValidationError:
            raise serializers.ValidationError("Please enter a valid http:// or https:// website URL.")
        return cleaned[:255]

    def validate_services(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError("Services must be a list of service names.")
        cleaned = []
        for item in value[:30]:
            text = sanitize_text(str(item), 128)
            if text and text not in cleaned:
                cleaned.append(text)
        return cleaned

    def validate_owner(self, value):
        if value is None:
            return None
        if not (value.is_active and (value.is_staff or value.is_superuser)):
            raise serializers.ValidationError("Relationship owner must be an active staff member.")
        return value


class CRMClientDetailSerializer(CRMClientSerializer):
    """
    Client detail including ONLY real linked records (no fake placeholders and NEVER private notes).
    """
    conversion_history = serializers.SerializerMethodField()
    email_history = serializers.SerializerMethodField()
    linked_modules = serializers.SerializerMethodField()

    class Meta(CRMClientSerializer.Meta):
        fields = CRMClientSerializer.Meta.fields + (
            'conversion_history', 'email_history', 'linked_modules',
        )

    def get_conversion_history(self, obj):
        if not obj.source_lead:
            return None
        lead = obj.source_lead
        inq = lead.source_inquiry
        return {
            'lead_id': lead.id,
            'lead_name': lead.name,
            'lead_stage': lead.stage,
            'lead_source': lead.source,
            'lead_converted_at': obj.converted_at.isoformat() if obj.converted_at else None,
            'lead_converted_by': obj.converted_by,
            'inquiry_id': inq.id if inq else None,
            'inquiry_source': inq.source if inq else None,
            'inquiry_created_at': inq.created_at.isoformat() if (inq and inq.created_at) else None,
        }

    def get_email_history(self, obj):
        from .crm_permissions import resolve_crm_role
        request = self.context.get('request')
        role = resolve_crm_role(request.user) if (request and request.user) else None

        items = []
        # Include direct CRM outbound emails linked to this client (role-scoped)
        if role == 'viewer':
            crm_logs = CRMEmailLog.objects.none()
        elif role == 'delivery':
            crm_logs = CRMEmailLog.objects.filter(client=obj, proposal__isnull=True).order_by('-created_at')[:20]
        else:
            crm_logs = CRMEmailLog.objects.filter(client=obj).order_by('-created_at')[:20]
        for log in crm_logs:
            items.append({
                'id': log.id,
                'source': 'crm_email',
                'recipient_email': log.recipient_email,
                'subject': log.subject,
                'body': log.body_text,
                'sent_by': log.sent_by_username,
                'provider': log.provider,
                'status': log.delivery_status,
                'status_evidence': log.status_evidence,
                'error_message': log.error_message,
                'created_at': log.created_at.isoformat() if log.created_at else None,
            })
        # Include inquiry replies from the original converted inquiry (if any)
        if obj.source_lead and obj.source_lead.source_inquiry_id:
            replies = InquiryReply.objects.filter(
                inquiry_id=obj.source_lead.source_inquiry_id
            ).order_by('-created_at')[:20]
            items.extend(InquiryReplySerializer(replies, many=True).data)
        items.sort(key=lambda x: str(x.get('created_at') or ''), reverse=True)
        return items[:25]

    def get_linked_modules(self, obj):
        deals = obj.deals.order_by('-created_at')[:20]
        return {
            'projects': {
                'ready': True,
                'items': [
                    {
                        'id': p.id,
                        'name': p.name,
                        'status': p.status,
                        'progress': p.progress,
                        'deadline': p.deadline.isoformat() if p.deadline else None,
                    }
                    for p in obj.projects.order_by('-created_at')[:20]
                ],
            },
            'deals': {
                'ready': True,
                'items': [
                    {
                        'id': d.id,
                        'title': d.title,
                        'stage': d.stage,
                        'currency': d.currency,
                        'estimated_value': str(d.estimated_value),
                        'expected_close_date': d.expected_close_date.isoformat() if d.expected_close_date else None,
                    }
                    for d in deals
                ],
            },
            'invoices': self._get_linked_invoices(obj),
            'consultations': {'ready': False, 'items': []},
        }

    def _get_linked_invoices(self, obj):
        from .crm_permissions import resolve_crm_role
        request = self.context.get('request')
        role = resolve_crm_role(request.user) if (request and request.user) else None
        if role != 'admin':
            return {'ready': True, 'restricted': True, 'items': []}
        return {
            'ready': True,
            'restricted': False,
            'items': [
                {
                    'id': inv.id,
                    'invoice_number': inv.invoice_number,
                    'status': inv.status,
                    'currency': inv.currency,
                    'total': str(inv.total),
                    'balance': str(inv.balance),
                    'due_date': inv.due_date.isoformat() if inv.due_date else None,
                }
                for inv in obj.invoices.order_by('-issue_date', '-created_at')[:20]
            ],
        }


class CRMPrivateNoteSerializer(serializers.ModelSerializer):
    target_type = serializers.SerializerMethodField()
    target_id = serializers.SerializerMethodField()

    class Meta:
        model = CRMPrivateNote
        fields = (
            'id', 'target_type', 'target_id', 'body',
            'author', 'author_username', 'last_edited_by',
            'edit_history', 'created_at', 'updated_at',
        )
        read_only_fields = fields

    def get_target_type(self, obj):
        return 'lead' if obj.lead_id else 'client'

    def get_target_id(self, obj):
        return obj.lead_id or obj.client_id


class CRMPrivateNoteInputSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=5000, allow_blank=False)

    def validate_body(self, value):
        cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(value or '')).strip()
        if not cleaned:
            raise serializers.ValidationError("Note content cannot be empty.")
        return cleaned[:5000]


class CRMDealActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = CRMDealActivity
        fields = ('id', 'deal', 'action', 'summary', 'actor', 'created_at')
        read_only_fields = fields


class CRMProposalVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CRMProposalVersion
        fields = (
            'id', 'proposal', 'version_number', 'status_at_snapshot',
            'title', 'summary', 'scope_items', 'terms_note', 'currency',
            'total_value', 'valid_until', 'change_note', 'is_sent_snapshot',
            'created_by', 'created_at',
        )
        read_only_fields = fields


class CRMProposalSerializer(serializers.ModelSerializer):
    deal_title = serializers.CharField(source='deal.title', read_only=True)
    deal_stage = serializers.CharField(source='deal.stage', read_only=True)
    client_id = serializers.CharField(source='deal.client_id', read_only=True, default=None)
    lead_id = serializers.CharField(source='deal.lead_id', read_only=True, default=None)
    version_count = serializers.SerializerMethodField()

    class Meta:
        model = CRMProposal
        fields = (
            'id', 'deal', 'deal_title', 'deal_stage', 'client_id', 'lead_id',
            'title', 'status', 'current_version', 'version_count',
            'recipient_name', 'recipient_email', 'valid_until',
            'currency', 'total_value', 'summary', 'scope_items', 'terms_note',
            'sent_at', 'sent_by', 'pending_at', 'responded_at', 'response_note',
            'decision_by', 'last_send_error', 'created_by', 'created_at', 'updated_at',
        )
        read_only_fields = (
            'id', 'status', 'current_version', 'version_count',
            'sent_at', 'sent_by', 'pending_at', 'responded_at', 'response_note',
            'decision_by', 'last_send_error', 'created_by', 'created_at', 'updated_at',
        )

    def get_version_count(self, obj):
        if hasattr(obj, '_version_count'):
            return obj._version_count
        return obj.versions.count()

    def validate_title(self, value):
        cleaned = sanitize_text(value, 255)
        if len(cleaned) < 2:
            raise serializers.ValidationError("Proposal title must be at least 2 characters.")
        return cleaned

    def validate_recipient_name(self, value):
        return sanitize_text(value, 255)

    def validate_recipient_email(self, value):
        cleaned = str(value or '').strip().lower()
        if not cleaned:
            return ''
        if not EMAIL_REGEX.match(cleaned) or len(cleaned) > 254:
            raise serializers.ValidationError("Please provide a valid recipient email address.")
        return cleaned

    def validate_total_value(self, value):
        from decimal import Decimal
        if value is None or value < Decimal('0'):
            raise serializers.ValidationError("Proposal value must be zero or greater.")
        if value > Decimal('9999999999.99'):
            raise serializers.ValidationError("Proposal value exceeds allowed maximum.")
        return value

    def validate_summary(self, value):
        return sanitize_text(value, 5000)

    def validate_terms_note(self, value):
        return sanitize_text(value, 3000)

    def validate_scope_items(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError("Scope items must be a list of deliverable strings.")
        cleaned = []
        for item in value[:50]:
            text = sanitize_text(str(item), 300)
            if text:
                cleaned.append(text)
        return cleaned


class CRMProposalDetailSerializer(CRMProposalSerializer):
    versions = CRMProposalVersionSerializer(many=True, read_only=True)

    class Meta(CRMProposalSerializer.Meta):
        fields = CRMProposalSerializer.Meta.fields + ('versions',)


class CRMProposalStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=['Pending Response', 'Accepted', 'Rejected'])
    response_note = serializers.CharField(max_length=2000, required=False, allow_blank=True, default='')

    def validate_response_note(self, value):
        return sanitize_text(value, 2000)


class CRMDealSerializer(serializers.ModelSerializer):
    lead_name = serializers.CharField(source='lead.name', read_only=True, default=None)
    client_name = serializers.SerializerMethodField()
    owner_username = serializers.CharField(source='owner.username', read_only=True, default=None)
    proposal_count = serializers.SerializerMethodField()

    class Meta:
        model = CRMDeal
        fields = (
            'id', 'lead', 'lead_name', 'client', 'client_name',
            'title', 'service', 'scope', 'estimated_value', 'currency',
            'stage', 'owner', 'owner_username', 'expected_close_date',
            'closed_at', 'lost_reason', 'proposal_count',
            'created_at', 'updated_at',
        )
        read_only_fields = (
            'id', 'closed_at', 'proposal_count', 'created_at', 'updated_at',
        )

    def get_client_name(self, obj):
        if not obj.client:
            return None
        return obj.client.company_name or obj.client.contact_name

    def get_proposal_count(self, obj):
        if hasattr(obj, '_proposal_count'):
            return obj._proposal_count
        return obj.proposals.count()

    def validate_title(self, value):
        cleaned = sanitize_text(value, 255)
        if len(cleaned) < 2:
            raise serializers.ValidationError("Deal title must be at least 2 characters.")
        return cleaned

    def validate_service(self, value):
        return sanitize_text(value, 255)

    def validate_scope(self, value):
        return sanitize_text(value, 5000)

    def validate_estimated_value(self, value):
        from decimal import Decimal
        if value is None or value < Decimal('0'):
            raise serializers.ValidationError("Estimated value must be zero or greater.")
        if value > Decimal('9999999999.99'):
            raise serializers.ValidationError("Estimated value exceeds allowed maximum.")
        return value

    def validate_lost_reason(self, value):
        return sanitize_text(value, 255)

    def validate_owner(self, value):
        if value is None:
            return None
        if not (value.is_active and (value.is_staff or value.is_superuser)):
            raise serializers.ValidationError("Deal owner must be an active staff member.")
        return value

    def validate(self, attrs):
        lead = attrs.get('lead', getattr(self.instance, 'lead', None))
        client = attrs.get('client', getattr(self.instance, 'client', None))
        if not lead and not client:
            raise serializers.ValidationError("A deal must be linked to a lead or a client.")
        return attrs


class CRMDealDetailSerializer(CRMDealSerializer):
    activities = CRMDealActivitySerializer(many=True, read_only=True)
    proposals = CRMProposalSerializer(many=True, read_only=True)

    class Meta(CRMDealSerializer.Meta):
        fields = CRMDealSerializer.Meta.fields + ('activities', 'proposals')


class CRMDealOutcomeSerializer(serializers.Serializer):
    lost_reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')

    def validate_lost_reason(self, value):
        return sanitize_text(value, 255)


class CRMEmailTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = CRMEmailTemplate
        fields = (
            'id', 'name', 'slug', 'category', 'subject_template',
            'body_template', 'allowed_variables', 'is_active',
            'created_by', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'allowed_variables', 'created_by', 'created_at', 'updated_at')

    def validate_name(self, value):
        cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(value or '')).strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Template name must be at least 2 characters.")
        return cleaned[:128]

    def validate_subject_template(self, value):
        cleaned = str(value or '').replace('\r', ' ').replace('\n', ' ').strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Subject template must be at least 2 characters.")
        return cleaned[:255]

    def validate_body_template(self, value):
        cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(value or '')).strip()
        if len(cleaned) < 5:
            raise serializers.ValidationError("Body template must be at least 5 characters.")
        return cleaned[:8000]

    def validate(self, attrs):
        from .email_templates import extract_template_variables, validate_template_syntax
        subj = attrs.get('subject_template', getattr(self.instance, 'subject_template', ''))
        body = attrs.get('body_template', getattr(self.instance, 'body_template', ''))
        errs = validate_template_syntax(subj, body)
        if errs:
            raise serializers.ValidationError({'body_template': errs})
        attrs['allowed_variables'] = extract_template_variables(f"{subj}\n{body}")
        return attrs


class CRMEmailLogSerializer(serializers.ModelSerializer):
    target_type = serializers.SerializerMethodField()
    target_id = serializers.SerializerMethodField()
    target_label = serializers.SerializerMethodField()
    template_name = serializers.CharField(source='template.name', read_only=True, default=None)

    class Meta:
        model = CRMEmailLog
        fields = (
            'id', 'target_type', 'target_id', 'target_label',
            'inquiry', 'lead', 'client', 'proposal',
            'template', 'template_name',
            'recipient_email', 'recipient_name', 'sender_email',
            'sent_by_username', 'subject', 'body_text',
            'provider', 'provider_message_id', 'delivery_status',
            'status_evidence', 'error_message', 'created_at',
        )
        read_only_fields = fields

    def get_target_type(self, obj):
        if obj.proposal_id:
            return 'proposal'
        if obj.client_id:
            return 'client'
        if obj.lead_id:
            return 'lead'
        if obj.inquiry_id:
            return 'inquiry'
        return None

    def get_target_id(self, obj):
        return obj.proposal_id or obj.client_id or obj.lead_id or obj.inquiry_id

    def get_target_label(self, obj):
        if obj.proposal:
            return obj.proposal.title
        if obj.client:
            return obj.client.company_name or obj.client.contact_name
        if obj.lead:
            return obj.lead.name
        if obj.inquiry:
            return obj.inquiry.name
        return ''


class CRMEmailComposeInputSerializer(serializers.Serializer):
    target_type = serializers.ChoiceField(choices=['inquiry', 'lead', 'client', 'proposal'])
    target_id = serializers.CharField(max_length=64)
    template_id = serializers.CharField(max_length=64, required=False, allow_blank=True, allow_null=True)
    recipient_email = serializers.EmailField(required=False, allow_blank=True)
    subject = serializers.CharField(max_length=255, required=False, allow_blank=True)
    body = serializers.CharField(max_length=8000, required=False, allow_blank=True)
    variables = serializers.DictField(child=serializers.CharField(max_length=255, allow_blank=True), required=False)

    def validate_recipient_email(self, value):
        cleaned = str(value or '').strip().lower()
        if not cleaned:
            return ''
        if '\r' in cleaned or '\n' in cleaned or not EMAIL_REGEX.match(cleaned) or len(cleaned) > 254:
            raise serializers.ValidationError("Please provide a valid recipient email address.")
        return cleaned

    def validate_subject(self, value):
        raw = str(value or '')
        if '\r' in raw or '\n' in raw:
            raise serializers.ValidationError("Subject cannot contain newline characters.")
        return raw.strip()[:255]

    def validate_body(self, value):
        return re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(value or '')).strip()[:8000]


class CRMTaskSerializer(serializers.ModelSerializer):
    assignee_username = serializers.CharField(source='assignee.username', read_only=True, default=None)
    created_by_username = serializers.CharField(source='created_by.username', read_only=True, default=None)
    lead_name = serializers.CharField(source='lead.name', read_only=True, default=None)
    client_name = serializers.SerializerMethodField()
    deal_title = serializers.CharField(source='deal.title', read_only=True, default=None)
    is_overdue = serializers.SerializerMethodField()
    effective_status = serializers.SerializerMethodField()
    due_at_local = serializers.SerializerMethodField()

    class Meta:
        model = CRMTask
        fields = (
            'id', 'title', 'description', 'due_at', 'due_at_local', 'due_timezone',
            'reminder_at', 'overdue_notified_at', 'manual_next_step',
            'priority', 'status', 'effective_status', 'is_overdue',
            'assignee', 'assignee_username', 'created_by', 'created_by_username',
            'lead', 'lead_name', 'client', 'client_name',
            'deal', 'deal_title', 'outreach_prospect', 'outreach_campaign', 'outreach_thread',
            'project_ref', 'completed_at', 'reminder_notified_at', 'created_at', 'updated_at',
        )
        read_only_fields = (
            'id', 'created_by', 'created_by_username',
            'is_overdue', 'effective_status', 'due_at_local',
            'completed_at', 'reminder_notified_at', 'overdue_notified_at', 'created_at', 'updated_at',
        )

    def get_client_name(self, obj):
        if not obj.client:
            return None
        return obj.client.company_name or obj.client.contact_name

    def get_is_overdue(self, obj):
        return bool(obj.is_overdue)

    def get_effective_status(self, obj):
        return 'Overdue' if obj.is_overdue else obj.status

    def get_due_at_local(self, obj):
        if not obj.due_at:
            return None
        from django.utils import timezone
        return timezone.localtime(obj.due_at).isoformat()

    def validate_title(self, value):
        cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(value or '')).strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Task title must be at least 2 characters.")
        return cleaned[:255]

    def validate_description(self, value):
        return re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(value or '')).strip()[:5000]

    def validate_project_ref(self, value):
        return re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(value or '')).strip()[:64]

    def validate_assignee(self, value):
        if value is None:
            return None
        if not (value.is_active and (value.is_staff or value.is_superuser)):
            raise serializers.ValidationError("Task assignee must be an active staff member.")
        return value


class CRMNotificationSerializer(serializers.ModelSerializer):
    event_label = serializers.CharField(source='get_event_type_display', read_only=True)
    created_at_local = serializers.SerializerMethodField()

    class Meta:
        model = CRMNotification
        fields = (
            'id', 'event_type', 'event_label', 'title', 'message',
            'severity', 'related_type', 'related_id', 'link_path',
            'is_read', 'read_at', 'created_at', 'created_at_local',
        )
        read_only_fields = fields

    def get_created_at_local(self, obj):
        if not obj.created_at:
            return None
        from django.utils import timezone
        return timezone.localtime(obj.created_at).isoformat()


class InquiryTriageUpdateSerializer(serializers.ModelSerializer):
    """
    Restricts admin/sales triage updates strictly to workflow fields so original
    client-submitted inquiry content and identity remain intact.
    """
    class Meta:
        model = Inquiry
        fields = ('status', 'priority', 'notes')

    def validate_notes(self, value):
        return sanitize_text(value, 5000)


class InquirySerializer(serializers.ModelSerializer):
    whatsapp_url = serializers.SerializerMethodField()
    is_valid_phone = serializers.SerializerMethodField()
    is_archived = serializers.SerializerMethodField()
    is_converted = serializers.SerializerMethodField()
    converted_lead_id = serializers.SerializerMethodField()
    converted_lead_stage = serializers.SerializerMethodField()
    converted_at = serializers.SerializerMethodField()
    reply_count = serializers.SerializerMethodField()

    class Meta:
        model = Inquiry
        fields = '__all__'
        read_only_fields = (
            'id', 'created_at', 'updated_at',
            'is_read', 'read_at', 'archived_at',
            'is_deleted', 'deleted_at', 'deleted_by',
        )

    def get_whatsapp_url(self, obj):
        return build_whatsapp_url(obj.phone, obj.name)

    def get_is_valid_phone(self, obj):
        return normalize_phone_digits(obj.phone) is not None

    def get_is_archived(self, obj):
        return (obj.status or '').lower() == 'archived' or obj.archived_at is not None

    def _get_lead(self, obj):
        try:
            return obj.crm_lead
        except CRMLead.DoesNotExist:
            return None

    def get_is_converted(self, obj):
        return self._get_lead(obj) is not None

    def get_converted_lead_id(self, obj):
        lead = self._get_lead(obj)
        return lead.id if lead else None

    def get_converted_lead_stage(self, obj):
        lead = self._get_lead(obj)
        return lead.stage if lead else None

    def get_converted_at(self, obj):
        lead = self._get_lead(obj)
        return lead.converted_at.isoformat() if (lead and lead.converted_at) else None

    def get_reply_count(self, obj):
        if hasattr(obj, '_reply_count'):
            return obj._reply_count
        return obj.replies.count()

    def validate_name(self, value):
        cleaned = sanitize_text(value, 255)
        if len(cleaned) < 2:
            raise serializers.ValidationError("Full name must be at least 2 characters.")
        return cleaned

    def validate_email(self, value):
        cleaned = value.strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise serializers.ValidationError("Please provide a valid email address.")
        if len(cleaned) > 254:
            raise serializers.ValidationError("Email address cannot exceed 254 characters.")
        return cleaned

    def validate_phone(self, value):
        return sanitize_text(value, 64)

    def validate_company(self, value):
        return sanitize_text(value, 255)

    def validate_country(self, value):
        return sanitize_text(value, 128)

    def validate_service(self, value):
        return sanitize_text(value, 255)

    def validate_budget(self, value):
        return sanitize_text(value, 128)

    def validate_timeline(self, value):
        return sanitize_text(value, 128)

    def validate_project_brief(self, value):
        return sanitize_text(value, 5000)

    def validate_source(self, value):
        return sanitize_text(value, 128) or 'Website Form'

    def validate_notes(self, value):
        return sanitize_text(value, 5000)

    def create(self, validated_data):
        # Never trust client-supplied ID or status on public inquiry creation
        request = self.context.get('request')
        is_staff = request and request.user and request.user.is_authenticated and request.user.is_staff

        # Enforce server-generated ID
        short_id = uuid.uuid4().hex[:8]
        validated_data['id'] = f"inq-{short_id}"

        # Non-staff users cannot inject pre-approved status, priority, notes, or lifecycle flags
        if not is_staff:
            validated_data['status'] = 'New'
            validated_data['priority'] = 'Medium'
            validated_data['notes'] = ''
            validated_data['is_read'] = False
            validated_data['read_at'] = None
            validated_data['archived_at'] = None
            validated_data['is_deleted'] = False
            validated_data['deleted_at'] = None
            validated_data['deleted_by'] = ''

        return super().create(validated_data)


class InquiryDetailSerializer(InquirySerializer):
    replies = InquiryReplySerializer(many=True, read_only=True)
    converted_lead = serializers.SerializerMethodField()

    def get_converted_lead(self, obj):
        lead = self._get_lead(obj)
        return CRMLeadSerializer(lead).data if lead else None


class InquiryReplyInputSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=255, allow_blank=False)
    body = serializers.CharField(max_length=5000, allow_blank=False)

    def validate_subject(self, value):
        cleaned = str(value or '').replace('\r', ' ').replace('\n', ' ').strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Reply subject must be at least 2 characters.")
        return cleaned[:255]

    def validate_body(self, value):
        cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(value or '')).strip()
        if len(cleaned) < 5:
            raise serializers.ValidationError("Reply message must be at least 5 characters.")
        return cleaned[:5000]


class ServiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Service
        fields = '__all__'

    def validate_title(self, value):
        return sanitize_text(value, 255)

    def validate_category(self, value):
        return sanitize_text(value, 128)


class PortfolioItemSerializer(serializers.ModelSerializer):
    """Explicit public field allowlist — never expose internal CRM project fields."""
    class Meta:
        model = PortfolioItem
        fields = (
            'id', 'title', 'client', 'category', 'metric', 'accuracy',
            'description', 'tags', 'link', 'featured', 'order',
            'created_at', 'updated_at',
        )

    def validate_title(self, value):
        return sanitize_text(value, 255)

    def validate_client(self, value):
        return sanitize_text(value, 255)


class CRMProjectActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = CRMProjectActivity
        fields = ('id', 'project', 'action', 'summary', 'actor', 'created_at')
        read_only_fields = fields


class CRMProjectFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = CRMProjectFile
        fields = ('id', 'project', 'original_name', 'content_type', 'size_bytes', 'uploaded_by', 'created_at')
        read_only_fields = fields


class CRMProjectSerializer(serializers.ModelSerializer):
    client_name = serializers.SerializerMethodField()
    deal_title = serializers.CharField(source='originating_deal.title', read_only=True, default=None)
    proposal_title = serializers.CharField(source='originating_proposal.title', read_only=True, default=None)
    assigned_member_name = serializers.CharField(source='assigned_member.name', read_only=True, default=None)
    owner_username = serializers.CharField(source='owner_user.username', read_only=True, default=None)
    portfolio_item_title = serializers.CharField(source='portfolio_item.title', read_only=True, default=None)
    file_count = serializers.SerializerMethodField()

    class Meta:
        model = CRMProject
        fields = (
            'id', 'name', 'description',
            'client', 'client_name',
            'originating_deal', 'deal_title',
            'originating_proposal', 'proposal_title',
            'portfolio_item', 'portfolio_item_title',
            'category', 'budget', 'currency',
            'start_date', 'deadline', 'delivery_date',
            'status', 'progress',
            'assigned_member', 'assigned_member_name',
            'owner_user', 'owner_username',
            'external_links', 'file_count',
            'created_by', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'file_count', 'created_by', 'created_at', 'updated_at')

    def get_client_name(self, obj):
        if not obj.client:
            return None
        return obj.client.company_name or obj.client.contact_name

    def get_file_count(self, obj):
        if hasattr(obj, '_file_count'):
            return obj._file_count
        return obj.files.count()

    def validate_name(self, value):
        cleaned = sanitize_text(value, 255)
        if len(cleaned) < 2:
            raise serializers.ValidationError("Project name must be at least 2 characters.")
        return cleaned

    def validate_description(self, value):
        return sanitize_text(value, 5000)

    def validate_category(self, value):
        return sanitize_text(value, 128)

    def validate_budget(self, value):
        from decimal import Decimal
        if value is None:
            return None
        if value < Decimal('0'):
            raise serializers.ValidationError("Project budget must be zero or greater.")
        return value

    def validate_progress(self, value):
        if value is None or value < 0 or value > 100:
            raise serializers.ValidationError("Progress must be an integer between 0 and 100.")
        return value

    def validate_external_links(self, value):
        from django.core.validators import URLValidator
        from django.core.exceptions import ValidationError as DjangoValidationError
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError("External links must be a list of {label, url} objects.")
        validator = URLValidator(schemes=['http', 'https'])
        cleaned = []
        for entry in value[:20]:
            if not isinstance(entry, dict):
                raise serializers.ValidationError("Each external link must be an object with 'label' and 'url'.")
            raw_url = str(entry.get('url') or '').strip()
            try:
                validator(raw_url)
            except DjangoValidationError:
                raise serializers.ValidationError(f"Invalid link URL '{raw_url}'. Only http:// and https:// URLs are allowed.")
            label = sanitize_text(entry.get('label') or raw_url, 120)
            cleaned.append({'label': label, 'url': raw_url[:500]})
        return cleaned

    def validate(self, attrs):
        start_date = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        deadline = attrs.get('deadline', getattr(self.instance, 'deadline', None))
        delivery_date = attrs.get('delivery_date', getattr(self.instance, 'delivery_date', None))
        deal = attrs.get('originating_deal', getattr(self.instance, 'originating_deal', None))
        proposal = attrs.get('originating_proposal', getattr(self.instance, 'originating_proposal', None))

        if start_date and deadline and deadline < start_date:
            raise serializers.ValidationError({'deadline': 'Deadline cannot be earlier than start date.'})
        if start_date and delivery_date and delivery_date < start_date:
            raise serializers.ValidationError({'delivery_date': 'Delivery date cannot be earlier than start date.'})
        if deal and proposal and proposal.deal_id != deal.id:
            raise serializers.ValidationError({
                'originating_proposal': 'Selected proposal does not belong to the selected deal.'
            })
        return attrs


class CRMProjectDetailSerializer(CRMProjectSerializer):
    activities = CRMProjectActivitySerializer(many=True, read_only=True)
    files = serializers.SerializerMethodField()

    class Meta(CRMProjectSerializer.Meta):
        fields = CRMProjectSerializer.Meta.fields + ('activities', 'files')

    def get_files(self, obj):
        from .crm_permissions import resolve_crm_role
        request = self.context.get('request')
        role = resolve_crm_role(request.user) if (request and request.user) else None
        # Protect internal client file metadata from Viewer role at API layer
        if role not in ('admin', 'delivery'):
            return []
        return CRMProjectFileSerializer(obj.files.all(), many=True).data


class CRMInvoiceActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = CRMInvoiceActivity
        fields = ('id', 'invoice', 'action', 'summary', 'actor', 'created_at')
        read_only_fields = fields


class CRMPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = CRMPayment
        fields = (
            'id', 'invoice', 'amount', 'payment_date', 'method',
            'reference', 'notes', 'recorded_by_username', 'created_at',
        )
        read_only_fields = ('id', 'invoice', 'recorded_by_username', 'created_at')

    def validate_amount(self, value):
        from decimal import Decimal
        if value is None or value <= Decimal('0'):
            raise serializers.ValidationError("Payment amount must be greater than zero.")
        return value

    def validate_reference(self, value):
        from .invoice_utils import contains_possible_card_number
        cleaned = sanitize_text(value, 128)
        if contains_possible_card_number(cleaned):
            raise serializers.ValidationError("Do not store payment card numbers in the reference field.")
        return cleaned

    def validate_notes(self, value):
        from .invoice_utils import contains_possible_card_number
        cleaned = sanitize_text(value, 2000)
        if contains_possible_card_number(cleaned):
            raise serializers.ValidationError("Do not store payment card numbers in payment notes.")
        return cleaned


class CRMInvoiceSerializer(serializers.ModelSerializer):
    client_name = serializers.SerializerMethodField()
    project_name = serializers.CharField(source='project.name', read_only=True, default=None)
    deal_title = serializers.CharField(source='deal.title', read_only=True, default=None)
    payment_count = serializers.SerializerMethodField()
    invoice_number = serializers.CharField(max_length=64, required=False, allow_blank=True)

    class Meta:
        model = CRMInvoice
        fields = (
            'id', 'invoice_number',
            'client', 'client_name',
            'project', 'project_name',
            'deal', 'deal_title',
            'issue_date', 'due_date', 'currency',
            'line_items', 'subtotal',
            'discount_percent', 'discount_amount',
            'tax_percent', 'tax_amount',
            'total', 'paid_amount', 'balance',
            'status', 'recipient_email', 'notes',
            'sent_at', 'sent_by', 'last_send_error',
            'cancelled_at', 'cancelled_reason',
            'payment_count', 'created_by', 'created_at', 'updated_at',
        )
        read_only_fields = (
            'id', 'subtotal', 'discount_amount', 'tax_amount',
            'total', 'paid_amount', 'balance', 'status',
            'sent_at', 'sent_by', 'last_send_error',
            'cancelled_at', 'cancelled_reason',
            'payment_count', 'created_by', 'created_at', 'updated_at',
        )

    def get_client_name(self, obj):
        if not obj.client:
            return None
        return obj.client.company_name or obj.client.contact_name

    def get_payment_count(self, obj):
        if hasattr(obj, '_payment_count'):
            return obj._payment_count
        return obj.payments.count()

    def validate_invoice_number(self, value):
        raw = str(value or '').strip()
        if not raw:
            return ''
        cleaned = re.sub(r'[^a-zA-Z0-9_-]', '', raw).upper()[:64]
        if not cleaned:
            raise serializers.ValidationError("Invoice number must contain letters or digits.")
        qs = CRMInvoice.objects.filter(invoice_number__iexact=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f"Invoice number '{cleaned}' already exists.")
        return cleaned

    def validate_recipient_email(self, value):
        cleaned = str(value or '').strip().lower()
        if not cleaned:
            return ''
        if not EMAIL_REGEX.match(cleaned) or len(cleaned) > 254:
            raise serializers.ValidationError("Please provide a valid recipient email address.")
        return cleaned

    def validate_notes(self, value):
        from .invoice_utils import contains_possible_card_number
        cleaned = sanitize_text(value, 3000)
        if contains_possible_card_number(cleaned):
            raise serializers.ValidationError("Do not store payment card numbers in invoice notes.")
        return cleaned

    def validate(self, attrs):
        issue_date = attrs.get('issue_date', getattr(self.instance, 'issue_date', None))
        due_date = attrs.get('due_date', getattr(self.instance, 'due_date', None))
        if issue_date and due_date and due_date < issue_date:
            raise serializers.ValidationError({'due_date': 'Due date cannot be earlier than issue date.'})

        client = attrs.get('client', getattr(self.instance, 'client', None))
        project = attrs.get('project', getattr(self.instance, 'project', None))
        deal = attrs.get('deal', getattr(self.instance, 'deal', None))
        if client and project and project.client_id and project.client_id != client.id:
            raise serializers.ValidationError({'project': 'Selected project belongs to a different client.'})
        if client and deal and deal.client_id and deal.client_id != client.id:
            raise serializers.ValidationError({'deal': 'Selected deal belongs to a different client.'})
        if project and deal and project.originating_deal_id and project.originating_deal_id != deal.id:
            raise serializers.ValidationError({'deal': 'Selected deal does not match the project\'s originating deal.'})

        from .invoice_utils import compute_invoice_totals
        if self.instance is None or any(k in attrs for k in ('line_items', 'discount_percent', 'tax_percent')):
            raw_items = attrs.get('line_items', getattr(self.instance, 'line_items', None))
            disc_pct = attrs.get('discount_percent', getattr(self.instance, 'discount_percent', 0))
            tax_pct = attrs.get('tax_percent', getattr(self.instance, 'tax_percent', 0))
            try:
                computed = compute_invoice_totals(raw_items, disc_pct, tax_pct)
            except ValueError as exc:
                raise serializers.ValidationError({'line_items': str(exc)})
            attrs.update(computed)

        return attrs


class CRMInvoiceDetailSerializer(CRMInvoiceSerializer):
    payments = CRMPaymentSerializer(many=True, read_only=True)
    activities = CRMInvoiceActivitySerializer(many=True, read_only=True)

    class Meta(CRMInvoiceSerializer.Meta):
        fields = CRMInvoiceSerializer.Meta.fields + ('payments', 'activities')


class CRMInvoiceStatusActionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=['Unpaid', 'Overdue', 'Cancelled'])
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')

    def validate_reason(self, value):
        return sanitize_text(value, 255)


class TeamMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = TeamMember
        fields = '__all__'

    def validate_name(self, value):
        return sanitize_text(value, 255)

    def validate_role(self, value):
        return sanitize_text(value, 255)


class SiteSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = SiteSetting
        fields = '__all__'


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = '__all__'
        read_only_fields = ('id', 'timestamp')


class NewsletterSubscriberSerializer(serializers.ModelSerializer):
    class Meta:
        model = NewsletterSubscriber
        fields = '__all__'
        read_only_fields = ('created_at',)

    def validate_email(self, value):
        cleaned = value.strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise serializers.ValidationError("Please provide a valid email address.")
        if len(cleaned) > 254:
            raise serializers.ValidationError("Email address cannot exceed 254 characters.")
        return cleaned


class CrashReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = CrashReport
        fields = '__all__'
        read_only_fields = ('id', 'incident_id', 'created_at')

    def validate_error_message(self, value):
        return sanitize_text(value, 1000)

    def validate_url(self, value):
        return sanitize_text(value, 500)

    def validate_user_agent(self, value):
        return sanitize_text(value, 500)

    def validate_severity(self, value):
        val = str(value).lower().strip()
        if val not in ('critical', 'error', 'warning'):
            return 'error'
        return val

    def validate_app_version(self, value):
        return sanitize_text(value, 32)

    def validate_stack_trace(self, value):
        return sanitize_text(value, 10000)

    def validate_component_stack(self, value):
        return sanitize_text(value, 5000)

    def validate_viewport(self, value):
        return sanitize_text(value, 64)


class AppVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppVersion
        fields = '__all__'
        read_only_fields = ('updated_at',)



