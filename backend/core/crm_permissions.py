"""
Minimal server-side role-based access control (RBAC) for the BrixelLabs CRM foundation.
Reuses Django's built-in auth.User and auth.Group tables — zero new schema tables required.
"""

from rest_framework import permissions

CRM_GROUP_ADMIN = 'CRM Admin'
CRM_GROUP_SALES = 'CRM Sales'
CRM_GROUP_DELIVERY = 'CRM Delivery'
CRM_GROUP_VIEWER = 'CRM Viewer'

CRM_ROLE_GROUPS = (
    CRM_GROUP_ADMIN,
    CRM_GROUP_SALES,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_VIEWER,
)

CRM_SECTIONS = {
    'overview': {
        'title': 'CRM Overview',
        'subtitle': 'Unified snapshot of leads, clients, pipeline, and delivery readiness.',
        'description': 'Central entry point for BrixelLabs CRM operations built on live backend records.',
        'phase': 'Foundation',
    },
    'leads': {
        'title': 'Leads',
        'subtitle': 'Inbound website inquiries, qualification status, and conversion tracking.',
        'description': 'Lead intake management module connected to existing website inquiry records.',
        'phase': 'Phase 1',
    },
    'clients': {
        'title': 'Clients',
        'subtitle': 'Client accounts, primary contacts, and engagement history.',
        'description': 'Structured directory of active and prospective BrixelLabs client organizations.',
        'phase': 'Phase 1',
    },
    'pipeline': {
        'title': 'Pipeline',
        'subtitle': 'Deal stages, estimated project value, and close forecasts.',
        'description': 'Opportunity tracking from initial discovery call through signed SOW.',
        'phase': 'Phase 2',
    },
    'follow-ups': {
        'title': 'Follow-Ups',
        'subtitle': 'Scheduled calls, outreach reminders, and overdue action items.',
        'description': 'Centralized follow-up schedule aligned with Cal.com consultations and lead replies.',
        'phase': 'Phase 2',
    },
    'projects': {
        'title': 'Client Projects',
        'subtitle': 'Active client deliveries, milestones (50/30/20), and ownership.',
        'description': 'Internal delivery workspace distinct from public website portfolio case studies.',
        'phase': 'Phase 3',
    },
    'proposals': {
        'title': 'Proposals & Quotes',
        'subtitle': 'Custom scoped quotations with 15-day validity tracking.',
        'description': 'Proposal and Scope of Work tracking aligned with BrixelLabs Terms & Conditions.',
        'phase': 'Phase 4',
    },
    'emails': {
        'title': 'Outbound Email',
        'subtitle': 'Send emails from CRM records with reusable templates and truthful sent history.',
        'description': 'Inbox-independent outgoing email log and template workspace (no incoming inbox sync).',
        'phase': 'Phase 4',
    },
    'invoices': {
        'title': 'Invoices',
        'subtitle': 'Off-platform milestone billing ledger (ACH / SWIFT wire status).',
        'description': 'Payment status tracking only — zero card credentials stored in this platform.',
        'phase': 'Phase 4',
    },
    'automations': {
        'title': 'Automation Center',
        'subtitle': 'Safe, declarative database-driven CRM workflows with dry-run, retries, and logs.',
        'description': 'No arbitrary code execution. Strictly allowlisted triggers, conditions, and actions.',
        'phase': 'Phase 5',
    },
    'reports': {
        'title': 'Reports & Analytics',
        'subtitle': 'Verified database aggregations for inquiries, leads, proposals, projects, and revenue.',
        'description': 'Zero fabricated demo values. Revenue strictly separates invoiced totals from cash received.',
        'phase': 'Phase 5',
    },
    'activity': {
        'title': 'Activity Logs',
        'subtitle': 'Append-only, secret-redacted audit ledger across CRM & admin actions.',
        'description': 'Immutable to ordinary roles; supports filtering by category, actor, search, and date.',
        'phase': 'Phase 5',
    },
    'settings': {
        'title': 'CRM Settings',
        'subtitle': 'Company details, branding, signatures, Cal.com link, notifications, and masked integration status.',
        'description': 'Secrets remain strictly in environment variables (never stored in the database).',
        'phase': 'Phase 5',
    },
}

OUTREACH_SECTIONS = {
    'overview': {
        'title': 'Outreach Overview',
        'subtitle': 'Workspace snapshot, sending readiness, and linked CRM records.',
        'description': 'Central entry point for BrixelLabs outbound outreach — strictly separate from inbound CRM records until promoted.',
    },
    'prospects': {
        'title': 'Prospects',
        'subtitle': 'Target contacts, company metadata, deduplication status, and Lead linking.',
        'description': 'Cold and imported prospects stay out of CRM Leads until qualified or promoted.',
    },
    'campaigns': {
        'title': 'Campaigns',
        'subtitle': 'Outreach campaigns, sending caps, schedule windows, and stop rules.',
        'description': 'All campaigns require explicit activation and honor global suppression lists.',
    },
    'sequences': {
        'title': 'Sequences',
        'subtitle': 'Multi-step cadences with email templates and manual touchpoint steps.',
        'description': 'Reuses safe allowlisted {{ variable }} templates from CRM Email.',
    },
    'inbox': {
        'title': 'Inbox',
        'subtitle': 'Inbound replies and reply-linking status across outreach threads.',
        'description': 'Inbound mailbox sync/webhooks are not yet configured; manual reply logging will attach here.',
    },
    'outbox': {
        'title': 'Outbox',
        'subtitle': 'Queued outbound sends, delivery statuses, and suppression blocks.',
        'description': 'Truthfully separates queued, accepted, delivered, bounced, failed, and suppressed states.',
    },
    'tasks': {
        'title': 'Tasks / Follow-ups',
        'subtitle': 'Outreach-linked manual calls, WhatsApp chats, and LinkedIn reminders.',
        'description': 'Shares the existing CRMTask table (zero parallel task copies).',
    },
    'reports': {
        'title': 'Reports',
        'subtitle': 'Verified Outreach database metrics and CRM conversion links.',
        'description': 'Zero fabricated demo values. Strictly aggregated from real records.',
    },
    'ai': {
        'title': 'AI Integration',
        'subtitle': 'Masked AI drafting provider status and human-approval guardrails.',
        'description': 'Disabled by default until an approved AI API key is configured in environment variables.',
    },
    'settings': {
        'title': 'Outreach Settings',
        'subtitle': 'Kill-switch, sending caps, business hours, suppression policy, and provider status.',
        'description': 'Secrets remain strictly in environment variables (never stored in the database).',
    },
}

OUTREACH_ROLE_ACCESS = {
    'admin': {
        'sections': list(OUTREACH_SECTIONS.keys()),
        'can_write': True,
    },
    'sales': {
        'sections': ['overview', 'prospects', 'campaigns', 'sequences', 'inbox', 'outbox', 'tasks', 'reports'],
        'can_write': True,
    },
    'delivery': {
        'sections': [],
        'can_write': False,
    },
    'viewer': {
        'sections': ['overview', 'prospects', 'campaigns', 'sequences', 'reports'],
        'can_write': False,
    },
}

# Granular capability matrix mapped strictly onto existing Django auth.Group roles.
# Zero competing user/role system — every backend endpoint enforces server-side checks.
OUTREACH_CAPABILITY_MATRIX = {
    'admin': {
        'prospects_view': True,
        'prospects_edit': True,
        'prospects_import': True,
        'prospects_export': True,
        'campaigns_create_edit': True,
        'campaigns_approve_launch': True,
        'sequences_create_edit': True,
        'individual_send': True,
        'mailbox_settings_manage': True,
        'reports_view': True,
        'reports_export': True,
        'suppressions_view': True,
        'suppressions_manage': True,
        'integrations_manage': True,
        'roles_manage': True,
        'audit_view': True,
    },
    'sales': {
        'prospects_view': True,
        'prospects_edit': True,
        'prospects_import': True,
        'prospects_export': True,   # Dynamically constrained by retention_export.export_allowed_roles
        'campaigns_create_edit': True,
        'campaigns_approve_launch': False,
        'sequences_create_edit': True,
        'individual_send': True,
        'mailbox_settings_manage': False,
        'reports_view': True,
        'reports_export': True,     # Dynamically constrained by retention_export.export_allowed_roles
        'suppressions_view': False,
        'suppressions_manage': False,
        'integrations_manage': False,
        'roles_manage': False,
        'audit_view': False,
    },
    'delivery': {
        'prospects_view': False,
        'prospects_edit': False,
        'prospects_import': False,
        'prospects_export': False,
        'campaigns_create_edit': False,
        'campaigns_approve_launch': False,
        'sequences_create_edit': False,
        'individual_send': False,
        'mailbox_settings_manage': False,
        'reports_view': False,
        'reports_export': False,
        'suppressions_view': False,
        'suppressions_manage': False,
        'integrations_manage': False,
        'roles_manage': False,
        'audit_view': False,
    },
    'viewer': {
        'prospects_view': True,
        'prospects_edit': False,
        'prospects_import': False,
        'prospects_export': False,
        'campaigns_create_edit': False,
        'campaigns_approve_launch': False,
        'sequences_create_edit': False,
        'individual_send': False,
        'mailbox_settings_manage': False,
        'reports_view': True,
        'reports_export': False,
        'suppressions_view': False,
        'suppressions_manage': False,
        'integrations_manage': False,
        'roles_manage': False,
        'audit_view': False,
    },
}

CRM_ROLE_TO_GROUP = {
    'admin': CRM_GROUP_ADMIN,
    'sales': CRM_GROUP_SALES,
    'delivery': CRM_GROUP_DELIVERY,
    'viewer': CRM_GROUP_VIEWER,
}

# Canonical permission matrix enforced exclusively on the server
ROLE_ACCESS_MATRIX = {
    'admin': {
        'label': 'CRM Admin',
        'sections': list(CRM_SECTIONS.keys()),
        'can_write': True,
        'can_manage_settings': True,
    },
    'sales': {
        'label': 'Sales',
        'sections': ['overview', 'leads', 'clients', 'pipeline', 'follow-ups', 'proposals', 'emails', 'reports'],
        'can_write': True,
        'can_manage_settings': False,
    },
    'delivery': {
        'label': 'Delivery',
        'sections': ['overview', 'clients', 'projects', 'follow-ups', 'emails', 'reports'],
        'can_write': True,
        'can_manage_settings': False,
    },
    'viewer': {
        'label': 'Viewer',
        'sections': ['overview', 'leads', 'clients', 'pipeline', 'follow-ups', 'projects', 'reports'],
        'can_write': False,
        'can_manage_settings': False,
    },
}


def resolve_crm_role(user):
    """
    Resolve a user's canonical CRM role from Django auth flags and groups.
    Returns None if the user is unauthenticated, inactive, or not staff/superuser.
    Existing staff users without any CRM group default to 'admin' for backward compatibility.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return None
    if not (user.is_staff or user.is_superuser):
        return None
    if user.is_superuser:
        return 'admin'

    group_names = set(user.groups.values_list('name', flat=True))
    crm_groups_assigned = group_names.intersection(CRM_ROLE_GROUPS)

    if not crm_groups_assigned or CRM_GROUP_ADMIN in crm_groups_assigned:
        return 'admin'
    if CRM_GROUP_SALES in crm_groups_assigned:
        return 'sales'
    if CRM_GROUP_DELIVERY in crm_groups_assigned:
        return 'delivery'
    if CRM_GROUP_VIEWER in crm_groups_assigned:
        return 'viewer'
    return None


def get_user_crm_profile(user):
    """Build the safe, serialized CRM authorization profile for a verified user."""
    role = resolve_crm_role(user)
    if role is None:
        return None

    matrix = ROLE_ACCESS_MATRIX[role]
    outreach_matrix = OUTREACH_ROLE_ACCESS[role]
    caps = get_outreach_capabilities(user, role=role)
    return {
        'user': {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'is_staff': user.is_staff,
            'is_superuser': user.is_superuser,
        },
        'role': role,
        'role_label': matrix['label'],
        'allowed_sections': list(matrix['sections']),
        'allowed_outreach_sections': list(outreach_matrix['sections']),
        'outreach_can_write': outreach_matrix['can_write'],
        'outreach_capabilities': caps,
        'can_write': matrix['can_write'],
        'can_manage_settings': matrix['can_manage_settings'],
    }


def get_outreach_capabilities(user, role=None):
    """Return granular Outreach capabilities for user, honoring dynamic export policy."""
    if role is None:
        role = resolve_crm_role(user)
    if role is None:
        return {k: False for k in OUTREACH_CAPABILITY_MATRIX['delivery']}
    caps = dict(OUTREACH_CAPABILITY_MATRIX[role])
    # Only 'sales' export permission is dynamically toggled by outreach_settings; avoid extra DB query for other roles.
    if role == 'sales':
        try:
            from .outreach_settings_service import get_allowed_export_roles
            if 'sales' not in get_allowed_export_roles():
                caps['prospects_export'] = False
                caps['reports_export'] = False
        except Exception:
            caps['prospects_export'] = False
            caps['reports_export'] = False
    return caps


def user_has_outreach_capability(user, capability):
    """Server-side granular capability check (UI hiding is never authorization)."""
    return bool(get_outreach_capabilities(user).get(capability, False))


def user_can_access_outreach_section(user, section, write=False):
    role = resolve_crm_role(user)
    if role is None:
        return False
    matrix = OUTREACH_ROLE_ACCESS[role]
    if section not in matrix['sections']:
        return False
    if write and not matrix['can_write']:
        return False
    return True


class HasOutreachSectionAccess(permissions.BasePermission):
    """
    Server-side RBAC check for Outreach endpoints.
    Views define `outreach_section` attribute or supply `section` URL kwarg.
    """

    def has_permission(self, request, view):
        role = resolve_crm_role(request.user)
        if role is None:
            return False

        section = getattr(view, 'outreach_section', None) or view.kwargs.get('section')
        # Unknown section slugs pass authorization only for roles with outreach access so view returns 404
        if section is None or section not in OUTREACH_SECTIONS:
            return bool(OUTREACH_ROLE_ACCESS[role]['sections'])

        requires_write = request.method not in permissions.SAFE_METHODS
        return user_can_access_outreach_section(request.user, section, write=requires_write)


def user_can_access_section(user, section, write=False):
    role = resolve_crm_role(user)
    if role is None:
        return False
    matrix = ROLE_ACCESS_MATRIX[role]
    if section not in matrix['sections']:
        return False
    if write and not matrix['can_write']:
        return False
    return True


def user_can_access_private_notes(user, target_type, write=False):
    """
    Private internal notes authorization (strictly enforced in backend queries & views):
    - Admin & Sales: read/write on both 'lead' and 'client' notes.
    - Delivery: read/write on 'client' notes ONLY (no access to 'lead' notes).
    - Viewer, non-staff, inactive, anonymous: DENIED completely (read and write).
    """
    role = resolve_crm_role(user)
    if role is None or role == 'viewer':
        return False
    if target_type == 'lead':
        return role in ('admin', 'sales')
    if target_type == 'client':
        return role in ('admin', 'sales', 'delivery')
    return False


def user_can_create_client(user):
    """Only CRM Admin and Sales roles may create clients or convert Won leads."""
    role = resolve_crm_role(user)
    return role in ('admin', 'sales')


def user_can_email_target(user, target_type):
    """
    Per-record RBAC for sending/viewing outgoing CRM emails:
    - Admin & Sales: inquiry, lead, client, proposal
    - Delivery: client ONLY
    - Viewer, non-staff, inactive, anonymous: DENIED
    """
    role = resolve_crm_role(user)
    if role is None or role == 'viewer':
        return False
    if target_type in ('inquiry', 'lead', 'proposal'):
        return role in ('admin', 'sales')
    if target_type == 'client':
        return role in ('admin', 'sales', 'delivery')
    return False


class IsCRMUser(permissions.BasePermission):
    """Requires an authenticated, active staff/superuser account."""

    def has_permission(self, request, view):
        return resolve_crm_role(request.user) is not None


class HasCRMSectionAccess(permissions.BasePermission):
    """
    Server-side section authorization check for CRM endpoints.
    Views define `crm_section` attribute or supply `section` URL kwarg.
    """

    def has_permission(self, request, view):
        role = resolve_crm_role(request.user)
        if role is None:
            return False

        section = getattr(view, 'crm_section', None) or view.kwargs.get('section')
        # Unknown section slugs pass authorization so the view returns 404 (only for staff)
        if section is None or section not in CRM_SECTIONS:
            return True

        requires_write = request.method not in permissions.SAFE_METHODS
        return user_can_access_section(request.user, section, write=requires_write)
