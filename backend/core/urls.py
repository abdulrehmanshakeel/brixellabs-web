from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    InquiryViewSet, 
    ServiceViewSet, 
    PortfolioItemViewSet, 
    TeamMemberViewSet, 
    SiteSettingViewSet, 
    AuditLogViewSet,
    NewsletterSubscriberViewSet,
    CrashReportViewSet,
    AdminDashboardStatsView,
    CustomAuthLoginView,
    TwoFactorVerifyView,
    TwoFactorSetupView,
    TwoFactorConfirmView,
    HealthCheckView,
    AppVersionView,
    CacheMetricsView,
    DataDeletionRequestView,
    UnsubscribeView
)
from .crm_clients_views import (
    CRMClientDetailView,
    CRMClientListView,
    CRMClientOwnersView,
    CRMClientPrivateNoteListView,
    CRMLeadConvertToClientView,
    CRMLeadPrivateNoteListView,
    CRMPrivateNoteDetailView,
)
from .crm_deals_views import (
    CRMDealDetailView,
    CRMDealListView,
    CRMDealLostView,
    CRMDealOwnersView,
    CRMDealWonView,
    CRMProposalDetailView,
    CRMProposalExportView,
    CRMProposalListView,
    CRMProposalSendView,
    CRMProposalStatusView,
)
from .crm_emails_views import (
    CRMEmailLogDetailView,
    CRMEmailLogListView,
    CRMEmailPreviewView,
    CRMEmailSendView,
    CRMEmailStatusView,
    CRMEmailTemplateDetailView,
    CRMEmailTemplateListView,
    CRMEmailTemplateSeedView,
)
from .crm_tasks_views import (
    CRMNotificationCheckDeadlinesView,
    CRMNotificationCheckOverdueView,
    CRMNotificationListView,
    CRMNotificationMarkAllReadView,
    CRMNotificationMarkReadView,
    CRMNotificationPreferencesView,
    CRMNotificationUnreadCountView,
    CRMTaskAssigneesView,
    CRMTaskDetailView,
    CRMTaskListView,
)
from .crm_projects_views import (
    CRMProjectDetailView,
    CRMProjectFileDetailView,
    CRMProjectFileUploadView,
    CRMProjectListView,
    CRMProjectTeamOptionsView,
)
from .crm_invoices_views import (
    CRMInvoiceCheckOverdueView,
    CRMInvoiceDetailView,
    CRMInvoiceListView,
    CRMInvoicePDFView,
    CRMInvoicePaymentCreateView,
    CRMInvoiceSendView,
    CRMInvoiceStatusView,
)
from .crm_automations_views import (
    CRMAutomationDetailView,
    CRMAutomationDryRunView,
    CRMAutomationListView,
    CRMAutomationRunCancelView,
    CRMAutomationRunDueView,
    CRMAutomationRunListView,
    CRMAutomationRunRetryView,
    CRMAutomationSeedView,
)
from .crm_reports_views import (
    CRMReportsExportCSVView,
    CRMReportsOverviewView,
)
from .crm_settings_audit_views import (
    CRMAuditLogListView,
    CRMSettingsView,
)
from .outreach_views import (
    OutreachOverviewView,
    OutreachSectionView,
)
from .outreach_prospects_views import (
    OutreachProspectArchiveView,
    OutreachProspectCSVExportView,
    OutreachProspectCSVImportView,
    OutreachProspectDetailView,
    OutreachProspectListView,
    OutreachProspectOwnersView,
    OutreachProspectPromoteToLeadView,
    OutreachProspectRestoreView,
    OutreachSuppressionListView,
)
from .outreach_email_accounts_views import (
    OutreachEmailAccountDisconnectView,
    OutreachEmailAccountRefreshTokenView,
    OutreachEmailAccountTestView,
    OutreachEmailAccountsView,
)
from .outreach_inbox_views import (
    OutreachInboxAssigneesView,
    OutreachInboxListView,
    OutreachInboxManualLogView,
    OutreachInboxSyncView,
    OutreachInboxThreadArchiveView,
    OutreachInboxThreadAssignView,
    OutreachInboxThreadClassifyView,
    OutreachInboxThreadDetailView,
    OutreachInboxThreadForwardView,
    OutreachInboxThreadReadView,
    OutreachInboxThreadReplyView,
    OutreachInboxThreadResolveView,
)
from .outreach_campaigns_views import (
    OutreachCampaignApproveView,
    OutreachCampaignCSVView,
    OutreachCampaignDetailView,
    OutreachCampaignKillSwitchView,
    OutreachCampaignLaunchView,
    OutreachCampaignLifecycleView,
    OutreachCampaignListView,
    OutreachCampaignMembersSyncView,
    OutreachCampaignPreviewView,
    OutreachCampaignReportView,
    OutreachCampaignTestSendView,
)
from .outreach_outbox_views import (
    OutreachOutboxCancelView,
    OutreachOutboxDetailView,
    OutreachOutboxListView,
    OutreachOutboxProcessDueView,
    OutreachOutboxReconcileView,
    OutreachOutboxRetryView,
    OutreachOutboxScheduleView,
    OutreachOutboxSendView,
)
from .outreach_sequences_views import (
    OutreachEnrollmentControlView,
    OutreachSequenceDetailView,
    OutreachSequenceDryRunView,
    OutreachSequenceEnrollView,
    OutreachSequenceListView,
)
from .outreach_ai_views import (
    OutreachAIConfigView,
    OutreachAIRunView,
)
from .outreach_channels_views import (
    OutreachChannelStatusView,
    OutreachTimelineView,
)
from .outreach_consultations_views import (
    CalcomWebhookView,
    ConsultationDetailView,
    ConsultationListView,
)
from .outreach_reports_views import (
    OutreachReportsExportCSVView,
    OutreachReportsView,
)
from .outreach_settings_views import (
    OutreachSettingsAuditView,
    OutreachSettingsDNSCheckView,
    OutreachSettingsView,
)
from .outreach_roles_views import (
    OutreachAuditListView,
    OutreachRolesView,
    OutreachUserRoleUpdateView,
)
from .outreach_templates_views import (
    OutreachABTestAssignView,
    OutreachABTestListView,
    OutreachSnippetListView,
    OutreachTemplateDetailView,
    OutreachTemplateListView,
    OutreachTemplatePreviewView,
    OutreachTemplateReviewView,
)
from .outreach_templates_views import (
    OutreachABTestAssignView,
    OutreachABTestListView,
    OutreachSnippetListView,
    OutreachTemplateDetailView,
    OutreachTemplateListView,
    OutreachTemplatePreviewView,
    OutreachTemplateReviewView,
)
from .outreach_stages_views import (
    OutreachProspectFirstOutreachView,
    OutreachProspectQualifyAndLinkLeadView,
    OutreachProspectStageHistoryView,
    OutreachProspectStageTransitionView,
    OutreachStagesMetaView,
)
from .crm_views import (
    CRMLeadDetailView,
    CRMLeadDuplicateCheckView,
    CRMLeadListView,
    CRMLeadOwnersView,
    CRMLeadStageView,
    CRMMeView,
    CRMOverviewView,
    CRMSectionFoundationView,
)

router = DefaultRouter()
router.register(r'inquiries', InquiryViewSet, basename='inquiry')
router.register(r'services', ServiceViewSet, basename='service')
router.register(r'portfolio', PortfolioItemViewSet, basename='portfolio')
router.register(r'team', TeamMemberViewSet, basename='team')
router.register(r'settings', SiteSettingViewSet, basename='setting')
router.register(r'audit-logs', AuditLogViewSet, basename='audit-log')
router.register(r'newsletter', NewsletterSubscriberViewSet, basename='newsletter')
router.register(r'crashes', CrashReportViewSet, basename='crash-report')


urlpatterns = [
    # Health check
    path('health/', HealthCheckView.as_view(), name='health-check'),

    # Remote App Version & Force Update Config
    path('app-version/', AppVersionView.as_view(), name='app-version'),

    # Admin Command Center KPIs
    path('admin/stats/', AdminDashboardStatsView.as_view(), name='admin-stats'),

    # CRM Foundation (permission-enforced, reuses existing auth & models)
    path('crm/me/', CRMMeView.as_view(), name='crm-me'),
    path('crm/overview/', CRMOverviewView.as_view(), name='crm-overview'),
    path('crm/leads/', CRMLeadListView.as_view(), name='crm-leads-list'),
    path('crm/leads/owners/', CRMLeadOwnersView.as_view(), name='crm-leads-owners'),
    path('crm/leads/check-duplicate/', CRMLeadDuplicateCheckView.as_view(), name='crm-leads-check-duplicate'),
    path('crm/leads/<str:lead_id>/stage/', CRMLeadStageView.as_view(), name='crm-leads-stage'),
    path('crm/leads/<str:lead_id>/convert-to-client/', CRMLeadConvertToClientView.as_view(), name='crm-leads-convert-to-client'),
    path('crm/leads/<str:lead_id>/notes/', CRMLeadPrivateNoteListView.as_view(), name='crm-leads-notes'),
    path('crm/leads/<str:lead_id>/', CRMLeadDetailView.as_view(), name='crm-leads-detail'),
    path('crm/clients/', CRMClientListView.as_view(), name='crm-clients-list'),
    path('crm/clients/owners/', CRMClientOwnersView.as_view(), name='crm-clients-owners'),
    path('crm/clients/<str:client_id>/notes/', CRMClientPrivateNoteListView.as_view(), name='crm-clients-notes'),
    path('crm/clients/<str:client_id>/', CRMClientDetailView.as_view(), name='crm-clients-detail'),
    path('crm/notes/<str:note_id>/', CRMPrivateNoteDetailView.as_view(), name='crm-private-note-detail'),
    path('crm/deals/', CRMDealListView.as_view(), name='crm-deals-list'),
    path('crm/deals/owners/', CRMDealOwnersView.as_view(), name='crm-deals-owners'),
    path('crm/deals/<str:deal_id>/won/', CRMDealWonView.as_view(), name='crm-deals-won'),
    path('crm/deals/<str:deal_id>/lost/', CRMDealLostView.as_view(), name='crm-deals-lost'),
    path('crm/deals/<str:deal_id>/', CRMDealDetailView.as_view(), name='crm-deals-detail'),
    path('crm/proposals/', CRMProposalListView.as_view(), name='crm-proposals-list'),
    path('crm/proposals/<str:proposal_id>/send/', CRMProposalSendView.as_view(), name='crm-proposals-send'),
    path('crm/proposals/<str:proposal_id>/status/', CRMProposalStatusView.as_view(), name='crm-proposals-status'),
    path('crm/proposals/<str:proposal_id>/export/', CRMProposalExportView.as_view(), name='crm-proposals-export'),
    path('crm/proposals/<str:proposal_id>/', CRMProposalDetailView.as_view(), name='crm-proposals-detail'),
    path('crm/emails/status/', CRMEmailStatusView.as_view(), name='crm-emails-status'),
    path('crm/emails/templates/', CRMEmailTemplateListView.as_view(), name='crm-emails-templates'),
    path('crm/emails/templates/seed-defaults/', CRMEmailTemplateSeedView.as_view(), name='crm-emails-templates-seed'),
    path('crm/emails/templates/<str:template_id>/', CRMEmailTemplateDetailView.as_view(), name='crm-emails-template-detail'),
    path('crm/emails/preview/', CRMEmailPreviewView.as_view(), name='crm-emails-preview'),
    path('crm/emails/send/', CRMEmailSendView.as_view(), name='crm-emails-send'),
    path('crm/emails/history/', CRMEmailLogListView.as_view(), name='crm-emails-history'),
    path('crm/emails/history/<str:log_id>/', CRMEmailLogDetailView.as_view(), name='crm-emails-history-detail'),
    path('crm/tasks/', CRMTaskListView.as_view(), name='crm-tasks-list'),
    path('crm/tasks/assignees/', CRMTaskAssigneesView.as_view(), name='crm-tasks-assignees'),
    path('crm/tasks/<str:task_id>/', CRMTaskDetailView.as_view(), name='crm-tasks-detail'),
    path('crm/notifications/', CRMNotificationListView.as_view(), name='crm-notifications-list'),
    path('crm/notifications/unread-count/', CRMNotificationUnreadCountView.as_view(), name='crm-notifications-unread-count'),
    path('crm/notifications/mark-all-read/', CRMNotificationMarkAllReadView.as_view(), name='crm-notifications-mark-all-read'),
    path('crm/notifications/check-deadlines/', CRMNotificationCheckDeadlinesView.as_view(), name='crm-notifications-check-deadlines'),
    path('crm/notifications/check-overdue/', CRMNotificationCheckOverdueView.as_view(), name='crm-notifications-check-overdue'),
    path('crm/notifications/preferences/', CRMNotificationPreferencesView.as_view(), name='crm-notifications-preferences'),
    path('crm/notifications/<str:notif_id>/read/', CRMNotificationMarkReadView.as_view(), name='crm-notifications-mark-read'),
    path('crm/projects/', CRMProjectListView.as_view(), name='crm-projects-list'),
    path('crm/projects/team/', CRMProjectTeamOptionsView.as_view(), name='crm-projects-team'),
    path('crm/projects/<str:project_id>/files/', CRMProjectFileUploadView.as_view(), name='crm-projects-file-upload'),
    path('crm/projects/<str:project_id>/files/<str:file_id>/', CRMProjectFileDetailView.as_view(), name='crm-projects-file-detail'),
    path('crm/projects/<str:project_id>/', CRMProjectDetailView.as_view(), name='crm-projects-detail'),
    path('crm/invoices/', CRMInvoiceListView.as_view(), name='crm-invoices-list'),
    path('crm/invoices/check-overdue/', CRMInvoiceCheckOverdueView.as_view(), name='crm-invoices-check-overdue'),
    path('crm/invoices/<str:invoice_id>/status/', CRMInvoiceStatusView.as_view(), name='crm-invoices-status'),
    path('crm/invoices/<str:invoice_id>/payments/', CRMInvoicePaymentCreateView.as_view(), name='crm-invoices-payments'),
    path('crm/invoices/<str:invoice_id>/pdf/', CRMInvoicePDFView.as_view(), name='crm-invoices-pdf'),
    path('crm/invoices/<str:invoice_id>/send/', CRMInvoiceSendView.as_view(), name='crm-invoices-send'),
    path('crm/invoices/<str:invoice_id>/', CRMInvoiceDetailView.as_view(), name='crm-invoices-detail'),
    path('crm/automations/', CRMAutomationListView.as_view(), name='crm-automations-list'),
    path('crm/automations/seed-defaults/', CRMAutomationSeedView.as_view(), name='crm-automations-seed'),
    path('crm/automations/run-due/', CRMAutomationRunDueView.as_view(), name='crm-automations-run-due'),
    path('crm/automations/runs/', CRMAutomationRunListView.as_view(), name='crm-automations-runs'),
    path('crm/automations/runs/<str:run_id>/retry/', CRMAutomationRunRetryView.as_view(), name='crm-automations-run-retry'),
    path('crm/automations/runs/<str:run_id>/cancel/', CRMAutomationRunCancelView.as_view(), name='crm-automations-run-cancel'),
    path('crm/automations/<str:workflow_id>/dry-run/', CRMAutomationDryRunView.as_view(), name='crm-automations-dry-run'),
    path('crm/automations/<str:workflow_id>/', CRMAutomationDetailView.as_view(), name='crm-automations-detail'),
    path('crm/reports/export/', CRMReportsExportCSVView.as_view(), name='crm-reports-export'),
    path('crm/reports/', CRMReportsOverviewView.as_view(), name='crm-reports-overview'),
    path('crm/audit-logs/', CRMAuditLogListView.as_view(), name='crm-audit-logs'),
    path('crm/settings/', CRMSettingsView.as_view(), name='crm-settings'),
    path('crm/sections/<slug:section>/', CRMSectionFoundationView.as_view(), name='crm-section-foundation'),

    # Outreach Foundation (additive, permission-enforced, zero secrets exposed)
    path('crm/outreach/overview/', OutreachOverviewView.as_view(), name='outreach-overview'),
    path('crm/outreach/prospects/', OutreachProspectListView.as_view(), name='outreach-prospects-list'),
    path('crm/outreach/prospects/owners/', OutreachProspectOwnersView.as_view(), name='outreach-prospects-owners'),
    path('crm/outreach/prospects/import-csv/', OutreachProspectCSVImportView.as_view(), name='outreach-prospects-import-csv'),
    path('crm/outreach/prospects/export-csv/', OutreachProspectCSVExportView.as_view(), name='outreach-prospects-export-csv'),
    path('crm/outreach/prospects/<str:prospect_id>/archive/', OutreachProspectArchiveView.as_view(), name='outreach-prospects-archive'),
    path('crm/outreach/prospects/<str:prospect_id>/restore/', OutreachProspectRestoreView.as_view(), name='outreach-prospects-restore'),
    path('crm/outreach/prospects/<str:prospect_id>/promote-to-lead/', OutreachProspectPromoteToLeadView.as_view(), name='outreach-prospects-promote'),
    path('crm/outreach/prospects/<str:prospect_id>/stage/', OutreachProspectStageTransitionView.as_view(), name='outreach-prospects-stage'),
    path('crm/outreach/prospects/<str:prospect_id>/stage-history/', OutreachProspectStageHistoryView.as_view(), name='outreach-prospects-stage-history'),
    path('crm/outreach/prospects/<str:prospect_id>/first-outreach/', OutreachProspectFirstOutreachView.as_view(), name='outreach-prospects-first-outreach'),
    path('crm/outreach/prospects/<str:prospect_id>/qualify-lead/', OutreachProspectQualifyAndLinkLeadView.as_view(), name='outreach-prospects-qualify-lead'),
    path('crm/outreach/prospects/<str:prospect_id>/', OutreachProspectDetailView.as_view(), name='outreach-prospects-detail'),
    path('crm/outreach/stages/', OutreachStagesMetaView.as_view(), name='outreach-stages-meta'),
    path('crm/outreach/suppressions/', OutreachSuppressionListView.as_view(), name='outreach-suppressions-list'),
    path('crm/outreach/email-accounts/', OutreachEmailAccountsView.as_view(), name='outreach-email-accounts'),
    path('crm/outreach/email-accounts/test-connection/', OutreachEmailAccountTestView.as_view(), name='outreach-email-accounts-test'),
    path('crm/outreach/email-accounts/disconnect/', OutreachEmailAccountDisconnectView.as_view(), name='outreach-email-accounts-disconnect'),
    path('crm/outreach/email-accounts/refresh-token/', OutreachEmailAccountRefreshTokenView.as_view(), name='outreach-email-accounts-refresh'),
    path('crm/outreach/inbox/', OutreachInboxListView.as_view(), name='outreach-inbox-list'),
    path('crm/outreach/inbox/assignees/', OutreachInboxAssigneesView.as_view(), name='outreach-inbox-assignees'),
    path('crm/outreach/inbox/sync/', OutreachInboxSyncView.as_view(), name='outreach-inbox-sync'),
    path('crm/outreach/inbox/manual-log/', OutreachInboxManualLogView.as_view(), name='outreach-inbox-manual-log'),
    path('crm/outreach/inbox/<str:thread_id>/read/', OutreachInboxThreadReadView.as_view(), name='outreach-inbox-read'),
    path('crm/outreach/inbox/<str:thread_id>/archive/', OutreachInboxThreadArchiveView.as_view(), name='outreach-inbox-archive'),
    path('crm/outreach/inbox/<str:thread_id>/assign/', OutreachInboxThreadAssignView.as_view(), name='outreach-inbox-assign'),
    path('crm/outreach/inbox/<str:thread_id>/classify/', OutreachInboxThreadClassifyView.as_view(), name='outreach-inbox-classify'),
    path('crm/outreach/inbox/<str:thread_id>/resolve/', OutreachInboxThreadResolveView.as_view(), name='outreach-inbox-resolve'),
    path('crm/outreach/inbox/<str:thread_id>/reply/', OutreachInboxThreadReplyView.as_view(), name='outreach-inbox-reply'),
    path('crm/outreach/inbox/<str:thread_id>/forward/', OutreachInboxThreadForwardView.as_view(), name='outreach-inbox-forward'),
    path('crm/outreach/inbox/<str:thread_id>/', OutreachInboxThreadDetailView.as_view(), name='outreach-inbox-detail'),
    path('crm/outreach/outbox/', OutreachOutboxListView.as_view(), name='outreach-outbox-list'),
    path('crm/outreach/outbox/process-due/', OutreachOutboxProcessDueView.as_view(), name='outreach-outbox-process-due'),
    path('crm/outreach/outbox/<str:message_id>/schedule/', OutreachOutboxScheduleView.as_view(), name='outreach-outbox-schedule'),
    path('crm/outreach/outbox/<str:message_id>/cancel/', OutreachOutboxCancelView.as_view(), name='outreach-outbox-cancel'),
    path('crm/outreach/outbox/<str:message_id>/send/', OutreachOutboxSendView.as_view(), name='outreach-outbox-send'),
    path('crm/outreach/outbox/<str:message_id>/retry/', OutreachOutboxRetryView.as_view(), name='outreach-outbox-retry'),
    path('crm/outreach/outbox/<str:message_id>/reconcile/', OutreachOutboxReconcileView.as_view(), name='outreach-outbox-reconcile'),
    path('crm/outreach/outbox/<str:message_id>/', OutreachOutboxDetailView.as_view(), name='outreach-outbox-detail'),
    path('crm/outreach/campaigns/', OutreachCampaignListView.as_view(), name='outreach-campaigns-list'),
    path('crm/outreach/campaigns/<str:campaign_id>/preview/', OutreachCampaignPreviewView.as_view(), name='outreach-campaigns-preview'),
    path('crm/outreach/campaigns/<str:campaign_id>/audience-csv/', OutreachCampaignCSVView.as_view(), name='outreach-campaigns-csv'),
    path('crm/outreach/campaigns/<str:campaign_id>/members/', OutreachCampaignMembersSyncView.as_view(), name='outreach-campaigns-members'),
    path('crm/outreach/campaigns/<str:campaign_id>/test-send/', OutreachCampaignTestSendView.as_view(), name='outreach-campaigns-test-send'),
    path('crm/outreach/campaigns/<str:campaign_id>/approve/', OutreachCampaignApproveView.as_view(), name='outreach-campaigns-approve'),
    path('crm/outreach/campaigns/<str:campaign_id>/launch/', OutreachCampaignLaunchView.as_view(), name='outreach-campaigns-launch'),
    path('crm/outreach/campaigns/<str:campaign_id>/pause/', OutreachCampaignLifecycleView.as_view(lifecycle_action='pause'), name='outreach-campaigns-pause'),
    path('crm/outreach/campaigns/<str:campaign_id>/resume/', OutreachCampaignLifecycleView.as_view(lifecycle_action='resume'), name='outreach-campaigns-resume'),
    path('crm/outreach/campaigns/<str:campaign_id>/stop/', OutreachCampaignLifecycleView.as_view(lifecycle_action='stop'), name='outreach-campaigns-stop'),
    path('crm/outreach/campaigns/<str:campaign_id>/archive/', OutreachCampaignLifecycleView.as_view(lifecycle_action='archive'), name='outreach-campaigns-archive'),
    path('crm/outreach/campaigns/<str:campaign_id>/kill-switch/', OutreachCampaignKillSwitchView.as_view(), name='outreach-campaigns-kill-switch'),
    path('crm/outreach/campaigns/<str:campaign_id>/report/', OutreachCampaignReportView.as_view(), name='outreach-campaigns-report'),
    path('crm/outreach/campaigns/<str:campaign_id>/', OutreachCampaignDetailView.as_view(), name='outreach-campaigns-detail'),
    path('crm/outreach/sequences/', OutreachSequenceListView.as_view(), name='outreach-sequences-list'),
    path('crm/outreach/sequences/<str:sequence_id>/dry-run/', OutreachSequenceDryRunView.as_view(), name='outreach-sequences-dry-run'),
    path('crm/outreach/sequences/<str:sequence_id>/enroll/', OutreachSequenceEnrollView.as_view(), name='outreach-sequences-enroll'),
    path('crm/outreach/sequences/<str:sequence_id>/', OutreachSequenceDetailView.as_view(), name='outreach-sequences-detail'),
    path('crm/outreach/enrollments/<str:enrollment_id>/pause/', OutreachEnrollmentControlView.as_view(control_action='pause'), name='outreach-enrollment-pause'),
    path('crm/outreach/enrollments/<str:enrollment_id>/resume/', OutreachEnrollmentControlView.as_view(control_action='resume'), name='outreach-enrollment-resume'),
    path('crm/outreach/enrollments/<str:enrollment_id>/stop/', OutreachEnrollmentControlView.as_view(control_action='stop'), name='outreach-enrollment-stop'),
    path('crm/outreach/templates/', OutreachTemplateListView.as_view(), name='outreach-templates-list'),
    path('crm/outreach/templates/<str:template_id>/preview/', OutreachTemplatePreviewView.as_view(), name='outreach-templates-preview'),
    path('crm/outreach/templates/<str:template_id>/review/', OutreachTemplateReviewView.as_view(), name='outreach-templates-review'),
    path('crm/outreach/templates/<str:template_id>/', OutreachTemplateDetailView.as_view(), name='outreach-templates-detail'),
    path('crm/outreach/snippets/', OutreachSnippetListView.as_view(), name='outreach-snippets-list'),
    path('crm/outreach/ab-tests/', OutreachABTestListView.as_view(), name='outreach-ab-tests-list'),
    path('crm/outreach/ab-tests/<str:test_id>/assign/', OutreachABTestAssignView.as_view(), name='outreach-ab-tests-assign'),
    path('crm/outreach/ai/', OutreachAIConfigView.as_view(), name='outreach-ai-config'),
    path('crm/outreach/ai/run/', OutreachAIRunView.as_view(), name='outreach-ai-run'),
    path('crm/outreach/templates/', OutreachTemplateListView.as_view(), name='outreach-templates-list'),
    path('crm/outreach/templates/<str:template_id>/preview/', OutreachTemplatePreviewView.as_view(), name='outreach-templates-preview'),
    path('crm/outreach/templates/<str:template_id>/review/', OutreachTemplateReviewView.as_view(), name='outreach-templates-review'),
    path('crm/outreach/templates/<str:template_id>/', OutreachTemplateDetailView.as_view(), name='outreach-templates-detail'),
    path('crm/outreach/snippets/', OutreachSnippetListView.as_view(), name='outreach-snippets-list'),
    path('crm/outreach/ab-tests/', OutreachABTestListView.as_view(), name='outreach-ab-tests-list'),
    path('crm/outreach/ab-tests/<str:test_id>/assign/', OutreachABTestAssignView.as_view(), name='outreach-ab-tests-assign'),
    path('crm/outreach/ai/', OutreachAIConfigView.as_view(), name='outreach-ai-config'),
    path('crm/outreach/ai/run/', OutreachAIRunView.as_view(), name='outreach-ai-run'),
    path('crm/outreach/channels/status/', OutreachChannelStatusView.as_view(), name='outreach-channels-status'),
    path('crm/outreach/timeline/', OutreachTimelineView.as_view(), name='outreach-timeline'),
    path('crm/outreach/consultations/', ConsultationListView.as_view(), name='outreach-consultations-list'),
    path('crm/outreach/consultations/<str:consultation_id>/', ConsultationDetailView.as_view(), name='outreach-consultations-detail'),
    path('crm/outreach/reports/', OutreachReportsView.as_view(), name='outreach-reports'),
    path('crm/outreach/reports/export/', OutreachReportsExportCSVView.as_view(), name='outreach-reports-export'),
    path('crm/outreach/settings/', OutreachSettingsView.as_view(), name='outreach-settings'),
    path('crm/outreach/settings/check-dns/', OutreachSettingsDNSCheckView.as_view(), name='outreach-settings-check-dns'),
    path('crm/outreach/settings/audit/', OutreachSettingsAuditView.as_view(), name='outreach-settings-audit'),
    path('crm/outreach/roles/', OutreachRolesView.as_view(), name='outreach-roles'),
    path('crm/outreach/roles/<int:user_id>/', OutreachUserRoleUpdateView.as_view(), name='outreach-roles-update'),
    path('crm/outreach/audit/', OutreachAuditListView.as_view(), name='outreach-audit-list'),
    path('webhooks/calcom/', CalcomWebhookView.as_view(), name='webhook-calcom'),
    path('crm/outreach/sections/<slug:section>/', OutreachSectionView.as_view(), name='outreach-section'),

    # High-Performance Cache Diagnostics
    path('cache/metrics/', CacheMetricsView.as_view(), name='cache-metrics'),

    # GDPR & CCPA Self-Service Data Erasure
    path('privacy/data-deletion/', DataDeletionRequestView.as_view(), name='privacy-data-deletion'),

    # CAN-SPAM & GDPR One-Click Email Unsubscribe
    path('privacy/unsubscribe/', UnsubscribeView.as_view(), name='privacy-unsubscribe'),

    # JWT Authentication & 2FA Enforcement
    path('auth/login/', CustomAuthLoginView.as_view(), name='auth-login'),
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='token-refresh'),
    path('auth/2fa/verify/', TwoFactorVerifyView.as_view(), name='auth-2fa-verify'),
    path('auth/2fa/setup/', TwoFactorSetupView.as_view(), name='auth-2fa-setup'),
    path('auth/2fa/confirm/', TwoFactorConfirmView.as_view(), name='auth-2fa-confirm'),

    # REST Router Endpoints
    path('', include(router.urls)),
]
