import {
  BarChart3,
  Bot,
  CalendarClock,
  Compass,
  GitBranch,
  Inbox,
  Megaphone,
  Send,
  Settings,
  Users,
} from 'lucide-react';

export const OUTREACH_TAB_PREFIX = 'outreach:';

export const OUTREACH_SECTIONS = [
  {
    slug: 'overview',
    tabId: 'outreach:overview',
    label: 'Outreach Overview',
    shortLabel: 'Overview',
    path: '/admin/outreach',
    subtitle: 'Workspace snapshot, sending readiness, and linked CRM records.',
    emptyTitle: 'No outreach activity yet',
    emptyDescription:
      'Add prospects or activate a campaign once your sending domain and scheduler are approved.',
    icon: Compass,
  },
  {
    slug: 'prospects',
    tabId: 'outreach:prospects',
    label: 'Prospects',
    shortLabel: 'Prospects',
    path: '/admin/outreach/prospects',
    subtitle: 'Target contacts, company metadata, deduplication status, and Lead linking.',
    emptyTitle: 'No prospects added yet',
    emptyDescription:
      'Cold and imported contacts stay separate from CRM Leads and Inquiries until qualified or promoted.',
    icon: Users,
  },
  {
    slug: 'campaigns',
    tabId: 'outreach:campaigns',
    label: 'Campaigns',
    shortLabel: 'Campaigns',
    path: '/admin/outreach/campaigns',
    subtitle: 'Outreach campaigns, sending caps, schedule windows, and stop rules.',
    emptyTitle: 'No outreach campaigns yet',
    emptyDescription:
      'Create campaigns with daily caps, business-hour windows, and stop-on-reply rules in the next phase.',
    icon: Megaphone,
  },
  {
    slug: 'sequences',
    tabId: 'outreach:sequences',
    label: 'Sequences',
    shortLabel: 'Sequences',
    path: '/admin/outreach/sequences',
    subtitle: 'Multi-step cadences with email templates and manual touchpoint steps.',
    emptyTitle: 'No sequences configured yet',
    emptyDescription:
      'Sequences reuse safe allowlisted {{ variable }} templates from CRM Email alongside manual follow-up steps.',
    icon: GitBranch,
  },
  {
    slug: 'inbox',
    tabId: 'outreach:inbox',
    label: 'Inbox',
    shortLabel: 'Inbox',
    path: '/admin/outreach/inbox',
    subtitle: 'Inbound replies and reply-linking status across outreach threads.',
    emptyTitle: 'No inbound replies logged yet',
    emptyDescription:
      'Inbound mailbox sync and provider webhooks are not configured yet. Replies logged manually or via future webhooks will appear here.',
    icon: Inbox,
  },
  {
    slug: 'outbox',
    tabId: 'outreach:outbox',
    label: 'Outbox',
    shortLabel: 'Outbox',
    path: '/admin/outreach/outbox',
    subtitle: 'Queued outbound sends, delivery statuses, and suppression blocks.',
    emptyTitle: 'Outbox is empty',
    emptyDescription:
      'All outbound messages truthfully record queued, accepted, delivered, bounced, failed, or suppressed status.',
    icon: Send,
  },
  {
    slug: 'tasks',
    tabId: 'outreach:tasks',
    label: 'Tasks / Follow-ups',
    shortLabel: 'Tasks / Follow-ups',
    path: '/admin/outreach/tasks',
    subtitle: 'Outreach-linked manual calls, WhatsApp chats, and LinkedIn reminders.',
    emptyTitle: 'No outreach tasks yet',
    emptyDescription:
      'Outreach tasks share the existing CRM Tasks table with zero parallel copies. Check CRM Follow-Ups for existing tasks.',
    icon: CalendarClock,
  },
  {
    slug: 'reports',
    tabId: 'outreach:reports',
    label: 'Reports',
    shortLabel: 'Reports',
    path: '/admin/outreach/reports',
    subtitle: 'Verified Outreach database metrics and CRM conversion links.',
    emptyTitle: 'No outreach metrics to report yet',
    emptyDescription:
      'Reports aggregate verified database records only — zero fabricated or demo numbers are shown.',
    icon: BarChart3,
  },
  {
    slug: 'ai',
    tabId: 'outreach:ai',
    label: 'AI Integration',
    shortLabel: 'AI Integration',
    path: '/admin/outreach/ai',
    subtitle: 'Masked AI drafting provider status and human-approval guardrails.',
    emptyTitle: 'AI drafting is not configured',
    emptyDescription:
      'AI provider keys live strictly in environment variables and remain disabled until explicitly approved. Human review is required before sending.',
    icon: Bot,
  },
  {
    slug: 'settings',
    tabId: 'outreach:settings',
    label: 'Outreach Settings',
    shortLabel: 'Outreach Settings',
    path: '/admin/outreach/settings',
    subtitle: 'Kill-switch, sending caps, business hours, suppression policy, and provider status.',
    emptyTitle: 'No suppression records yet',
    emptyDescription:
      'Global unsubscribe, hard-bounce, and do-not-contact entries persist here and are checked synchronously before every send.',
    icon: Settings,
  },
];

export const OUTREACH_SECTION_MAP = Object.fromEntries(
  OUTREACH_SECTIONS.map((s) => [s.slug, s])
);

export const LINKED_CRM_SHORTCUTS = [
  { key: 'leads', label: 'Leads', tabId: 'crm:leads' },
  { key: 'clients', label: 'Clients', tabId: 'crm:clients' },
  { key: 'deals', label: 'Deals', tabId: 'crm:pipeline' },
  { key: 'consultations', label: 'Consultations', external: true },
  { key: 'projects', label: 'Projects', tabId: 'crm:projects' },
  { key: 'activity_logs', label: 'Activity Logs', tabId: 'crm:activity' },
];
