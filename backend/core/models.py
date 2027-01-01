import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q, CheckConstraint, Index

class Inquiry(models.Model):
    STATUS_CHOICES = [
        ('New', 'New'),
        ('In Review', 'In Review'),
        ('Contacted', 'Contacted'),
        ('Closed / Won', 'Closed / Won'),
        ('Archived', 'Archived'),
    ]

    PRIORITY_CHOICES = [
        ('Low', 'Low'),
        ('Medium', 'Medium'),
        ('High', 'High'),
        ('Urgent', 'Urgent'),
    ]

    id = models.CharField(max_length=64, primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255, db_index=True)
    email = models.EmailField(db_index=True)
    phone = models.CharField(max_length=64, blank=True, default='')
    company = models.CharField(max_length=255, blank=True, default='')
    country = models.CharField(max_length=128, blank=True, default='')
    service = models.CharField(max_length=255, default='General AI Strategy')
    budget = models.CharField(max_length=128, blank=True, default='Undisclosed')
    timeline = models.CharField(max_length=128, blank=True, default='')
    project_brief = models.TextField(blank=True, default='')
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='New', db_index=True)
    priority = models.CharField(max_length=32, choices=PRIORITY_CHOICES, default='Medium', db_index=True)
    source = models.CharField(max_length=128, default='Consultation Modal')
    notes = models.TextField(blank=True, default='')
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Inquiry / Lead'
        verbose_name_plural = 'Inquiries / Leads'
        indexes = [
            Index(fields=['status', 'created_at']),
            Index(fields=['email', 'created_at']),
            Index(fields=['priority', 'created_at']),
            Index(fields=['created_at']),
            Index(fields=['is_deleted', 'is_read', 'created_at']),
            Index(fields=['is_deleted', 'status', 'created_at']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(email__contains='@'),
                name='valid_inquiry_email_format'
            ),
        ]

    def __str__(self):
        return f"{self.name} - {self.company or self.email} ({self.status})"


class InquiryReply(models.Model):
    """
    Immutable log of outbound replies sent for an Inquiry through configured email integration.
    """
    STATUS_CHOICES = [
        ('sent', 'Sent'),
        ('failed', 'Failed'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    inquiry = models.ForeignKey(Inquiry, on_delete=models.PROTECT, related_name='replies')
    recipient_email = models.EmailField()
    subject = models.CharField(max_length=255)
    body = models.TextField()
    sent_by = models.CharField(max_length=128, default='Admin')
    provider = models.CharField(max_length=32, default='none')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='sent', db_index=True)
    error_message = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Inquiry Reply'
        verbose_name_plural = 'Inquiry Replies'
        indexes = [
            Index(fields=['inquiry', 'created_at']),
            Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f"Reply to {self.recipient_email} ({self.status})"


class CRMLead(models.Model):
    """
    CRM Lead created from a website Inquiry (or directly later) with DB-level
    duplicate prevention via OneToOneField to Inquiry. Original inquiry content
    and history stay intact and separate from lead qualification updates.
    """
    STAGE_CHOICES = [
        ('New', 'New'),
        ('Contacted', 'Contacted'),
        ('Interested', 'Interested'),
        ('Qualified', 'Qualified'),
        ('Proposal Sent', 'Proposal Sent'),
        ('Won', 'Won'),
        ('Lost', 'Lost'),
    ]

    PRIORITY_CHOICES = Inquiry.PRIORITY_CHOICES

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    source_inquiry = models.OneToOneField(
        Inquiry,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='crm_lead',
    )
    name = models.CharField(max_length=255, db_index=True)
    email = models.EmailField(db_index=True)
    phone = models.CharField(max_length=64, blank=True, default='')
    company = models.CharField(max_length=255, blank=True, default='')
    country = models.CharField(max_length=128, blank=True, default='')
    service = models.CharField(max_length=255, blank=True, default='')
    budget = models.CharField(max_length=128, blank=True, default='Undisclosed')
    estimated_budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    project_brief = models.TextField(blank=True, default='')
    source = models.CharField(max_length=128, blank=True, default='Website Inquiry')
    stage = models.CharField(max_length=32, choices=STAGE_CHOICES, default='New', db_index=True)
    priority = models.CharField(max_length=32, choices=PRIORITY_CHOICES, default='Medium', db_index=True)
    owner = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_crm_leads',
    )
    next_follow_up_date = models.DateField(null=True, blank=True, db_index=True)
    lost_reason = models.CharField(max_length=255, blank=True, default='')
    # Lightweight future-ready references without prematurely creating Deal/Proposal tables
    linked_deal_ref = models.CharField(max_length=64, blank=True, default='')
    linked_proposal_ref = models.CharField(max_length=64, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    converted_by = models.CharField(max_length=128, blank=True, default='')
    converted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Lead'
        verbose_name_plural = 'CRM Leads'
        indexes = [
            Index(fields=['stage', 'created_at']),
            Index(fields=['email', 'created_at']),
            Index(fields=['created_at']),
            Index(fields=['next_follow_up_date', 'stage']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(email__contains='@'),
                name='valid_crm_lead_email_format'
            ),
            CheckConstraint(
                condition=Q(estimated_budget__gte=0) | Q(estimated_budget__isnull=True),
                name='non_negative_lead_budget'
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.stage})"


class CRMLeadActivity(models.Model):
    """
    Append-only activity history ledger for each CRM lead (creation, conversion,
    stage changes, owner assignments, follow-up updates, and link updates).
    """
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    lead = models.ForeignKey(CRMLead, on_delete=models.CASCADE, related_name='activities')
    action = models.CharField(max_length=64, db_index=True)
    field_name = models.CharField(max_length=64, blank=True, default='')
    old_value = models.TextField(blank=True, default='')
    new_value = models.TextField(blank=True, default='')
    summary = models.TextField()
    actor = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Lead Activity'
        verbose_name_plural = 'CRM Lead Activities'
        indexes = [
            Index(fields=['lead', 'created_at']),
        ]

    def __str__(self):
        return f"[{self.lead_id}] {self.action} by {self.actor}"


class CRMClient(models.Model):
    """
    CRM Client account created from a Won CRMLead or manually by authorized staff.
    Preserves lead-to-client conversion history via OneToOneField to CRMLead.
    """
    STATUS_CHOICES = [
        ('Active', 'Active'),
        ('Onboarding', 'Onboarding'),
        ('Paused', 'Paused'),
        ('Inactive', 'Inactive'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    source_lead = models.OneToOneField(
        CRMLead,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='converted_client',
    )
    company_name = models.CharField(max_length=255, blank=True, default='', db_index=True)
    contact_name = models.CharField(max_length=255, db_index=True)
    email = models.EmailField(db_index=True)
    phone = models.CharField(max_length=64, blank=True, default='')
    country = models.CharField(max_length=128, blank=True, default='')
    website = models.CharField(max_length=255, blank=True, default='')
    services = models.JSONField(default=list, blank=True, help_text="List of service strings")
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='Active', db_index=True)
    owner = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_crm_clients',
    )
    converted_by = models.CharField(max_length=128, blank=True, default='')
    converted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Client'
        verbose_name_plural = 'CRM Clients'
        indexes = [
            Index(fields=['status', 'created_at']),
            Index(fields=['email', 'created_at']),
            Index(fields=['company_name', 'created_at']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(email__contains='@'),
                name='valid_crm_client_email_format',
            ),
        ]

    def __str__(self):
        return f"{self.company_name or self.contact_name} ({self.status})"


class CRMPrivateNote(models.Model):
    """
    Strictly internal private notes attached to exactly one CRMLead or CRMClient.
    Never serialized onto public endpoints, client emails, CSV exports, or unauthorized roles.
    """
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    lead = models.ForeignKey(
        CRMLead,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='private_notes',
    )
    client = models.ForeignKey(
        CRMClient,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='private_notes',
    )
    body = models.TextField()
    author = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='authored_private_notes',
    )
    author_username = models.CharField(max_length=128, default='Unknown')
    last_edited_by = models.CharField(max_length=128, blank=True, default='')
    edit_history = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Private Note'
        verbose_name_plural = 'CRM Private Notes'
        indexes = [
            Index(fields=['lead', 'created_at']),
            Index(fields=['client', 'created_at']),
        ]
        constraints = [
            CheckConstraint(
                condition=(
                    (Q(lead__isnull=False) & Q(client__isnull=True))
                    | (Q(lead__isnull=True) & Q(client__isnull=False))
                ),
                name='private_note_single_target',
            ),
        ]

    def __str__(self):
        target = f"lead:{self.lead_id}" if self.lead_id else f"client:{self.client_id}"
        return f"PrivateNote [{target}] by {self.author_username}"


class CRMDeal(models.Model):
    """
    CRM Deal opportunity linked to an existing CRMLead and/or CRMClient.
    Zero payment processing in this phase — tracks scope, value estimation, currency, and close stage.
    """
    CURRENCY_CHOICES = [
        ('USD', 'USD'),
        ('EUR', 'EUR'),
        ('GBP', 'GBP'),
        ('PKR', 'PKR'),
        ('CAD', 'CAD'),
        ('AUD', 'AUD'),
        ('AED', 'AED'),
    ]

    STAGE_CHOICES = [
        ('Discovery', 'Discovery'),
        ('Qualified', 'Qualified'),
        ('Proposal', 'Proposal'),
        ('Negotiation', 'Negotiation'),
        ('Won', 'Won'),
        ('Lost', 'Lost'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    lead = models.ForeignKey(
        CRMLead,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='deals',
    )
    client = models.ForeignKey(
        CRMClient,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='deals',
    )
    title = models.CharField(max_length=255, db_index=True)
    service = models.CharField(max_length=255, blank=True, default='')
    scope = models.TextField(blank=True, default='')
    estimated_value = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='USD')
    stage = models.CharField(max_length=32, choices=STAGE_CHOICES, default='Discovery', db_index=True)
    owner = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_crm_deals',
    )
    expected_close_date = models.DateField(null=True, blank=True, db_index=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    lost_reason = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Deal'
        verbose_name_plural = 'CRM Deals'
        indexes = [
            Index(fields=['stage', 'created_at']),
            Index(fields=['currency', 'stage']),
            Index(fields=['expected_close_date', 'stage']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(lead__isnull=False) | Q(client__isnull=False),
                name='deal_requires_lead_or_client',
            ),
            CheckConstraint(
                condition=Q(estimated_value__gte=0),
                name='non_negative_deal_value',
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.currency} {self.estimated_value} - {self.stage})"


class CRMDealActivity(models.Model):
    """Append-only activity history ledger for Deals and their Proposals."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    deal = models.ForeignKey(CRMDeal, on_delete=models.CASCADE, related_name='activities')
    action = models.CharField(max_length=64, db_index=True)
    summary = models.TextField()
    actor = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Deal Activity'
        verbose_name_plural = 'CRM Deal Activities'
        indexes = [
            Index(fields=['deal', 'created_at']),
        ]

    def __str__(self):
        return f"[{self.deal_id}] {self.action} by {self.actor}"


class CRMProposal(models.Model):
    """
    Proposal linked to a CRMDeal. Tracks Draft -> Sent -> Pending Response -> Accepted/Rejected.
    Never marked Sent unless email dispatch actually succeeds.
    """
    STATUS_CHOICES = [
        ('Draft', 'Draft'),
        ('Sent', 'Sent'),
        ('Pending Response', 'Pending Response'),
        ('Accepted', 'Accepted'),
        ('Rejected', 'Rejected'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    deal = models.ForeignKey(CRMDeal, on_delete=models.PROTECT, related_name='proposals')
    title = models.CharField(max_length=255)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='Draft', db_index=True)
    current_version = models.PositiveIntegerField(default=1)
    recipient_name = models.CharField(max_length=255, blank=True, default='')
    recipient_email = models.EmailField(blank=True, default='')
    valid_until = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CRMDeal.CURRENCY_CHOICES, default='USD')
    total_value = models.DecimalField(max_digits=12, decimal_places=2)
    summary = models.TextField(blank=True, default='')
    scope_items = models.JSONField(default=list, blank=True)
    terms_note = models.TextField(blank=True, default='')
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.CharField(max_length=128, blank=True, default='')
    pending_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    response_note = models.TextField(blank=True, default='')
    decision_by = models.CharField(max_length=128, blank=True, default='')
    last_send_error = models.TextField(blank=True, default='')
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Proposal'
        verbose_name_plural = 'CRM Proposals'
        indexes = [
            Index(fields=['status', 'created_at']),
            Index(fields=['deal', 'created_at']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(total_value__gte=0),
                name='non_negative_proposal_value',
            ),
        ]

    def __str__(self):
        return f"{self.title} v{self.current_version} ({self.status})"


class CRMProposalVersion(models.Model):
    """
    Immutable snapshot of a proposal at creation, edit, or send time so edits
    never silently overwrite what was previously sent.
    """
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    proposal = models.ForeignKey(CRMProposal, on_delete=models.CASCADE, related_name='versions')
    version_number = models.PositiveIntegerField()
    status_at_snapshot = models.CharField(max_length=32, default='Draft')
    title = models.CharField(max_length=255)
    summary = models.TextField(blank=True, default='')
    scope_items = models.JSONField(default=list, blank=True)
    terms_note = models.TextField(blank=True, default='')
    currency = models.CharField(max_length=3, default='USD')
    total_value = models.DecimalField(max_digits=12, decimal_places=2)
    valid_until = models.DateField(null=True, blank=True)
    change_note = models.CharField(max_length=255, blank=True, default='')
    is_sent_snapshot = models.BooleanField(default=False)
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-version_number']
        verbose_name = 'CRM Proposal Version'
        verbose_name_plural = 'CRM Proposal Versions'
        constraints = [
            models.UniqueConstraint(
                fields=['proposal', 'version_number'],
                name='unique_proposal_version_number',
            ),
        ]

    def __str__(self):
        return f"{self.proposal_id} v{self.version_number} ({self.status_at_snapshot})"


class CRMEmailTemplate(models.Model):
    """
    Reusable outbound email template using strictly allowlisted {{ variable }} placeholders.
    Never executes Django template syntax, eval, or attribute traversal.
    """
    CATEGORY_CHOICES = [
        ('General', 'General'),
        ('Inquiry', 'Inquiry'),
        ('Lead', 'Lead'),
        ('Client', 'Client'),
        ('Proposal', 'Proposal'),
        ('Follow-Up', 'Follow-Up'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    name = models.CharField(max_length=128, unique=True)
    slug = models.SlugField(max_length=64, unique=True)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default='General', db_index=True)
    subject_template = models.CharField(max_length=255)
    body_template = models.TextField()
    allowed_variables = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category', 'name']
        verbose_name = 'CRM Email Template'
        verbose_name_plural = 'CRM Email Templates'

    def __str__(self):
        return f"{self.name} ({self.category})"


class CRMEmailLog(models.Model):
    """
    Inbox-independent outbound email ledger linked to an Inquiry, Lead, Client, or Proposal.
    Distinguishes accepted/queued vs provider-verified delivered/bounced vs failed honestly.
    Never stores credentials or private internal notes.
    """
    DELIVERY_STATUS_CHOICES = [
        ('queued', 'Queued'),
        ('accepted', 'Accepted by Provider'),
        ('delivered', 'Delivered'),
        ('bounced', 'Bounced'),
        ('failed', 'Failed'),
        ('not_configured', 'Not Configured'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    inquiry = models.ForeignKey(Inquiry, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_emails')
    lead = models.ForeignKey(CRMLead, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_emails')
    client = models.ForeignKey(CRMClient, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_emails')
    proposal = models.ForeignKey(CRMProposal, on_delete=models.SET_NULL, null=True, blank=True, related_name='crm_emails')
    template = models.ForeignKey(CRMEmailTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name='sent_emails')
    recipient_email = models.EmailField(db_index=True)
    recipient_name = models.CharField(max_length=255, blank=True, default='')
    sender_email = models.CharField(max_length=255, blank=True, default='')
    sent_by_user = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='sent_crm_emails')
    sent_by_username = models.CharField(max_length=128, default='System')
    subject = models.CharField(max_length=255)
    body_text = models.TextField()
    provider = models.CharField(max_length=32, default='none', db_index=True)
    provider_message_id = models.CharField(max_length=255, blank=True, default='')
    delivery_status = models.CharField(max_length=24, choices=DELIVERY_STATUS_CHOICES, default='accepted', db_index=True)
    status_evidence = models.CharField(max_length=255, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Email Log'
        verbose_name_plural = 'CRM Email Logs'
        indexes = [
            Index(fields=['delivery_status', 'created_at']),
            Index(fields=['recipient_email', 'created_at']),
        ]
        constraints = [
            CheckConstraint(
                condition=(
                    Q(inquiry__isnull=False)
                    | Q(lead__isnull=False)
                    | Q(client__isnull=False)
                    | Q(proposal__isnull=False)
                ),
                name='email_log_requires_target',
            ),
        ]

    def __str__(self):
        return f"[{self.delivery_status}] {self.subject} -> {self.recipient_email}"


class CRMTask(models.Model):
    """
    CRM Task / Reminder with timezone-aware due_at, priority, assignee, status,
    and optional link to Lead, Client, Deal, or lightweight project_ref.
    'Overdue' is computed dynamically when status != 'Completed' and due_at < now.
    """
    PRIORITY_CHOICES = [
        ('Low', 'Low'),
        ('Medium', 'Medium'),
        ('High', 'High'),
        ('Urgent', 'Urgent'),
    ]

    STATUS_CHOICES = [
        ('Pending', 'Pending'),
        ('In Progress', 'In Progress'),
        ('Completed', 'Completed'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    title = models.CharField(max_length=255, db_index=True)
    description = models.TextField(blank=True, default='')
    due_at = models.DateTimeField(null=True, blank=True, db_index=True)
    priority = models.CharField(max_length=16, choices=PRIORITY_CHOICES, default='Medium', db_index=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='Pending', db_index=True)
    assignee = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_crm_tasks',
    )
    created_by = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_crm_tasks',
    )
    lead = models.ForeignKey(CRMLead, on_delete=models.SET_NULL, null=True, blank=True, related_name='tasks')
    client = models.ForeignKey(CRMClient, on_delete=models.SET_NULL, null=True, blank=True, related_name='tasks')
    deal = models.ForeignKey(CRMDeal, on_delete=models.SET_NULL, null=True, blank=True, related_name='tasks')
    outreach_prospect = models.ForeignKey(
        'OutreachProspect',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tasks',
    )
    outreach_campaign = models.ForeignKey(
        'OutreachCampaign',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tasks',
    )
    outreach_thread = models.ForeignKey(
        'OutreachEmailThread',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tasks',
    )
    project_ref = models.CharField(max_length=64, blank=True, default='')
    due_timezone = models.CharField(max_length=64, blank=True, default='Asia/Karachi')
    reminder_at = models.DateTimeField(null=True, blank=True, db_index=True)
    overdue_notified_at = models.DateTimeField(null=True, blank=True)
    manual_next_step = models.CharField(max_length=255, blank=True, default='')
    completed_at = models.DateTimeField(null=True, blank=True)
    reminder_notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['status', 'due_at', '-created_at']
        verbose_name = 'CRM Task'
        verbose_name_plural = 'CRM Tasks'
        indexes = [
            Index(fields=['status', 'due_at']),
            Index(fields=['assignee', 'status', 'due_at']),
            Index(fields=['priority', 'due_at']),
        ]

    @property
    def is_overdue(self):
        from django.utils import timezone
        return self.status != 'Completed' and self.due_at is not None and self.due_at < timezone.now()

    def __str__(self):
        return f"{self.title} ({self.status})"


class CRMNotification(models.Model):
    """
    In-app notification strictly scoped to a single recipient user.
    Uses UniqueConstraint(recipient, dedupe_key) to prevent duplicate delivery
    for repeated events. Only generated for events that actually occurred.
    """
    EVENT_TYPE_CHOICES = [
        ('new_inquiry', 'New Inquiry'),
        ('consultation_booked', 'Consultation Booked'),
        ('incoming_email', 'Incoming Email'),
        ('payment_received', 'Payment Received'),
        ('overdue_invoice', 'Overdue Invoice'),
        ('approaching_task_deadline', 'Approaching Task Deadline'),
        ('automation_failure', 'Automation Failure'),
        ('new_reply', 'New Reply'),
        ('needs_attention', 'Needs Attention'),
        ('delivery_failure', 'Delivery Failure'),
        ('sequence_paused', 'Sequence Paused'),
        ('meeting_booked', 'Meeting Booked'),
        ('task_overdue', 'Task Overdue'),
    ]

    SEVERITY_CHOICES = [
        ('info', 'Info'),
        ('success', 'Success'),
        ('warning', 'Warning'),
        ('error', 'Error'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    recipient = models.ForeignKey(
        'auth.User',
        on_delete=models.CASCADE,
        related_name='crm_notifications',
    )
    event_type = models.CharField(max_length=40, choices=EVENT_TYPE_CHOICES, db_index=True)
    title = models.CharField(max_length=200)
    message = models.TextField(blank=True, default='')
    severity = models.CharField(max_length=16, choices=SEVERITY_CHOICES, default='info')
    related_type = models.CharField(max_length=32, blank=True, default='')
    related_id = models.CharField(max_length=64, blank=True, default='')
    link_path = models.CharField(max_length=255, blank=True, default='')
    dedupe_key = models.CharField(max_length=160, null=True, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Notification'
        verbose_name_plural = 'CRM Notifications'
        indexes = [
            Index(fields=['recipient', 'is_read', 'created_at']),
            Index(fields=['event_type', 'created_at']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['recipient', 'dedupe_key'],
                name='unique_recipient_notification_dedupe',
            ),
        ]

    def __str__(self):
        return f"[{self.event_type}] -> {self.recipient_id}: {self.title}"


class Service(models.Model):
    id = models.CharField(max_length=64, primary_key=True)
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=128, default='Engineering')
    description = models.TextField()
    bullets = models.JSONField(default=list, help_text="List of feature bullet strings")
    active = models.BooleanField(default=True)
    order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'title']
        verbose_name = 'Service'
        verbose_name_plural = 'Services'
        indexes = [
            Index(fields=['active', 'order']),
            Index(fields=['category', 'active']),
        ]

    def __str__(self):
        return self.title


class PortfolioItem(models.Model):
    id = models.CharField(max_length=64, primary_key=True)
    title = models.CharField(max_length=255)
    client = models.CharField(max_length=255, default='Confidential Client')
    category = models.CharField(max_length=128)
    metric = models.CharField(max_length=255)
    accuracy = models.CharField(max_length=128, blank=True, default='')
    description = models.TextField()
    tags = models.JSONField(default=list, help_text="List of technology tags")
    link = models.CharField(max_length=255, default='/case-studies')
    featured = models.BooleanField(default=True)
    order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'created_at']
        verbose_name = 'Portfolio Case Study'
        verbose_name_plural = 'Portfolio Case Studies'
        indexes = [
            Index(fields=['featured', 'order']),
            Index(fields=['category', 'featured']),
        ]

    def __str__(self):
        return self.title


class TeamMember(models.Model):
    id = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=255)
    role = models.CharField(max_length=255)
    department = models.CharField(max_length=128)
    status = models.CharField(max_length=32, default='Active')
    email = models.EmailField(blank=True, default='')
    avatar = models.CharField(max_length=255, blank=True, default='')
    skills = models.JSONField(default=list, help_text="List of technical skills")
    order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'name']
        verbose_name = 'Team Member'
        verbose_name_plural = 'Team Members'
        indexes = [
            Index(fields=['status', 'order']),
            Index(fields=['department']),
        ]

    def __str__(self):
        return f"{self.name} ({self.role})"


class CRMProject(models.Model):
    """
    Internal CRM client delivery project — kept strictly separate from public
    PortfolioItem case studies so internal budgets, deadlines, deals, and uploaded
    files never leak to the public portfolio API. Optionally links to PortfolioItem.
    """
    STATUS_CHOICES = [
        ('Planned', 'Planned'),
        ('Active', 'Active'),
        ('On Hold', 'On Hold'),
        ('Completed', 'Completed'),
        ('Delivered', 'Delivered'),
        ('Cancelled', 'Cancelled'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    name = models.CharField(max_length=255, db_index=True)
    description = models.TextField(blank=True, default='')
    client = models.ForeignKey(
        CRMClient,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='projects',
    )
    originating_deal = models.ForeignKey(
        CRMDeal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='projects',
    )
    originating_proposal = models.ForeignKey(
        CRMProposal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='projects',
    )
    portfolio_item = models.OneToOneField(
        PortfolioItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='crm_project',
    )
    category = models.CharField(max_length=128, blank=True, default='', db_index=True)
    budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CRMDeal.CURRENCY_CHOICES, default='USD')
    start_date = models.DateField(null=True, blank=True)
    deadline = models.DateField(null=True, blank=True, db_index=True)
    delivery_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='Planned', db_index=True)
    progress = models.PositiveSmallIntegerField(default=0)
    assigned_member = models.ForeignKey(
        TeamMember,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_crm_projects',
    )
    owner_user = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_crm_projects',
    )
    external_links = models.JSONField(default=list, blank=True)
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Project'
        verbose_name_plural = 'CRM Projects'
        indexes = [
            Index(fields=['status', 'deadline']),
            Index(fields=['client', 'status']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(progress__gte=0) & Q(progress__lte=100),
                name='crm_project_progress_0_100',
            ),
            CheckConstraint(
                condition=Q(budget__gte=0) | Q(budget__isnull=True),
                name='crm_project_non_negative_budget',
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.status} - {self.progress}%)"


class CRMProjectActivity(models.Model):
    """Append-only activity history ledger for internal CRM projects."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    project = models.ForeignKey(CRMProject, on_delete=models.CASCADE, related_name='activities')
    action = models.CharField(max_length=64, db_index=True)
    summary = models.TextField()
    actor = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Project Activity'
        verbose_name_plural = 'CRM Project Activities'
        indexes = [
            Index(fields=['project', 'created_at']),
        ]

    def __str__(self):
        return f"[{self.project_id}] {self.action} by {self.actor}"


class CRMProjectFile(models.Model):
    """
    Protected internal file attachment for a CRMProject.
    Stored under SECURE_MEDIA_ROOT/crm_projects/ with UUID filename and served
    exclusively through permission-checked download endpoint with hardened headers.
    """
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    project = models.ForeignKey(CRMProject, on_delete=models.CASCADE, related_name='files')
    original_name = models.CharField(max_length=255)
    stored_filename = models.CharField(max_length=128, unique=True)
    content_type = models.CharField(max_length=128)
    size_bytes = models.PositiveIntegerField(default=0)
    uploaded_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Project File'
        verbose_name_plural = 'CRM Project Files'

    def __str__(self):
        return f"{self.original_name} ({self.project_id})"


class CRMInvoice(models.Model):
    """
    Internal CRM invoice for record-keeping and manual payment tracking.
    NO payment gateway or card credentials are stored.
    All monetary totals are computed server-side using Decimal arithmetic (ROUND_HALF_UP).
    """
    STATUS_CHOICES = [
        ('Draft', 'Draft'),
        ('Sent', 'Sent'),
        ('Unpaid', 'Unpaid'),
        ('Partially Paid', 'Partially Paid'),
        ('Paid', 'Paid'),
        ('Overdue', 'Overdue'),
        ('Cancelled', 'Cancelled'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    invoice_number = models.CharField(max_length=64, unique=True, db_index=True)
    client = models.ForeignKey(
        CRMClient,
        on_delete=models.PROTECT,
        related_name='invoices',
    )
    project = models.ForeignKey(
        CRMProject,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='invoices',
    )
    deal = models.ForeignKey(
        CRMDeal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='invoices',
    )
    issue_date = models.DateField(db_index=True)
    due_date = models.DateField(db_index=True)
    currency = models.CharField(max_length=3, choices=CRMDeal.CURRENCY_CHOICES, default='USD')
    line_items = models.JSONField(default=list, blank=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='Draft', db_index=True)
    recipient_email = models.EmailField(blank=True, default='')
    notes = models.TextField(blank=True, default='')
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.CharField(max_length=128, blank=True, default='')
    last_send_error = models.TextField(blank=True, default='')
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_reason = models.CharField(max_length=255, blank=True, default='')
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-issue_date', '-created_at']
        verbose_name = 'CRM Invoice'
        verbose_name_plural = 'CRM Invoices'
        indexes = [
            Index(fields=['status', 'due_date']),
            Index(fields=['client', 'status']),
        ]
        constraints = [
            CheckConstraint(condition=Q(subtotal__gte=0), name='crm_invoice_non_neg_subtotal'),
            CheckConstraint(condition=Q(total__gte=0), name='crm_invoice_non_neg_total'),
            CheckConstraint(condition=Q(paid_amount__gte=0), name='crm_invoice_non_neg_paid'),
            CheckConstraint(condition=Q(balance__gte=0), name='crm_invoice_non_neg_balance'),
            CheckConstraint(
                condition=Q(discount_percent__gte=0) & Q(discount_percent__lte=100),
                name='crm_invoice_discount_pct_0_100',
            ),
            CheckConstraint(
                condition=Q(tax_percent__gte=0) & Q(tax_percent__lte=100),
                name='crm_invoice_tax_pct_0_100',
            ),
        ]

    def __str__(self):
        return f"{self.invoice_number} ({self.currency} {self.total} - {self.status})"


class CRMPayment(models.Model):
    """
    Authorized manual payment record against a CRMInvoice.
    Never stores credit/debit card numbers, CVVs, or banking passwords.
    """
    METHOD_CHOICES = [
        ('Bank Transfer (SWIFT)', 'Bank Transfer (SWIFT)'),
        ('Bank Transfer (ACH)', 'Bank Transfer (ACH)'),
        ('Wire Transfer', 'Wire Transfer'),
        ('Local Bank Transfer', 'Local Bank Transfer'),
        ('Check', 'Check'),
        ('Cash', 'Cash'),
        ('Other', 'Other'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    invoice = models.ForeignKey(CRMInvoice, on_delete=models.PROTECT, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField(db_index=True)
    method = models.CharField(max_length=64, choices=METHOD_CHOICES, default='Bank Transfer (SWIFT)')
    reference = models.CharField(max_length=128, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    recorded_by = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='recorded_crm_payments',
    )
    recorded_by_username = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-payment_date', '-created_at']
        verbose_name = 'CRM Payment'
        verbose_name_plural = 'CRM Payments'
        constraints = [
            CheckConstraint(condition=Q(amount__gt=0), name='crm_payment_positive_amount'),
        ]

    def __str__(self):
        return f"{self.invoice.invoice_number}: {self.invoice.currency} {self.amount} ({self.method})"


class CRMInvoiceActivity(models.Model):
    """Append-only activity history ledger for invoices and recorded payments."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    invoice = models.ForeignKey(CRMInvoice, on_delete=models.CASCADE, related_name='activities')
    action = models.CharField(max_length=64, db_index=True)
    summary = models.TextField()
    actor = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Invoice Activity'
        verbose_name_plural = 'CRM Invoice Activities'
        indexes = [
            Index(fields=['invoice', 'created_at']),
        ]

    def __str__(self):
        return f"[{self.invoice_id}] {self.action} by {self.actor}"


class CRMAutomationWorkflow(models.Model):
    """
    Safe, declarative database-driven CRM automation workflow.
    NO arbitrary code execution or user-supplied scripts allowed.
    """
    TRIGGER_CHOICES = [
        ('inquiry_created', 'New website inquiry'),
        ('proposal_sent', 'Proposal sent'),
        ('consultation_booked', 'Consultation booked'),
        ('deal_won', 'Deal won'),
        ('invoice_due_overdue', 'Invoice due / overdue'),
        ('task_approaching_deadline', 'Task approaching deadline'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True, default='')
    trigger_event = models.CharField(max_length=48, choices=TRIGGER_CHOICES, db_index=True)
    is_enabled = models.BooleanField(default=True, db_index=True)
    is_system = models.BooleanField(default=False)
    requires_integration = models.CharField(max_length=64, blank=True, default='')
    conditions = models.JSONField(default=list, blank=True)
    actions = models.JSONField(default=list, blank=True)
    delay_minutes = models.IntegerField(default=0)
    respect_business_hours = models.BooleanField(default=False)
    business_hours_start = models.IntegerField(default=9)
    business_hours_end = models.IntegerField(default=18)
    business_days = models.JSONField(default=list, blank=True)
    max_retries = models.IntegerField(default=3)
    created_by = models.CharField(max_length=128, default='System')
    updated_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['trigger_event', 'name']
        verbose_name = 'CRM Automation Workflow'
        verbose_name_plural = 'CRM Automation Workflows'
        indexes = [
            Index(fields=['trigger_event', 'is_enabled']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(delay_minutes__gte=0) & Q(delay_minutes__lte=43200),
                name='crm_auto_delay_range',
            ),
            CheckConstraint(
                condition=Q(max_retries__gte=0) & Q(max_retries__lte=10),
                name='crm_auto_max_retries_range',
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.trigger_event}, enabled={self.is_enabled})"


class CRMAutomationRun(models.Model):
    """
    Database-backed execution queue & immutable audit log for CRM workflows.
    Provides idempotency, retry backoff, dead-letter state, and loop protection.
    """
    STATUS_CHOICES = [
        ('queued', 'Queued'),
        ('running', 'Running'),
        ('completed', 'Completed'),
        ('skipped', 'Skipped'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
        ('dead_letter', 'Dead Letter'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    workflow = models.ForeignKey(CRMAutomationWorkflow, on_delete=models.CASCADE, related_name='runs')
    trigger_event = models.CharField(max_length=48, db_index=True)
    entity_type = models.CharField(max_length=32, db_index=True)
    entity_id = models.CharField(max_length=64, db_index=True)
    idempotency_key = models.CharField(max_length=180, db_index=True)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='queued', db_index=True)
    scheduled_for = models.DateTimeField(db_index=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    attempt_count = models.IntegerField(default=0)
    max_retries = models.IntegerField(default=3)
    depth = models.IntegerField(default=0)
    origin = models.CharField(max_length=64, default='event')
    action_results = models.JSONField(default=list, blank=True)
    error_message = models.TextField(blank=True, default='')
    cancel_reason = models.CharField(max_length=255, blank=True, default='')
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'CRM Automation Run'
        verbose_name_plural = 'CRM Automation Runs'
        indexes = [
            Index(fields=['status', 'scheduled_for']),
            Index(fields=['status', 'next_attempt_at']),
            Index(fields=['entity_type', 'entity_id', 'status']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['workflow', 'idempotency_key'],
                name='unique_workflow_run_idempotency',
            ),
        ]

    def __str__(self):
        return f"[{self.status}] {self.workflow_id} -> {self.entity_type}:{self.entity_id}"


class SiteSetting(models.Model):
    key = models.CharField(max_length=128, primary_key=True)
    value = models.JSONField(default=dict)
    description = models.TextField(blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Site Setting'
        verbose_name_plural = 'Site Settings'

    def __str__(self):
        return self.key


class AuditLog(models.Model):
    """
    Immutable audit ledger for compliance, traceability, and forensic investigations.
    Modifications or deletions are strictly blocked at the application and DB level.
    """
    action = models.CharField(max_length=128, db_index=True)
    details = models.TextField()
    user = models.CharField(max_length=128, default='Admin', db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Audit Log'
        verbose_name_plural = 'Audit Logs'
        indexes = [
            Index(fields=['action', 'timestamp']),
            Index(fields=['user', 'timestamp']),
            Index(fields=['timestamp']),
        ]

    def delete(self, *args, **kwargs):
        raise PermissionError("Security Rule Violation: Audit logs are append-only and cannot be deleted.")

    def __str__(self):
        return f"[{self.timestamp.strftime('%Y-%m-%d %H:%M')}] {self.user}: {self.action}"


class NewsletterSubscriber(models.Model):
    email = models.EmailField(unique=True, db_index=True)
    source = models.CharField(max_length=128, default='Footer Newsletter')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Newsletter Subscriber'
        verbose_name_plural = 'Newsletter Subscribers'
        indexes = [
            Index(fields=['created_at']),
            Index(fields=['source', 'created_at']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(email__contains='@'),
                name='valid_newsletter_email_format'
            ),
        ]

    def __str__(self):
        return self.email


# ==============================================================================
# Crash Reporting from Day One
# ==============================================================================
class CrashReport(models.Model):
    """
    Centralized crash report telemetry for both frontend unhandled exceptions
    and backend unhandled server errors.
    """
    SEVERITY_CHOICES = [
        ('critical', 'Critical (App Crash / Whitescreen)'),
        ('error', 'Error (Failed API / Unhandled Rejection)'),
        ('warning', 'Warning (Degraded Performance / Soft Failure)'),
    ]

    id = models.CharField(max_length=64, primary_key=True, default=uuid.uuid4, editable=False)
    incident_id = models.CharField(max_length=64, db_index=True, help_text="User-facing incident reference")
    error_message = models.TextField()
    stack_trace = models.TextField(blank=True, default='')
    component_stack = models.TextField(blank=True, default='')
    severity = models.CharField(max_length=16, choices=SEVERITY_CHOICES, default='error', db_index=True)
    app_version = models.CharField(max_length=32, default='1.0.0', db_index=True)
    url = models.CharField(max_length=512, blank=True, default='')
    user_agent = models.CharField(max_length=512, blank=True, default='')
    viewport = models.CharField(max_length=64, blank=True, default='')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Crash Incident Report'
        verbose_name_plural = 'Crash Incident Reports'
        indexes = [
            Index(fields=['severity', 'created_at']),
            Index(fields=['incident_id']),
        ]

    def __str__(self):
        return f"[{self.severity.upper()}] Incident #{self.incident_id}: {self.error_message[:60]}"


# ==============================================================================
# Remote App Version Control & Force Update Management
# ==============================================================================
class AppVersion(models.Model):
    """
    Controls dynamic remote versioning, force-update screens, and security releases.
    """
    platform = models.CharField(max_length=32, primary_key=True, default='web') # 'web', 'android', 'ios'
    current_version = models.CharField(max_length=32, default='2.4.0', help_text="Latest available release version")
    min_supported_version = models.CharField(max_length=32, default='2.0.0', help_text="Minimum allowed client version before forcing an update")
    force_update = models.BooleanField(default=False, help_text="When True, blocks access until updated")
    update_title = models.CharField(max_length=255, default='Mandatory Platform Update')
    update_message = models.TextField(default='A critical security and architectural update is required to continue using BrixelLabs.')
    release_notes = models.JSONField(default=list, help_text="List of bullet highlights for the new version")
    download_url = models.CharField(max_length=512, blank=True, default='/')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'App Version & Force Update Config'
        verbose_name_plural = 'App Version & Force Update Configs'

    def __str__(self):
        return f"{self.platform.upper()} (Current: {self.current_version}, Min: {self.min_supported_version}, Force: {self.force_update})"


# ==============================================================================
# Two-Factor Authentication (2FA / TOTP)
# ==============================================================================
class Admin2FA(models.Model):
    user = models.OneToOneField('auth.User', on_delete=models.CASCADE, related_name='two_factor')
    secret_key = models.CharField(max_length=64, help_text="Base32 TOTP Secret")
    is_enabled = models.BooleanField(default=False)
    backup_codes = models.JSONField(default=list, help_text="List of SHA-256 hashed single-use recovery codes")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Admin 2FA Configuration'
        verbose_name_plural = 'Admin 2FA Configurations'

    def __str__(self):
        return f"2FA for {self.user.username} (Enabled: {self.is_enabled})"


# ==============================================================================
# Outreach Data Foundation (Additive — linked to existing CRM models)
# Zero parallel Lead, Client, EmailTemplate, or Task copies.
# ==============================================================================
class OutreachCompany(models.Model):
    """
    Normalized company/account metadata shared across outreach prospects.
    Optionally links to an existing CRMClient when converted/matched.
    """
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    name = models.CharField(max_length=255, db_index=True)
    name_normalized = models.CharField(max_length=255, db_index=True)
    domain = models.CharField(max_length=255, blank=True, default='')
    domain_normalized = models.CharField(max_length=255, blank=True, default='', db_index=True)
    website = models.CharField(max_length=255, blank=True, default='')
    industry = models.CharField(max_length=128, blank=True, default='', db_index=True)
    country = models.CharField(max_length=128, blank=True, default='')
    size_range = models.CharField(max_length=64, blank=True, default='')
    linkedin_url = models.CharField(max_length=255, blank=True, default='')
    owner = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_outreach_companies',
    )
    linked_client = models.ForeignKey(
        CRMClient,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='outreach_companies',
    )
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Outreach Company'
        verbose_name_plural = 'Outreach Companies'
        indexes = [
            Index(fields=['name_normalized', 'country']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['domain_normalized'],
                condition=~Q(domain_normalized=''),
                name='unique_outreach_company_domain_when_set',
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        from .outreach_utils import normalize_company_name, normalize_domain
        self.name = str(self.name or '').strip()
        if not self.name:
            raise ValidationError({'name': 'Company name is required.'})
        self.name_normalized = normalize_company_name(self.name)
        self.domain_normalized = normalize_domain(self.domain or self.website)

    def save(self, *args, **kwargs):
        from .outreach_utils import normalize_company_name, normalize_domain
        if not self.id:
            self.id = f"ocom-{uuid.uuid4().hex[:10]}"
        self.name = str(self.name or '').strip()
        self.name_normalized = normalize_company_name(self.name)
        self.domain_normalized = normalize_domain(self.domain or self.website)
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.domain_normalized or 'no-domain'})"


class OutreachProspect(models.Model):
    """
    Cold/outbound prospect kept strictly separate from Inquiry & CRMLead until
    qualified/converted. Links via OneToOne/FK to existing CRMLead, CRMClient,
    and Inquiry models — never creates parallel copies.
    """
    STAGE_CHOICES = [
        # Primary Outreach lifecycle stages (non-linear transitions allowed)
        ('New Prospect', 'New Prospect'),
        ('First Outreach', 'First Outreach'),
        ('Waiting', 'Waiting'),
        ('Reply Received', 'Reply Received'),
        ('Needs Attention', 'Needs Attention'),
        ('Qualified', 'Qualified'),
        # Exception states
        ('Not Interested', 'Not Interested'),
        ('Unsubscribed', 'Unsubscribed'),
        ('Bounced', 'Bounced'),
        ('Invalid Address', 'Invalid Address'),
        ('Archived', 'Archived'),
        # Legacy aliases kept for backward compatibility (canonicalized by outreach_stages.py)
        ('New', 'New'),
        ('Researching', 'Researching'),
        ('Contacted', 'Contacted'),
        ('Engaged', 'Engaged'),
        ('Replied', 'Replied'),
        ('Unqualified', 'Unqualified'),
        ('Converted', 'Converted'),
    ]

    PRIORITY_CHOICES = Inquiry.PRIORITY_CHOICES

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    email = models.EmailField()
    email_normalized = models.EmailField(unique=True, db_index=True)
    first_name = models.CharField(max_length=128, blank=True, default='')
    last_name = models.CharField(max_length=128, blank=True, default='')
    full_name = models.CharField(max_length=255, db_index=True)
    role_title = models.CharField(max_length=160, blank=True, default='')
    phone = models.CharField(max_length=64, blank=True, default='')
    country = models.CharField(max_length=128, blank=True, default='')
    linkedin_url = models.CharField(max_length=255, blank=True, default='')
    company = models.ForeignKey(
        OutreachCompany,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prospects',
    )
    company_name = models.CharField(max_length=255, blank=True, default='', db_index=True)
    source = models.CharField(max_length=128, blank=True, default='Manual Entry', db_index=True)
    stage = models.CharField(max_length=32, choices=STAGE_CHOICES, default='New Prospect', db_index=True)
    stage_reason = models.CharField(max_length=255, blank=True, default='')
    stage_changed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    stage_changed_by = models.CharField(max_length=128, blank=True, default='')
    attention_reason = models.CharField(max_length=255, blank=True, default='')
    delivery_blocked = models.BooleanField(default=False, db_index=True)
    delivery_blocked_reason = models.CharField(max_length=255, blank=True, default='')
    priority = models.CharField(max_length=16, choices=PRIORITY_CHOICES, default='Medium', db_index=True)
    tags = models.JSONField(default=list, blank=True)
    next_action = models.CharField(max_length=255, blank=True, default='')
    next_action_at = models.DateTimeField(null=True, blank=True, db_index=True)
    service_fit = models.CharField(max_length=255, blank=True, default='')
    score = models.PositiveSmallIntegerField(default=0)
    notes = models.TextField(blank=True, default='')
    is_archived = models.BooleanField(default=False, db_index=True)
    archived_at = models.DateTimeField(null=True, blank=True, db_index=True)
    archived_by = models.CharField(max_length=128, blank=True, default='')
    owner = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_outreach_prospects',
    )
    linked_lead = models.OneToOneField(
        CRMLead,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='outreach_prospect',
    )
    linked_client = models.ForeignKey(
        CRMClient,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='outreach_prospects',
    )
    matched_inquiry = models.ForeignKey(
        Inquiry,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='outreach_prospects',
    )
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Outreach Prospect'
        verbose_name_plural = 'Outreach Prospects'
        indexes = [
            Index(fields=['stage', 'priority', 'created_at']),
            Index(fields=['owner', 'stage']),
            Index(fields=['next_action_at', 'stage']),
            Index(fields=['source', 'created_at']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(email_normalized__contains='@'),
                name='valid_outreach_prospect_email',
            ),
            CheckConstraint(
                condition=Q(score__lte=100),
                name='outreach_prospect_score_0_100',
            ),
        ]

    def clean(self):
        from .outreach_utils import normalize_email, normalize_tags
        norm = normalize_email(self.email)
        self.email = norm
        self.email_normalized = norm
        self.first_name = str(self.first_name or '').strip()
        self.last_name = str(self.last_name or '').strip()
        if not str(self.full_name or '').strip():
            self.full_name = f"{self.first_name} {self.last_name}".strip() or norm.split('@')[0]
        else:
            self.full_name = str(self.full_name).strip()
        if self.company_id and not str(self.company_name or '').strip():
            self.company_name = self.company.name
        self.tags = normalize_tags(self.tags)

    def save(self, *args, **kwargs):
        from .outreach_utils import normalize_email, normalize_tags
        if not self.id:
            self.id = f"oprs-{uuid.uuid4().hex[:10]}"
        norm = normalize_email(self.email)
        self.email = norm
        self.email_normalized = norm
        self.first_name = str(self.first_name or '').strip()
        self.last_name = str(self.last_name or '').strip()
        if not str(self.full_name or '').strip():
            self.full_name = f"{self.first_name} {self.last_name}".strip() or norm.split('@')[0]
        else:
            self.full_name = str(self.full_name).strip()
        if self.company_id and not str(self.company_name or '').strip():
            self.company_name = self.company.name
        self.tags = normalize_tags(self.tags)
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} <{self.email_normalized}> ({self.stage})"


class OutreachCampaign(models.Model):
    """Outreach campaign container with safe sending limits, window, and stop rules."""
    STATUS_CHOICES = [
        ('Draft', 'Draft'),
        ('Pending Approval', 'Pending Approval'),
        ('Approved', 'Approved'),
        ('Active', 'Active'),
        ('Paused', 'Paused'),
        ('Stopped', 'Stopped'),
        ('Completed', 'Completed'),
        ('Archived', 'Archived'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    name = models.CharField(max_length=160, db_index=True)
    objective = models.CharField(max_length=255, blank=True, default='')
    description = models.TextField(blank=True, default='')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='Draft', db_index=True)
    audience_filters = models.JSONField(default=dict, blank=True)
    email_template = models.ForeignKey(
        CRMEmailTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='outreach_campaigns',
    )
    subject_template = models.CharField(max_length=255, blank=True, default='')
    body_template = models.TextField(blank=True, default='')
    daily_send_cap = models.PositiveIntegerField(default=25)
    per_account_rate_per_hour = models.PositiveIntegerField(default=15)
    min_gap_seconds = models.PositiveIntegerField(default=60)
    send_window_start = models.PositiveSmallIntegerField(default=9)
    send_window_end = models.PositiveSmallIntegerField(default=18)
    timezone = models.CharField(max_length=64, default='Asia/Karachi')
    sending_days = models.JSONField(default=list, blank=True)
    sender_name = models.CharField(max_length=128, blank=True, default='')
    sender_email = models.EmailField(blank=True, default='')
    track_opens = models.BooleanField(default=False)
    track_clicks = models.BooleanField(default=False)
    stop_on_reply = models.BooleanField(default=True)
    stop_on_bounce = models.BooleanField(default=True)
    require_manual_approval = models.BooleanField(default=True)
    kill_switch_active = models.BooleanField(default=False, db_index=True)
    approved_by = models.CharField(max_length=128, blank=True, default='')
    approved_at = models.DateTimeField(null=True, blank=True)
    production_approval_note = models.CharField(max_length=255, blank=True, default='')
    paused_at = models.DateTimeField(null=True, blank=True)
    stopped_by = models.CharField(max_length=128, blank=True, default='')
    stopped_at = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_outreach_campaigns',
    )
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Outreach Campaign'
        verbose_name_plural = 'Outreach Campaigns'
        indexes = [
            Index(fields=['status', 'created_at']),
            Index(fields=['owner', 'status']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(daily_send_cap__gte=1) & Q(daily_send_cap__lte=500),
                name='outreach_campaign_daily_cap_range',
            ),
            CheckConstraint(
                condition=Q(send_window_start__lte=23) & Q(send_window_end__lte=23),
                name='outreach_campaign_window_hours',
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        self.name = str(self.name or '').strip()
        if not self.name:
            raise ValidationError({'name': 'Campaign name is required.'})
        if self.send_window_end <= self.send_window_start:
            raise ValidationError({'send_window_end': 'Send window end hour must be after start hour.'})
        if self.sender_email:
            self.sender_email = str(self.sender_email).strip().lower()

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"ocmp-{uuid.uuid4().hex[:10]}"
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.status})"


class OutreachCampaignMember(models.Model):
    """Unique membership link between an OutreachCampaign and an OutreachProspect."""
    STATUS_CHOICES = [
        ('Active', 'Active'),
        ('Paused', 'Paused'),
        ('Replied', 'Replied'),
        ('Converted', 'Converted'),
        ('Removed', 'Removed'),
        ('Unsubscribed', 'Unsubscribed'),
        ('Bounced', 'Bounced'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    campaign = models.ForeignKey(OutreachCampaign, on_delete=models.CASCADE, related_name='members')
    prospect = models.ForeignKey(OutreachProspect, on_delete=models.PROTECT, related_name='campaign_memberships')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='Active', db_index=True)
    source = models.CharField(max_length=128, blank=True, default='Manual')
    added_by = models.CharField(max_length=128, default='System')
    added_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-added_at']
        verbose_name = 'Outreach Campaign Member'
        verbose_name_plural = 'Outreach Campaign Members'
        indexes = [
            Index(fields=['campaign', 'status']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['campaign', 'prospect'],
                name='unique_outreach_campaign_prospect',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"ocmm-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.campaign_id} <- {self.prospect_id} ({self.status})"


class OutreachSequence(models.Model):
    """Ordered multi-step outreach cadence optionally linked to a campaign."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    campaign = models.ForeignKey(
        OutreachCampaign,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sequences',
    )
    name = models.CharField(max_length=160, db_index=True)
    description = models.TextField(blank=True, default='')
    is_active = models.BooleanField(default=True, db_index=True)
    stop_on_reply = models.BooleanField(default=True)
    stop_on_bounce = models.BooleanField(default=True)
    owner = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_outreach_sequences',
    )
    version = models.PositiveIntegerField(default=1)
    enrollment_rules = models.JSONField(default=dict, blank=True)
    send_window_start = models.PositiveSmallIntegerField(default=9)
    send_window_end = models.PositiveSmallIntegerField(default=18)
    timezone = models.CharField(max_length=64, default='Asia/Karachi')
    sending_days = models.JSONField(default=list, blank=True)
    daily_limit = models.PositiveIntegerField(default=25)
    max_retries = models.PositiveSmallIntegerField(default=3)
    max_steps_per_run = models.PositiveSmallIntegerField(default=20)
    stop_on_unsubscribe = models.BooleanField(default=True)
    stop_on_invalid = models.BooleanField(default=True)
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Outreach Sequence'
        verbose_name_plural = 'Outreach Sequences'

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"oseq-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} (active={self.is_active})"


class OutreachSequenceStep(models.Model):
    """Single step inside an OutreachSequence; reuses CRMEmailTemplate when linked."""
    CHANNEL_CHOICES = [
        ('email', 'Email'),
        ('manual_call', 'Manual Call'),
        ('manual_whatsapp', 'Manual WhatsApp'),
        ('manual_linkedin', 'Manual LinkedIn'),
    ]

    STEP_TYPE_CHOICES = [
        ('send_email', 'Send Email'),
        ('wait_delay', 'Wait / Delay'),
        ('create_task', 'Create Task'),
        ('notify_owner', 'Notify Owner'),
        ('condition_branch', 'Condition / Branch'),
        ('end', 'End'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    sequence = models.ForeignKey(OutreachSequence, on_delete=models.CASCADE, related_name='steps')
    step_order = models.PositiveSmallIntegerField()
    step_type = models.CharField(max_length=24, choices=STEP_TYPE_CHOICES, default='send_email', db_index=True)
    label = models.CharField(max_length=160, blank=True, default='')
    channel = models.CharField(max_length=24, choices=CHANNEL_CHOICES, default='email')
    delay_days = models.PositiveIntegerField(default=0)
    delay_hours = models.PositiveIntegerField(default=0)
    config = models.JSONField(default=dict, blank=True)
    next_step_order = models.PositiveSmallIntegerField(null=True, blank=True)
    subject_template = models.CharField(max_length=255, blank=True, default='')
    body_template = models.TextField(blank=True, default='')
    email_template = models.ForeignKey(
        CRMEmailTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='outreach_steps',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sequence', 'step_order']
        verbose_name = 'Outreach Sequence Step'
        verbose_name_plural = 'Outreach Sequence Steps'
        constraints = [
            models.UniqueConstraint(
                fields=['sequence', 'step_order'],
                name='unique_outreach_sequence_step_order',
            ),
            CheckConstraint(
                condition=Q(step_order__gte=1),
                name='outreach_step_order_positive',
            ),
        ]

    def clean(self):
        from .outreach_campaigns_service import CampaignError, validate_template_safety
        from django.core.exceptions import ValidationError
        if self.subject_template or self.body_template:
            try:
                validate_template_safety(self.subject_template)
                validate_template_safety(self.body_template)
            except CampaignError as exc:
                raise ValidationError({'body_template': str(exc)})

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"ostp-{uuid.uuid4().hex[:10]}"
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.sequence_id} step {self.step_order} ({self.channel}, +{self.delay_days}d)"


class OutreachSequenceEnrollment(models.Model):
    """Per-prospect state machine inside an OutreachSequence."""
    STATUS_CHOICES = [
        ('Pending', 'Pending'),
        ('Active', 'Active'),
        ('Paused', 'Paused'),
        ('Replied', 'Replied'),
        ('Completed', 'Completed'),
        ('Stopped', 'Stopped'),
        ('Bounced', 'Bounced'),
        ('Unsubscribed', 'Unsubscribed'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    sequence = models.ForeignKey(OutreachSequence, on_delete=models.PROTECT, related_name='enrollments')
    campaign = models.ForeignKey(
        OutreachCampaign,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='enrollments',
    )
    prospect = models.ForeignKey(OutreachProspect, on_delete=models.PROTECT, related_name='sequence_enrollments')
    current_step_order = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='Pending', db_index=True)
    next_send_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_step_sent_at = models.DateTimeField(null=True, blank=True)
    stopped_reason = models.CharField(max_length=255, blank=True, default='')
    sequence_version = models.PositiveIntegerField(default=1)
    retry_count = models.PositiveSmallIntegerField(default=0)
    execution_count = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True, default='')
    enrolled_by = models.CharField(max_length=128, default='System')
    enrolled_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-enrolled_at']
        verbose_name = 'Outreach Sequence Enrollment'
        verbose_name_plural = 'Outreach Sequence Enrollments'
        indexes = [
            Index(fields=['status', 'next_send_at']),
            Index(fields=['campaign', 'status']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['sequence', 'prospect'],
                name='unique_outreach_sequence_prospect',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"oenr-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.sequence_id} <- {self.prospect_id} ({self.status} @ step {self.current_step_order})"


class OutreachEmailThread(models.Model):
    """Email thread container tracking provider thread IDs, inbox triage, and linked CRM records."""
    CLASSIFICATION_CHOICES = [
        ('Unclassified', 'Unclassified'),
        ('Interested', 'Interested'),
        ('Not Interested', 'Not Interested'),
        ('Question', 'Question'),
        ('Out of Office', 'Out of Office'),
        ('Unsubscribe', 'Unsubscribe'),
        ('Bounce/Delivery Notice', 'Bounce/Delivery Notice'),
        ('Other', 'Other'),
    ]

    CLASSIFICATION_SOURCE_CHOICES = [
        ('none', 'None'),
        ('rule', 'Rule-Based'),
        ('ai', 'AI Suggestion'),
        ('human', 'Human Verified'),
    ]

    RESOLUTION_STATUS_CHOICES = [
        ('linked', 'Linked'),
        ('suggested', 'Suggested Match'),
        ('ambiguous', 'Ambiguous — Review Required'),
        ('unmatched', 'Unmatched'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    provider = models.CharField(max_length=32, default='none', db_index=True)
    provider_thread_id = models.CharField(max_length=255, blank=True, default='', db_index=True)
    subject = models.CharField(max_length=255, blank=True, default='')
    snippet = models.CharField(max_length=280, blank=True, default='')
    primary_sender_email = models.CharField(max_length=255, blank=True, default='', db_index=True)
    primary_sender_name = models.CharField(max_length=255, blank=True, default='')
    prospect = models.ForeignKey(
        OutreachProspect,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='email_threads',
    )
    lead = models.ForeignKey(CRMLead, on_delete=models.SET_NULL, null=True, blank=True, related_name='outreach_threads')
    client = models.ForeignKey(CRMClient, on_delete=models.SET_NULL, null=True, blank=True, related_name='outreach_threads')
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_outreach_threads',
    )
    is_unread = models.BooleanField(default=True, db_index=True)
    is_archived = models.BooleanField(default=False, db_index=True)
    resolution_status = models.CharField(
        max_length=24,
        choices=RESOLUTION_STATUS_CHOICES,
        default='linked',
        db_index=True,
    )
    suggested_matches = models.JSONField(default=list, blank=True)
    classification = models.CharField(
        max_length=32,
        choices=CLASSIFICATION_CHOICES,
        default='Unclassified',
        db_index=True,
    )
    classification_source = models.CharField(
        max_length=16,
        choices=CLASSIFICATION_SOURCE_CHOICES,
        default='none',
    )
    classification_confidence = models.FloatField(null=True, blank=True)
    classification_needs_review = models.BooleanField(default=False, db_index=True)
    classification_reviewed_by = models.CharField(max_length=128, blank=True, default='')
    classification_reviewed_at = models.DateTimeField(null=True, blank=True)
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    message_count = models.PositiveIntegerField(default=0)
    has_reply = models.BooleanField(default=False, db_index=True)
    has_attachments = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-last_message_at', '-created_at']
        verbose_name = 'Outreach Email Thread'
        verbose_name_plural = 'Outreach Email Threads'
        indexes = [
            Index(fields=['is_archived', 'is_unread', 'last_message_at']),
            Index(fields=['classification', 'classification_needs_review']),
            Index(fields=['resolution_status', 'is_archived']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['provider', 'provider_thread_id'],
                condition=~Q(provider_thread_id=''),
                name='unique_outreach_provider_thread',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"othr-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Thread {self.id}: {self.subject[:50]}"


class OutreachEmailMessage(models.Model):
    """
    Outreach email metadata & delivery ledger (outbound and inbound reply refs).
    Kept separate from CRMEmailLog so outreach volume does not crowd 1:1 CRM mail,
    while allowing optional linkage to CRMEmailLog when shared.
    """
    DIRECTION_CHOICES = [
        ('outbound', 'Outbound'),
        ('inbound', 'Inbound'),
    ]

    MESSAGE_KIND_CHOICES = [
        ('email', 'Email'),
        ('reply', 'Reply'),
        ('forward', 'Forward'),
        ('bounce', 'Bounce Notice'),
    ]

    DELIVERY_STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('scheduled', 'Scheduled'),
        ('sending', 'Sending'),
        ('queued', 'Queued'),
        ('accepted', 'Accepted by Provider'),
        ('delivered', 'Delivered'),
        ('opened', 'Opened'),
        ('replied', 'Replied'),
        ('soft_bounced', 'Soft Bounced (Temporary)'),
        ('bounced', 'Bounced (Hard)'),
        ('complained', 'Spam Complaint'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
        ('suppressed', 'Suppressed'),
        ('not_configured', 'Not Configured'),
    ]

    FAILURE_TYPE_CHOICES = [
        ('none', 'None'),
        ('temporary', 'Temporary Failure'),
        ('hard_bounce', 'Hard Bounce'),
        ('suppressed', 'Suppressed / DNC'),
        ('invalid_address', 'Invalid Address'),
        ('permanent', 'Permanent Failure'),
        ('not_configured', 'Provider Not Configured'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    thread = models.ForeignKey(OutreachEmailThread, on_delete=models.CASCADE, related_name='messages')
    prospect = models.ForeignKey(
        OutreachProspect,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='email_messages',
    )
    campaign = models.ForeignKey(
        OutreachCampaign,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='email_messages',
    )
    enrollment = models.ForeignKey(
        OutreachSequenceEnrollment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='email_messages',
    )
    step = models.ForeignKey(
        OutreachSequenceStep,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='email_messages',
    )
    crm_email_log = models.ForeignKey(
        CRMEmailLog,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='outreach_messages',
    )
    direction = models.CharField(max_length=16, choices=DIRECTION_CHOICES, default='outbound', db_index=True)
    message_kind = models.CharField(max_length=16, choices=MESSAGE_KIND_CHOICES, default='email', db_index=True)
    sender_email = models.CharField(max_length=255, blank=True, default='')
    sender_name = models.CharField(max_length=255, blank=True, default='')
    recipient_email = models.EmailField()
    recipient_email_normalized = models.EmailField(db_index=True)
    subject = models.CharField(max_length=255)
    body_text = models.TextField(blank=True, default='')
    attachments_metadata = models.JSONField(default=list, blank=True)
    classification = models.CharField(
        max_length=32,
        choices=OutreachEmailThread.CLASSIFICATION_CHOICES,
        default='Unclassified',
    )
    classification_source = models.CharField(
        max_length=16,
        choices=OutreachEmailThread.CLASSIFICATION_SOURCE_CHOICES,
        default='none',
    )
    is_read = models.BooleanField(default=False, db_index=True)
    provider = models.CharField(max_length=32, default='none', db_index=True)
    provider_message_id = models.CharField(max_length=255, blank=True, default='', db_index=True)
    in_reply_to_message_id = models.CharField(max_length=255, blank=True, default='')
    delivery_status = models.CharField(max_length=24, choices=DELIVERY_STATUS_CHOICES, default='queued', db_index=True)
    status_evidence = models.CharField(max_length=255, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    sync_error = models.CharField(max_length=255, blank=True, default='')
    idempotency_key = models.CharField(max_length=180, null=True, blank=True, unique=True)
    sent_at = models.DateTimeField(null=True, blank=True, db_index=True)
    received_at = models.DateTimeField(null=True, blank=True, db_index=True)
    scheduled_for = models.DateTimeField(null=True, blank=True, db_index=True)
    schedule_timezone = models.CharField(max_length=64, blank=True, default='Asia/Karachi')
    failure_type = models.CharField(max_length=24, choices=FAILURE_TYPE_CHOICES, default='none', db_index=True)
    retry_count = models.PositiveSmallIntegerField(default=0)
    max_retries = models.PositiveSmallIntegerField(default=3)
    test_mode = models.BooleanField(default=False, db_index=True)
    original_recipient_email = models.CharField(max_length=255, blank=True, default='')
    approved_by = models.CharField(max_length=128, blank=True, default='')
    approved_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.CharField(max_length=128, blank=True, default='')
    cancelled_at = models.DateTimeField(null=True, blank=True)
    provider_status_raw = models.CharField(max_length=128, blank=True, default='')
    last_reconciled_at = models.DateTimeField(null=True, blank=True)
    send_attempts = models.JSONField(default=list, blank=True)
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Outreach Email Message'
        verbose_name_plural = 'Outreach Email Messages'
        indexes = [
            Index(fields=['direction', 'delivery_status', 'created_at']),
            Index(fields=['direction', 'delivery_status', 'scheduled_for']),
            Index(fields=['recipient_email_normalized', 'created_at']),
            Index(fields=['campaign', 'delivery_status']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['provider', 'provider_message_id'],
                condition=~Q(provider_message_id=''),
                name='unique_outreach_provider_message_id',
            ),
            CheckConstraint(
                condition=Q(recipient_email_normalized__contains='@'),
                name='valid_outreach_msg_recipient_email',
            ),
        ]

    def clean(self):
        from .outreach_utils import normalize_email
        norm = normalize_email(self.recipient_email)
        self.recipient_email = norm
        self.recipient_email_normalized = norm

    def save(self, *args, **kwargs):
        from .outreach_utils import normalize_email
        if not self.id:
            self.id = f"omsg-{uuid.uuid4().hex[:10]}"
        norm = normalize_email(self.recipient_email)
        self.recipient_email = norm
        self.recipient_email_normalized = norm
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.direction}/{self.delivery_status}] {self.subject[:40]} -> {self.recipient_email_normalized}"


class OutreachConsentRecord(models.Model):
    """Tracks lawful basis, consent status, source, and evidence for outreach compliance."""
    LAWFUL_BASIS_CHOICES = [
        ('legitimate_interest', 'Legitimate Interest'),
        ('explicit_opt_in', 'Explicit Opt-In'),
        ('existing_inquiry', 'Existing Inquiry'),
        ('existing_client', 'Existing Client'),
        ('manual_referral', 'Manual Referral'),
        ('unknown', 'Unknown'),
    ]

    CONSENT_STATUS_CHOICES = [
        ('granted', 'Granted'),
        ('implied', 'Implied'),
        ('pending', 'Pending'),
        ('withdrawn', 'Withdrawn'),
        ('denied', 'Denied'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    prospect = models.ForeignKey(
        OutreachProspect,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='consent_records',
    )
    email_normalized = models.EmailField(db_index=True)
    lawful_basis = models.CharField(max_length=32, choices=LAWFUL_BASIS_CHOICES, default='unknown', db_index=True)
    consent_status = models.CharField(max_length=24, choices=CONSENT_STATUS_CHOICES, default='pending', db_index=True)
    source = models.CharField(max_length=128, blank=True, default='')
    evidence_note = models.TextField(blank=True, default='')
    captured_by = models.CharField(max_length=128, default='System')
    captured_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-captured_at', '-created_at']
        verbose_name = 'Outreach Consent Record'
        verbose_name_plural = 'Outreach Consent Records'
        indexes = [
            Index(fields=['email_normalized', 'consent_status']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(email_normalized__contains='@'),
                name='valid_outreach_consent_email',
            ),
        ]

    def clean(self):
        from .outreach_utils import normalize_email
        self.email_normalized = normalize_email(self.email_normalized)

    def save(self, *args, **kwargs):
        from .outreach_utils import normalize_email
        if not self.id:
            self.id = f"ocns-{uuid.uuid4().hex[:10]}"
        self.email_normalized = normalize_email(self.email_normalized)
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.email_normalized}: {self.lawful_basis} ({self.consent_status})"


class OutreachSuppression(models.Model):
    """
    Persistent global Do-Not-Contact / unsubscribe / bounce suppression list.
    Checked synchronously before every outreach send across all campaigns.
    """
    REASON_CHOICES = [
        ('unsubscribed', 'Unsubscribed'),
        ('hard_bounce', 'Hard Bounce'),
        ('spam_complaint', 'Spam Complaint'),
        ('manual_dnc', 'Manual Do-Not-Contact'),
        ('existing_client_hold', 'Existing Client Hold'),
        ('gdpr_erasure', 'GDPR / CCPA Erasure'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    email_normalized = models.EmailField(unique=True, db_index=True)
    reason = models.CharField(max_length=32, choices=REASON_CHOICES, default='unsubscribed', db_index=True)
    source = models.CharField(max_length=128, blank=True, default='System')
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.TextField(blank=True, default='')
    prospect = models.ForeignKey(
        OutreachProspect,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='suppression_entries',
    )
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Outreach Suppression Entry'
        verbose_name_plural = 'Outreach Suppression List'
        indexes = [
            Index(fields=['is_active', 'reason']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(email_normalized__contains='@'),
                name='valid_outreach_suppression_email',
            ),
        ]

    def clean(self):
        from .outreach_utils import normalize_email
        self.email_normalized = normalize_email(self.email_normalized)

    def save(self, *args, **kwargs):
        from .outreach_utils import normalize_email
        if not self.id:
            self.id = f"osup-{uuid.uuid4().hex[:10]}"
        self.email_normalized = normalize_email(self.email_normalized)
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"SUPPRESSED({self.is_active}) {self.email_normalized} [{self.reason}]"


class OutreachWebhookEvent(models.Model):
    """Idempotent ledger for provider email/delivery/bounce/reply webhooks."""
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processed', 'Processed'),
        ('ignored_duplicate', 'Ignored Duplicate'),
        ('failed', 'Failed'),
        ('rejected_signature', 'Rejected Signature'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    provider = models.CharField(max_length=32, db_index=True)
    event_id = models.CharField(max_length=180, db_index=True)
    event_type = models.CharField(max_length=64, db_index=True)
    signature_verified = models.BooleanField(default=False, db_index=True)
    processing_status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='pending', db_index=True)
    payload_summary = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True, default='')
    related_message = models.ForeignKey(
        OutreachEmailMessage,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='webhook_events',
    )
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-received_at']
        verbose_name = 'Outreach Webhook Event'
        verbose_name_plural = 'Outreach Webhook Events'
        indexes = [
            Index(fields=['processing_status', 'received_at']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['provider', 'event_id'],
                name='unique_outreach_webhook_provider_event',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"owhk-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.provider}:{self.event_type}] {self.event_id} ({self.processing_status})"


class OutreachAuditEvent(models.Model):
    """Append-only audit trail for Outreach actions. Deletion is blocked."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    action = models.CharField(max_length=64, db_index=True)
    summary = models.TextField()
    actor = models.CharField(max_length=128, default='System', db_index=True)
    prospect = models.ForeignKey(
        OutreachProspect,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_events',
    )
    campaign = models.ForeignKey(
        OutreachCampaign,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_events',
    )
    sequence = models.ForeignKey(
        OutreachSequence,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_events',
    )
    lead = models.ForeignKey(
        CRMLead,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='outreach_audit_events',
    )
    client = models.ForeignKey(
        CRMClient,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='outreach_audit_events',
    )
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Outreach Audit Event'
        verbose_name_plural = 'Outreach Audit Events'
        indexes = [
            Index(fields=['action', 'created_at']),
            Index(fields=['prospect', 'created_at']),
            Index(fields=['campaign', 'created_at']),
        ]

    def delete(self, *args, **kwargs):
        raise PermissionError("Security Rule Violation: Outreach audit events are append-only and cannot be deleted.")

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"oaud-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.action}] {self.actor}: {self.summary[:50]}"


class OutreachStageHistory(models.Model):
    """Append-only stage & exception state history for every OutreachProspect change."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    prospect = models.ForeignKey(
        OutreachProspect,
        on_delete=models.CASCADE,
        related_name='stage_history',
    )
    from_stage = models.CharField(max_length=32, blank=True, default='')
    to_stage = models.CharField(max_length=32, db_index=True)
    reason = models.CharField(max_length=255, blank=True, default='')
    next_action = models.CharField(max_length=255, blank=True, default='')
    source = models.CharField(max_length=48, default='manual', db_index=True)
    actor = models.CharField(max_length=128, default='System', db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Outreach Stage History'
        verbose_name_plural = 'Outreach Stage History Entries'
        indexes = [
            Index(fields=['prospect', 'created_at']),
            Index(fields=['to_stage', 'created_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"ostg-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError('OutreachStageHistory records are append-only and cannot be deleted.')

    def __str__(self):
        return f"{self.prospect_id}: {self.from_stage or '-'} -> {self.to_stage} ({self.actor})"


class OutreachSequenceExecutionLog(models.Model):
    """Append-only execution log for sequence runs (with idempotency_key guard)."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    sequence = models.ForeignKey(OutreachSequence, on_delete=models.CASCADE, related_name='execution_logs')
    enrollment = models.ForeignKey(OutreachSequenceEnrollment, on_delete=models.CASCADE, related_name='execution_logs')
    step = models.ForeignKey(OutreachSequenceStep, on_delete=models.SET_NULL, null=True, blank=True, related_name='execution_logs')
    prospect = models.ForeignKey(OutreachProspect, on_delete=models.SET_NULL, null=True, blank=True, related_name='sequence_execution_logs')
    step_order = models.PositiveSmallIntegerField(default=0)
    step_type = models.CharField(max_length=24, blank=True, default='')
    outcome = models.CharField(max_length=32, db_index=True)
    detail = models.TextField(blank=True, default='')
    idempotency_key = models.CharField(max_length=180, null=True, blank=True, unique=True)
    metadata = models.JSONField(default=dict, blank=True)
    actor = models.CharField(max_length=128, default='Worker')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Outreach Sequence Execution Log'
        verbose_name_plural = 'Outreach Sequence Execution Logs'
        indexes = [
            Index(fields=['sequence', 'created_at']),
            Index(fields=['enrollment', 'step_order']),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"oslg-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.outcome}] {self.sequence_id} step {self.step_order} ({self.enrollment_id})"


class OutreachSnippet(models.Model):
    """Reusable safe copy snippet for Outreach templates (e.g. proof line, CTA, signature)."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    key = models.SlugField(max_length=64, unique=True, db_index=True)
    label = models.CharField(max_length=128)
    category = models.CharField(max_length=64, default='General', db_index=True)
    body = models.TextField()
    owner = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='owned_outreach_snippets')
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category', 'label']
        verbose_name = 'Outreach Snippet'
        verbose_name_plural = 'Outreach Snippets'

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"osnp-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.key} ({self.label})"


class OutreachTemplate(models.Model):
    """Versioned Outreach template with AI human-review guard and safe variable rules."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    name = models.CharField(max_length=160, db_index=True)
    subject = models.CharField(max_length=255)
    body = models.TextField()
    purpose = models.CharField(max_length=128, blank=True, default='First Outreach', db_index=True)
    language = models.CharField(max_length=16, default='en', db_index=True)
    category = models.CharField(max_length=64, default='Cold Outreach', db_index=True)
    version = models.PositiveIntegerField(default=1)
    is_ai_generated = models.BooleanField(default=False, db_index=True)
    human_reviewed = models.BooleanField(default=True, db_index=True)
    reviewed_by = models.CharField(max_length=128, blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='owned_outreach_templates')
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name = 'Outreach Template'
        verbose_name_plural = 'Outreach Templates'

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"otpl-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} v{self.version}"


class OutreachTemplateVersion(models.Model):
    """Immutable snapshot of every OutreachTemplate version."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    template = models.ForeignKey(OutreachTemplate, on_delete=models.CASCADE, related_name='versions')
    version = models.PositiveIntegerField()
    subject = models.CharField(max_length=255)
    body = models.TextField()
    purpose = models.CharField(max_length=128, blank=True, default='')
    language = models.CharField(max_length=16, default='en')
    category = models.CharField(max_length=64, default='Cold Outreach')
    is_ai_generated = models.BooleanField(default=False)
    human_reviewed = models.BooleanField(default=True)
    change_note = models.CharField(max_length=255, blank=True, default='')
    changed_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-version']
        constraints = [
            models.UniqueConstraint(fields=['template', 'version'], name='unique_outreach_template_version'),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"otpv-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)


class OutreachABTest(models.Model):
    """Controlled A/B subject/body experiment with strict non-overlapping prospect assignments."""
    STATUS_CHOICES = [
        ('Draft', 'Draft'),
        ('Active', 'Active'),
        ('Paused', 'Paused'),
        ('Completed', 'Completed'),
        ('Archived', 'Archived'),
    ]
    METRIC_CHOICES = [
        ('reply_rate', 'Reply Rate'),
        ('positive_reply_rate', 'Positive Reply Rate'),
        ('meeting_rate', 'Meeting Rate'),
        ('delivery_rate', 'Provider-Confirmed Delivery Rate'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    name = models.CharField(max_length=160, db_index=True)
    template = models.ForeignKey(OutreachTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name='ab_tests')
    campaign = models.ForeignKey(OutreachCampaign, on_delete=models.SET_NULL, null=True, blank=True, related_name='ab_tests')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='Draft', db_index=True)
    variant_a_subject = models.CharField(max_length=255)
    variant_a_body = models.TextField()
    variant_b_subject = models.CharField(max_length=255)
    variant_b_body = models.TextField()
    split_percent_a = models.PositiveSmallIntegerField(default=50)
    sample_size = models.PositiveIntegerField(default=100)
    duration_days = models.PositiveIntegerField(default=14)
    metric = models.CharField(max_length=32, choices=METRIC_CHOICES, default='reply_rate')
    started_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='owned_outreach_ab_tests')
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            CheckConstraint(condition=Q(split_percent_a__gte=1) & Q(split_percent_a__lte=99), name='outreach_ab_split_1_99'),
            CheckConstraint(condition=Q(sample_size__gte=2), name='outreach_ab_sample_gte_2'),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"oabt-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)


class OutreachABAssignment(models.Model):
    """Guarantees every prospect receives exactly one deterministic variant per A/B test."""
    id = models.CharField(max_length=64, primary_key=True, editable=False)
    ab_test = models.ForeignKey(OutreachABTest, on_delete=models.CASCADE, related_name='assignments')
    prospect = models.ForeignKey(OutreachProspect, on_delete=models.PROTECT, related_name='ab_assignments')
    variant = models.CharField(max_length=1, choices=[('A', 'A'), ('B', 'B')], db_index=True)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['ab_test', 'prospect'], name='unique_outreach_ab_prospect'),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"oaba-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)


class OutreachChannelActivity(models.Model):
    """Unified manual & provider-adapter activity ledger for LinkedIn, WhatsApp, SMS, and Calls."""
    CHANNEL_CHOICES = [
        ('email', 'Email'),
        ('linkedin', 'LinkedIn'),
        ('whatsapp', 'WhatsApp'),
        ('sms', 'SMS'),
        ('call', 'Call'),
    ]
    MODE_CHOICES = [
        ('manual', 'Manual'),
        ('api', 'Official API'),
    ]
    DIRECTION_CHOICES = [
        ('outbound', 'Outbound'),
        ('inbound', 'Inbound'),
        ('internal', 'Internal Reminder'),
    ]
    STATUS_CHOICES = [
        ('logged', 'Logged'),
        ('reminder', 'Reminder'),
        ('not_configured', 'Not Configured'),
        ('blocked_opt_out', 'Blocked (Opt-Out)'),
        ('blocked_consent', 'Blocked (No Consent)'),
        ('blocked_policy', 'Blocked (Policy)'),
        ('queued', 'Queued'),
        ('sent', 'Sent'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    prospect = models.ForeignKey(OutreachProspect, on_delete=models.SET_NULL, null=True, blank=True, related_name='channel_activities')
    campaign = models.ForeignKey(OutreachCampaign, on_delete=models.SET_NULL, null=True, blank=True, related_name='channel_activities')
    channel = models.CharField(max_length=16, choices=CHANNEL_CHOICES, db_index=True)
    mode = models.CharField(max_length=16, choices=MODE_CHOICES, default='manual')
    direction = models.CharField(max_length=16, choices=DIRECTION_CHOICES, default='outbound')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='logged', db_index=True)
    owner = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='outreach_channel_activities')
    summary = models.CharField(max_length=255)
    notes = models.TextField(blank=True, default='')
    external_url = models.CharField(max_length=255, blank=True, default='')
    template_name = models.CharField(max_length=128, blank=True, default='')
    provider = models.CharField(max_length=32, default='manual')
    provider_ref = models.CharField(max_length=180, blank=True, default='')
    occurred_at = models.DateTimeField(db_index=True)
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-occurred_at', '-created_at']
        indexes = [
            Index(fields=['channel', 'occurred_at']),
            Index(fields=['prospect', 'occurred_at']),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"och-{uuid.uuid4().hex[:10]}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.channel}/{self.status}] {self.summary[:40]}"


class Consultation(models.Model):
    """
    CRM/Outreach Consultation record linked to Prospect, Lead, and/or Client.
    Tracks booked, rescheduled, cancelled, attended, no_show, and outcome.
    Populated via signed Cal.com webhooks (idempotent) or authorized manual logging.
    Never creates fake production bookings.
    """
    STATUS_CHOICES = [
        ('booked', 'Booked'),
        ('rescheduled', 'Rescheduled'),
        ('cancelled', 'Cancelled'),
        ('attended', 'Attended'),
        ('no_show', 'No-Show'),
    ]

    id = models.CharField(max_length=64, primary_key=True, editable=False)
    provider = models.CharField(max_length=32, default='cal.com', db_index=True)
    provider_booking_id = models.CharField(max_length=180, blank=True, default='', db_index=True)
    event_type = models.CharField(max_length=160, blank=True, default='')
    invitee_name = models.CharField(max_length=255)
    invitee_email = models.EmailField(db_index=True)
    invitee_email_normalized = models.EmailField(db_index=True)
    start_at = models.DateTimeField(db_index=True)
    end_at = models.DateTimeField()
    timezone = models.CharField(max_length=64, default='Asia/Karachi')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='booked', db_index=True)
    outcome = models.TextField(blank=True, default='')
    meeting_url = models.CharField(max_length=255, blank=True, default='')
    private_notes = models.TextField(blank=True, default='')
    owner = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='owned_consultations')
    prospect = models.ForeignKey(OutreachProspect, on_delete=models.SET_NULL, null=True, blank=True, related_name='consultations')
    lead = models.ForeignKey(CRMLead, on_delete=models.SET_NULL, null=True, blank=True, related_name='consultations')
    client = models.ForeignKey(CRMClient, on_delete=models.SET_NULL, null=True, blank=True, related_name='consultations')
    campaign = models.ForeignKey(OutreachCampaign, on_delete=models.SET_NULL, null=True, blank=True, related_name='consultations')
    last_event_timestamp = models.DateTimeField(null=True, blank=True)
    followup_task = models.ForeignKey(CRMTask, on_delete=models.SET_NULL, null=True, blank=True, related_name='consultation_followups')
    confirmation_status = models.CharField(max_length=32, default='not_configured')
    reminder_status = models.CharField(max_length=32, default='not_configured')
    created_by = models.CharField(max_length=128, default='System')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-start_at']
        constraints = [
            models.UniqueConstraint(
                fields=['provider', 'provider_booking_id'],
                condition=~Q(provider_booking_id=''),
                name='unique_consultation_provider_booking',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"cons-{uuid.uuid4().hex[:10]}"
        self.invitee_email_normalized = str(self.invitee_email or '').strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.status}] {self.invitee_name} @ {self.start_at}"



