import {
  BriefcaseBusiness,
  Building2,
  CalendarClock,
  FileSpreadsheet,
  FolderKanban,
  Kanban,
  Mail,
  ReceiptText,
  UserPlus,
  Zap,
  BarChart3,
  History,
  Settings,
} from 'lucide-react';
import { OUTREACH_SECTION_MAP, OUTREACH_TAB_PREFIX } from '../outreach/outreachConfig';

export const CRM_TAB_PREFIX = 'crm:';

export const CRM_SECTIONS = [
  {
    slug: 'overview',
    tabId: 'crm:overview',
    label: 'CRM Overview',
    shortLabel: 'Overview',
    path: '/admin/crm',
    subtitle: 'Unified snapshot of leads, clients, pipeline, and delivery readiness.',
    icon: BriefcaseBusiness,
  },
  {
    slug: 'leads',
    tabId: 'crm:leads',
    label: 'Leads',
    shortLabel: 'Leads',
    path: '/admin/crm/leads',
    subtitle: 'Inbound website inquiries, qualification status, and conversion tracking.',
    icon: UserPlus,
  },
  {
    slug: 'clients',
    tabId: 'crm:clients',
    label: 'Clients',
    shortLabel: 'Clients',
    path: '/admin/crm/clients',
    subtitle: 'Client accounts, primary contacts, and engagement history.',
    icon: Building2,
  },
  {
    slug: 'pipeline',
    tabId: 'crm:pipeline',
    label: 'Pipeline',
    shortLabel: 'Pipeline',
    path: '/admin/crm/pipeline',
    subtitle: 'Deal stages, estimated project value, and close forecasts.',
    icon: Kanban,
  },
  {
    slug: 'follow-ups',
    tabId: 'crm:follow-ups',
    label: 'Follow-Ups',
    shortLabel: 'Follow-Ups',
    path: '/admin/crm/follow-ups',
    subtitle: 'Scheduled calls, outreach reminders, and overdue action items.',
    icon: CalendarClock,
  },
  {
    slug: 'projects',
    tabId: 'crm:projects',
    label: 'Client Projects',
    shortLabel: 'Client Projects',
    path: '/admin/crm/projects',
    subtitle: 'Active client deliveries, milestones (50/30/20), and ownership.',
    icon: FolderKanban,
  },
  {
    slug: 'proposals',
    tabId: 'crm:proposals',
    label: 'Proposals',
    shortLabel: 'Proposals',
    path: '/admin/crm/proposals',
    subtitle: 'Custom scoped quotations with 15-day validity tracking.',
    icon: FileSpreadsheet,
  },
  {
    slug: 'emails',
    tabId: 'crm:emails',
    label: 'Email',
    shortLabel: 'Email',
    path: '/admin/crm/emails',
    subtitle: 'Outgoing email composer, safe templates, and truthful sent history.',
    icon: Mail,
  },
  {
    slug: 'invoices',
    tabId: 'crm:invoices',
    label: 'Invoices',
    shortLabel: 'Invoices',
    path: '/admin/crm/invoices',
    subtitle: 'Off-platform milestone billing ledger (ACH / SWIFT wire status).',
    icon: ReceiptText,
  },
  {
    slug: 'automations',
    tabId: 'crm:automations',
    label: 'Automations',
    shortLabel: 'Automations',
    path: '/admin/crm/automations',
    subtitle: 'Safe database-driven workflows with dry-run, retries, and execution logs.',
    icon: Zap,
  },
  {
    slug: 'reports',
    tabId: 'crm:reports',
    label: 'Reports',
    shortLabel: 'Reports',
    path: '/admin/crm/reports',
    subtitle: 'Verified DB analytics: inquiries, pipeline, projects, and cash vs invoiced revenue.',
    icon: BarChart3,
  },
  {
    slug: 'activity',
    tabId: 'crm:activity',
    label: 'Activity Logs',
    shortLabel: 'Activity Logs',
    path: '/admin/crm/activity',
    subtitle: 'Append-only, secret-redacted CRM audit ledger.',
    icon: History,
  },
  {
    slug: 'settings',
    tabId: 'crm:settings',
    label: 'CRM Settings',
    shortLabel: 'CRM Settings',
    path: '/admin/crm/settings',
    subtitle: 'Company, branding, signatures, Cal.com link, and masked integration status.',
    icon: Settings,
  },
];

export const CRM_SECTION_MAP = Object.fromEntries(
  CRM_SECTIONS.map((section) => [section.slug, section])
);

export const EXISTING_ADMIN_PATH_MAP = {
  overview: '/admin',
  inquiries: '/admin/messages',
  services: '/admin/services',
  portfolio: '/admin/projects',
  team: '/admin/team',
  settings: '/admin/settings',
  audit: '/admin/activity',
};

export function resolveAdminTabFromPath(pathname) {
  const clean = (pathname || '/admin').toLowerCase().replace(/\/+$/, '') || '/admin';

  if (clean === '/admin' || clean === '/admin/dashboard') return 'overview';
  if (clean === '/admin/messages' || clean === '/admin/inquiries') return 'inquiries';
  if (clean === '/admin/services') return 'services';
  if (clean === '/admin/projects' || clean === '/admin/portfolio') return 'portfolio';
  if (clean === '/admin/team') return 'team';
  if (clean === '/admin/settings') return 'settings';
  if (clean === '/admin/activity' || clean === '/admin/audit') return 'audit';

  if (clean === '/admin/crm' || clean === '/admin/crm/overview') {
    return 'crm:overview';
  }
  if (clean === '/admin/crm/notifications') {
    return 'crm:notifications';
  }
  if (clean.startsWith('/admin/crm/')) {
    const slug = clean.slice('/admin/crm/'.length).split('/')[0];
    if (CRM_SECTION_MAP[slug]) {
      return `crm:${slug}`;
    }
    return `crm:${slug || 'overview'}`;
  }

  if (clean === '/admin/outreach' || clean === '/admin/outreach/overview') {
    return `${OUTREACH_TAB_PREFIX}overview`;
  }
  if (clean.startsWith('/admin/outreach/')) {
    const slug = clean.slice('/admin/outreach/'.length).split('/')[0];
    if (OUTREACH_SECTION_MAP[slug]) {
      return `${OUTREACH_TAB_PREFIX}${slug}`;
    }
    return `${OUTREACH_TAB_PREFIX}${slug || 'overview'}`;
  }

  return 'overview';
}

export function resolvePathFromAdminTab(tabId) {
  if (tabId && tabId.startsWith(OUTREACH_TAB_PREFIX)) {
    const slug = tabId.slice(OUTREACH_TAB_PREFIX.length);
    return OUTREACH_SECTION_MAP[slug]?.path || `/admin/outreach/${slug}`;
  }
  if (tabId && tabId.startsWith(CRM_TAB_PREFIX)) {
    const slug = tabId.slice(CRM_TAB_PREFIX.length);
    return CRM_SECTION_MAP[slug]?.path || `/admin/crm/${slug}`;
  }
  return EXISTING_ADMIN_PATH_MAP[tabId] || '/admin';
}
