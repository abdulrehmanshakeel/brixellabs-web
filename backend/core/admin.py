from django.contrib import admin
from .models import (
    Inquiry, InquiryReply, CRMLead, CRMLeadActivity, CRMClient, CRMPrivateNote,
    CRMDeal, CRMDealActivity, CRMProposal, CRMProposalVersion,
    CRMEmailTemplate, CRMEmailLog, CRMTask, CRMNotification,
    CRMProject, CRMProjectActivity, CRMProjectFile,
    CRMInvoice, CRMPayment, CRMInvoiceActivity,
    CRMAutomationWorkflow, CRMAutomationRun,
    OutreachCompany, OutreachProspect, OutreachCampaign, OutreachCampaignMember,
    OutreachSequence, OutreachSequenceStep, OutreachSequenceEnrollment,
    OutreachEmailThread, OutreachEmailMessage, OutreachConsentRecord,
    OutreachSuppression, OutreachWebhookEvent, OutreachAuditEvent,
    Service, PortfolioItem, TeamMember, SiteSetting, AuditLog,
)

@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
    list_display = ('name', 'company', 'country', 'service', 'budget', 'status', 'is_read', 'is_deleted', 'priority', 'source', 'created_at')
    list_filter = ('status', 'is_read', 'is_deleted', 'priority', 'source', 'service')
    search_fields = ('name', 'email', 'company', 'country', 'phone', 'project_brief', 'notes')
    readonly_fields = ('created_at', 'updated_at', 'read_at', 'archived_at', 'deleted_at', 'deleted_by')


@admin.register(InquiryReply)
class InquiryReplyAdmin(admin.ModelAdmin):
    list_display = ('inquiry', 'recipient_email', 'subject', 'provider', 'status', 'sent_by', 'created_at')
    list_filter = ('status', 'provider')
    search_fields = ('recipient_email', 'subject', 'body', 'sent_by')
    readonly_fields = ('id', 'inquiry', 'recipient_email', 'subject', 'body', 'sent_by', 'provider', 'status', 'error_message', 'created_at')


@admin.register(CRMLead)
class CRMLeadAdmin(admin.ModelAdmin):
    list_display = ('name', 'company', 'country', 'service', 'estimated_budget', 'stage', 'priority', 'owner', 'next_follow_up_date', 'source_inquiry', 'created_at')
    list_filter = ('stage', 'priority', 'source', 'owner')
    search_fields = ('name', 'email', 'company', 'country', 'service', 'project_brief', 'notes', 'linked_deal_ref', 'linked_proposal_ref')
    readonly_fields = ('id', 'source_inquiry', 'converted_by', 'converted_at', 'created_at', 'updated_at')


@admin.register(CRMLeadActivity)
class CRMLeadActivityAdmin(admin.ModelAdmin):
    list_display = ('lead', 'action', 'field_name', 'actor', 'created_at')
    list_filter = ('action', 'actor')
    search_fields = ('lead__id', 'lead__name', 'summary', 'actor')
    readonly_fields = ('id', 'lead', 'action', 'field_name', 'old_value', 'new_value', 'summary', 'actor', 'created_at')


@admin.register(CRMClient)
class CRMClientAdmin(admin.ModelAdmin):
    list_display = ('company_name', 'contact_name', 'email', 'country', 'status', 'owner', 'source_lead', 'created_at')
    list_filter = ('status', 'owner')
    search_fields = ('company_name', 'contact_name', 'email', 'country', 'phone')
    readonly_fields = ('id', 'source_lead', 'converted_by', 'converted_at', 'created_at', 'updated_at')


@admin.register(CRMPrivateNote)
class CRMPrivateNoteAdmin(admin.ModelAdmin):
    list_display = ('id', 'lead', 'client', 'author_username', 'last_edited_by', 'created_at', 'updated_at')
    list_filter = ('author_username',)
    search_fields = ('lead__id', 'client__id', 'author_username')
    readonly_fields = ('id', 'lead', 'client', 'author', 'author_username', 'last_edited_by', 'edit_history', 'created_at', 'updated_at')


@admin.register(CRMDeal)
class CRMDealAdmin(admin.ModelAdmin):
    list_display = ('title', 'lead', 'client', 'currency', 'estimated_value', 'stage', 'owner', 'expected_close_date', 'created_at')
    list_filter = ('stage', 'currency', 'owner')
    search_fields = ('title', 'service', 'scope')
    readonly_fields = ('id', 'closed_at', 'created_at', 'updated_at')


@admin.register(CRMDealActivity)
class CRMDealActivityAdmin(admin.ModelAdmin):
    list_display = ('deal', 'action', 'actor', 'created_at')
    list_filter = ('action',)
    readonly_fields = ('id', 'deal', 'action', 'summary', 'actor', 'created_at')


@admin.register(CRMProposal)
class CRMProposalAdmin(admin.ModelAdmin):
    list_display = ('title', 'deal', 'status', 'current_version', 'currency', 'total_value', 'valid_until', 'sent_at')
    list_filter = ('status', 'currency')
    search_fields = ('title', 'recipient_email', 'recipient_name')
    readonly_fields = ('id', 'current_version', 'sent_at', 'sent_by', 'pending_at', 'responded_at', 'decision_by', 'created_at', 'updated_at')


@admin.register(CRMProposalVersion)
class CRMProposalVersionAdmin(admin.ModelAdmin):
    list_display = ('proposal', 'version_number', 'status_at_snapshot', 'is_sent_snapshot', 'created_by', 'created_at')
    list_filter = ('is_sent_snapshot', 'status_at_snapshot')
    readonly_fields = ('id', 'proposal', 'version_number', 'status_at_snapshot', 'title', 'summary', 'scope_items', 'terms_note', 'currency', 'total_value', 'valid_until', 'change_note', 'is_sent_snapshot', 'created_by', 'created_at')


@admin.register(CRMEmailTemplate)
class CRMEmailTemplateAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'category', 'is_active', 'created_by', 'updated_at')
    list_filter = ('category', 'is_active')
    search_fields = ('name', 'slug', 'subject_template')


@admin.register(CRMEmailLog)
class CRMEmailLogAdmin(admin.ModelAdmin):
    list_display = ('subject', 'recipient_email', 'provider', 'delivery_status', 'sent_by_username', 'created_at')
    list_filter = ('delivery_status', 'provider')
    search_fields = ('subject', 'recipient_email', 'sent_by_username', 'provider_message_id')
    readonly_fields = (
        'id', 'inquiry', 'lead', 'client', 'proposal', 'template',
        'recipient_email', 'recipient_name', 'sender_email',
        'sent_by_user', 'sent_by_username', 'subject', 'body_text',
        'provider', 'provider_message_id', 'delivery_status',
        'status_evidence', 'error_message', 'created_at',
    )


@admin.register(CRMTask)
class CRMTaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'priority', 'status', 'assignee', 'due_at', 'lead', 'client', 'deal', 'created_at')
    list_filter = ('status', 'priority', 'assignee')
    search_fields = ('title', 'description', 'project_ref')
    readonly_fields = ('id', 'completed_at', 'reminder_notified_at', 'created_at', 'updated_at')


@admin.register(CRMNotification)
class CRMNotificationAdmin(admin.ModelAdmin):
    list_display = ('event_type', 'recipient', 'severity', 'title', 'is_read', 'created_at')
    list_filter = ('event_type', 'severity', 'is_read')
    search_fields = ('title', 'message', 'dedupe_key')
    readonly_fields = ('id', 'recipient', 'event_type', 'title', 'message', 'severity', 'related_type', 'related_id', 'link_path', 'dedupe_key', 'read_at', 'created_at')


@admin.register(CRMProject)
class CRMProjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'client', 'category', 'status', 'progress', 'currency', 'budget', 'deadline', 'assigned_member')
    list_filter = ('status', 'currency', 'category')
    search_fields = ('name', 'description', 'category')
    readonly_fields = ('id', 'created_by', 'created_at', 'updated_at')


@admin.register(CRMProjectActivity)
class CRMProjectActivityAdmin(admin.ModelAdmin):
    list_display = ('project', 'action', 'actor', 'created_at')
    list_filter = ('action',)
    readonly_fields = ('id', 'project', 'action', 'summary', 'actor', 'created_at')


@admin.register(CRMProjectFile)
class CRMProjectFileAdmin(admin.ModelAdmin):
    list_display = ('original_name', 'project', 'content_type', 'size_bytes', 'uploaded_by', 'created_at')
    readonly_fields = ('id', 'project', 'original_name', 'stored_filename', 'content_type', 'size_bytes', 'uploaded_by', 'created_at')


@admin.register(CRMInvoice)
class CRMInvoiceAdmin(admin.ModelAdmin):
    list_display = ('invoice_number', 'client', 'currency', 'total', 'paid_amount', 'balance', 'status', 'issue_date', 'due_date')
    list_filter = ('status', 'currency')
    search_fields = ('invoice_number', 'recipient_email')
    readonly_fields = ('id', 'subtotal', 'discount_amount', 'tax_amount', 'total', 'paid_amount', 'balance', 'sent_at', 'sent_by', 'cancelled_at', 'created_by', 'created_at', 'updated_at')


@admin.register(CRMPayment)
class CRMPaymentAdmin(admin.ModelAdmin):
    list_display = ('invoice', 'amount', 'payment_date', 'method', 'reference', 'recorded_by_username', 'created_at')
    list_filter = ('method',)
    search_fields = ('invoice__invoice_number', 'reference')
    readonly_fields = ('id', 'invoice', 'amount', 'payment_date', 'method', 'reference', 'notes', 'recorded_by', 'recorded_by_username', 'created_at')


@admin.register(CRMInvoiceActivity)
class CRMInvoiceActivityAdmin(admin.ModelAdmin):
    list_display = ('invoice', 'action', 'actor', 'created_at')
    list_filter = ('action',)
    readonly_fields = ('id', 'invoice', 'action', 'summary', 'actor', 'created_at')


@admin.register(CRMAutomationWorkflow)
class CRMAutomationWorkflowAdmin(admin.ModelAdmin):
    list_display = ('name', 'trigger_event', 'is_enabled', 'is_system', 'delay_minutes', 'max_retries', 'updated_at')
    list_filter = ('trigger_event', 'is_enabled', 'is_system')
    search_fields = ('id', 'name', 'description')


@admin.register(CRMAutomationRun)
class CRMAutomationRunAdmin(admin.ModelAdmin):
    list_display = ('id', 'workflow', 'trigger_event', 'entity_type', 'entity_id', 'status', 'attempt_count', 'scheduled_for')
    list_filter = ('status', 'trigger_event', 'entity_type')
    search_fields = ('id', 'entity_id', 'idempotency_key')
    readonly_fields = ('id', 'created_at', 'updated_at', 'started_at', 'completed_at')


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'active', 'order', 'created_at')
    list_filter = ('active', 'category')
    search_fields = ('title', 'category', 'description')


@admin.register(PortfolioItem)
class PortfolioItemAdmin(admin.ModelAdmin):
    list_display = ('title', 'client', 'category', 'metric', 'featured', 'order', 'created_at')
    list_filter = ('featured', 'category')
    search_fields = ('title', 'client', 'description')


@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = ('name', 'role', 'department', 'status', 'email', 'order')
    list_filter = ('status', 'department')
    search_fields = ('name', 'role', 'email')


@admin.register(SiteSetting)
class SiteSettingAdmin(admin.ModelAdmin):
    list_display = ('key', 'description', 'updated_at')
    search_fields = ('key', 'description')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'user', 'ip_address', 'timestamp')
    list_filter = ('user', 'action')
    search_fields = ('action', 'details', 'user')
    readonly_fields = ('action', 'details', 'user', 'ip_address', 'timestamp')


@admin.register(OutreachCompany)
class OutreachCompanyAdmin(admin.ModelAdmin):
    list_display = ('name', 'domain_normalized', 'industry', 'country', 'owner', 'linked_client', 'created_at')
    search_fields = ('name', 'domain_normalized', 'industry')
    readonly_fields = ('id', 'name_normalized', 'domain_normalized', 'created_at', 'updated_at')


@admin.register(OutreachProspect)
class OutreachProspectAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'email_normalized', 'company_name', 'stage', 'priority', 'source', 'owner', 'linked_lead', 'created_at')
    list_filter = ('stage', 'priority', 'source', 'owner')
    search_fields = ('full_name', 'email_normalized', 'company_name', 'role_title')
    readonly_fields = ('id', 'email_normalized', 'created_at', 'updated_at')


@admin.register(OutreachCampaign)
class OutreachCampaignAdmin(admin.ModelAdmin):
    list_display = ('name', 'status', 'daily_send_cap', 'stop_on_reply', 'owner', 'created_at')
    list_filter = ('status', 'stop_on_reply', 'require_manual_approval')
    search_fields = ('name', 'description')
    readonly_fields = ('id', 'created_at', 'updated_at')


@admin.register(OutreachCampaignMember)
class OutreachCampaignMemberAdmin(admin.ModelAdmin):
    list_display = ('campaign', 'prospect', 'status', 'source', 'added_at')
    list_filter = ('status',)
    readonly_fields = ('id', 'added_at', 'updated_at')


@admin.register(OutreachSequence)
class OutreachSequenceAdmin(admin.ModelAdmin):
    list_display = ('name', 'campaign', 'is_active', 'stop_on_reply', 'created_at')
    list_filter = ('is_active',)
    readonly_fields = ('id', 'created_at', 'updated_at')


@admin.register(OutreachSequenceStep)
class OutreachSequenceStepAdmin(admin.ModelAdmin):
    list_display = ('sequence', 'step_order', 'channel', 'delay_days', 'is_active')
    list_filter = ('channel', 'is_active')
    readonly_fields = ('id', 'created_at', 'updated_at')


@admin.register(OutreachSequenceEnrollment)
class OutreachSequenceEnrollmentAdmin(admin.ModelAdmin):
    list_display = ('sequence', 'prospect', 'current_step_order', 'status', 'next_send_at', 'enrolled_at')
    list_filter = ('status',)
    readonly_fields = ('id', 'enrolled_at', 'updated_at')


@admin.register(OutreachEmailThread)
class OutreachEmailThreadAdmin(admin.ModelAdmin):
    list_display = ('id', 'provider', 'subject', 'prospect', 'lead', 'client', 'message_count', 'has_reply', 'last_message_at')
    list_filter = ('provider', 'has_reply')
    readonly_fields = ('id', 'created_at', 'updated_at')


@admin.register(OutreachEmailMessage)
class OutreachEmailMessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'direction', 'delivery_status', 'recipient_email_normalized', 'provider', 'provider_message_id', 'sent_at')
    list_filter = ('direction', 'delivery_status', 'provider')
    search_fields = ('recipient_email_normalized', 'subject', 'provider_message_id')
    readonly_fields = ('id', 'recipient_email_normalized', 'created_at')


@admin.register(OutreachConsentRecord)
class OutreachConsentRecordAdmin(admin.ModelAdmin):
    list_display = ('email_normalized', 'lawful_basis', 'consent_status', 'source', 'captured_at')
    list_filter = ('lawful_basis', 'consent_status')
    readonly_fields = ('id', 'created_at')


@admin.register(OutreachSuppression)
class OutreachSuppressionAdmin(admin.ModelAdmin):
    list_display = ('email_normalized', 'reason', 'is_active', 'source', 'created_at')
    list_filter = ('reason', 'is_active')
    search_fields = ('email_normalized', 'source', 'notes')
    readonly_fields = ('id', 'created_at', 'updated_at')


@admin.register(OutreachWebhookEvent)
class OutreachWebhookEventAdmin(admin.ModelAdmin):
    list_display = ('provider', 'event_type', 'event_id', 'signature_verified', 'processing_status', 'received_at')
    list_filter = ('provider', 'event_type', 'signature_verified', 'processing_status')
    readonly_fields = ('id', 'received_at', 'processed_at')


@admin.register(OutreachAuditEvent)
class OutreachAuditEventAdmin(admin.ModelAdmin):
    list_display = ('action', 'actor', 'prospect', 'campaign', 'created_at')
    list_filter = ('action', 'actor')
    readonly_fields = ('id', 'action', 'summary', 'actor', 'prospect', 'campaign', 'sequence', 'lead', 'client', 'metadata', 'created_at')
