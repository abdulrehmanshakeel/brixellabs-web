import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  Clock,
  ExternalLink,
  History,
  Info,
  Megaphone,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from '../crm/CRMLayout';
import {
  CRMEmptyState,
  CRMErrorState,
  CRMFeedbackBanner,
  CRMLoadingState,
  CRMUnauthorizedState,
} from '../crm/CRMStates';
import { LINKED_CRM_SHORTCUTS } from './outreachConfig';

function ReadinessPill({ ok, label, detail }) {
  return (
    <div className="rounded-xl border border-white/10 bg-[#031019]/70 p-4 space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold text-white">{label}</span>
        {ok ? (
          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#2DD8C9]">
            <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
            Ready
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-amber-300">
            <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
            Not enabled
          </span>
        )}
      </div>
      <p className="text-[11px] text-slate-300 leading-relaxed">{detail}</p>
    </div>
  );
}

const DEFAULT_FILTERS = { date_from: '', date_to: '', campaign: 'all', owner: 'all' };

export default function OutreachOverview({ onNavigateTab, crmProfile }) {
  const [filters, setFilters] = useState(DEFAULT_FILTERS);
  const [state, setState] = useState({ loading: true, error: null, status: null, data: null });
  const [feedback, setFeedback] = useState(null);
  const seqRef = useRef(0);

  const navigateWithQuery = (tabId, basePath, queryObj = {}) => {
    const qs = new URLSearchParams();
    Object.entries(queryObj).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '' && v !== 'all') qs.append(k, String(v));
    });
    const nextUrl = qs.toString() ? `${basePath}?${qs.toString()}` : basePath;
    if (typeof window !== 'undefined') {
      window.history.pushState({}, '', nextUrl);
    }
    onNavigateTab?.(tabId);
  };

  const load = useCallback(async (overrideFilters = null, isRefresh = false) => {
    const active = overrideFilters || filters;
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    if (isRefresh) setFeedback(null);

    const res = await apiClient.getOutreachOverview(active);
    if (seq !== seqRef.current) return;

    if (!res.ok) {
      setState({
        loading: false,
        error: res.networkError
          ? 'Cannot reach the Django API server. Verify your connection and retry.'
          : res.error || 'Failed to load Outreach overview.',
        status: res.status || (res.networkError ? 0 : 500),
        data: null,
      });
      return;
    }

    setState({ loading: false, error: null, status: 200, data: res.data });
    if (isRefresh) {
      setFeedback({ type: 'success', message: 'Outreach overview refreshed from live database.' });
    }
  }, [filters]);

  useEffect(() => {
    load(filters, false);
    return () => {
      seqRef.current += 1;
    };
  }, [filters, load]);

  const roleLabel = state.data?.role_label || crmProfile?.role_label || null;
  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'Outreach' },
  ];

  const actions = (
    <button
      type="button"
      onClick={() => load(filters, true)}
      disabled={state.loading}
      className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] disabled:opacity-50 text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
    >
      <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} aria-hidden="true" />
      <span>Refresh</span>
    </button>
  );

  const renderBody = () => {
    if (state.loading && !state.data) {
      return <CRMLoadingState label="Calculating live Outreach metrics..." />;
    }
    if (state.status === 401 || state.status === 403) {
      return (
        <CRMUnauthorizedState
          statusCode={state.status}
          message={
            state.status === 401
              ? 'Please sign in with an authorized staff account to access Outreach.'
              : state.error || 'Your role does not have access to Outreach.'
          }
          onGoBack={() => onNavigateTab?.('overview')}
        />
      );
    }
    if (state.error) {
      return (
        <CRMErrorState
          title="Unable to load Outreach overview"
          message={state.error}
          onRetry={() => load(filters, true)}
        />
      );
    }

    const m = state.data?.metrics || {};
    const defs = state.data?.definitions || {};
    const linked = state.data?.linked_crm || {};
    const r = state.data?.readiness || {};
    const opts = state.data?.filter_options || { campaigns: [], owners: [] };
    const recentActivity = state.data?.recent_activity || [];
    const upcomingFollowUps = state.data?.upcoming_follow_ups || [];
    const campaignSnapshot = state.data?.campaign_snapshot || [];
    const needsReview = state.data?.records_needing_review || [];
    const calUrl = r.consultations?.booking_url || 'https://cal.com/brixellabs-mqdv2z';

    const kpiCards = [
      {
        key: 'total_prospects',
        label: 'Total Prospects',
        value: m.total_prospects ?? 0,
        def: defs.total_prospects,
        onClick: () => navigateWithQuery('outreach:prospects', '/admin/outreach/prospects', {}),
      },
      {
        key: 'new_prospects',
        label: 'New Prospects',
        value: m.new_prospects ?? 0,
        def: defs.new_prospects,
        onClick: () => navigateWithQuery('outreach:prospects', '/admin/outreach/prospects', { tab: 'new' }),
      },
      {
        key: 'first_outreach_sent',
        label: 'First Outreach Sent',
        value: m.first_outreach_sent ?? 0,
        def: defs.first_outreach_sent,
        onClick: () => navigateWithQuery('outreach:prospects', '/admin/outreach/prospects', { tab: 'first_outreach' }),
      },
      {
        key: 'replies_received',
        label: 'Replies Received',
        value: m.replies_received ?? 0,
        def: defs.replies_received,
        onClick: () => navigateWithQuery('outreach:prospects', '/admin/outreach/prospects', { tab: 'replies' }),
      },
      {
        key: 'waiting_for_response',
        label: 'Waiting for Response',
        value: m.waiting_for_response ?? 0,
        def: defs.waiting_for_response,
        onClick: () => navigateWithQuery('outreach:prospects', '/admin/outreach/prospects', { tab: 'waiting' }),
      },
      {
        key: 'needs_attention',
        label: 'Needs Attention',
        value: m.needs_attention ?? 0,
        def: defs.needs_attention,
        highlight: (m.needs_attention ?? 0) > 0,
        onClick: () => navigateWithQuery('outreach:prospects', '/admin/outreach/prospects', { tab: 'needs_attention' }),
      },
      {
        key: 'qualified_prospects',
        label: 'Qualified Prospects',
        value: m.qualified_prospects ?? 0,
        def: defs.qualified_prospects,
        onClick: () => navigateWithQuery('outreach:prospects', '/admin/outreach/prospects', { tab: 'qualified' }),
      },
      {
        key: 'delivery_issues',
        label: 'Delivery Issues',
        value: m.delivery_issues ?? 0,
        def: defs.delivery_issues,
        danger: (m.delivery_issues ?? 0) > 0,
        onClick: () => navigateWithQuery('outreach:prospects', '/admin/outreach/prospects', { tab: 'delivery_issues' }),
      },
    ];

    const hasAnyData = (m.total_prospects || 0) > 0 || (m.campaigns || 0) > 0 || recentActivity.length > 0;
    const hasFilters = Boolean(filters.date_from || filters.date_to || filters.campaign !== 'all' || filters.owner !== 'all');

    return (
      <>
        {!state.data?.schema_ready ? (
          <CRMFeedbackBanner
            type="info"
            message="Outreach migration 0014 is not yet applied on this database. Zero existing CRM data is affected."
          />
        ) : null}

        {/* Filter Bar */}
        <section
          aria-label="Overview filters"
          className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-4 flex flex-wrap items-end gap-3 text-xs"
        >
          <div>
            <label htmlFor="ov-date-from" className="block text-[11px] text-slate-300 mb-1">From Date</label>
            <input
              id="ov-date-from"
              type="date"
              value={filters.date_from}
              onChange={(e) => setFilters((prev) => ({ ...prev, date_from: e.target.value }))}
              className="px-3 py-1.5 rounded-lg bg-[#031019] border border-white/15 text-white focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
            />
          </div>
          <div>
            <label htmlFor="ov-date-to" className="block text-[11px] text-slate-300 mb-1">To Date</label>
            <input
              id="ov-date-to"
              type="date"
              value={filters.date_to}
              onChange={(e) => setFilters((prev) => ({ ...prev, date_to: e.target.value }))}
              className="px-3 py-1.5 rounded-lg bg-[#031019] border border-white/15 text-white focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
            />
          </div>
          <div className="min-w-[160px]">
            <label htmlFor="ov-campaign" className="block text-[11px] text-slate-300 mb-1">Campaign</label>
            <select
              id="ov-campaign"
              value={filters.campaign}
              onChange={(e) => setFilters((prev) => ({ ...prev, campaign: e.target.value }))}
              className="w-full px-3 py-1.5 rounded-lg bg-[#031019] border border-white/15 text-white focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
            >
              <option value="all">All Campaigns</option>
              {opts.campaigns.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
          </div>
          <div className="min-w-[150px]">
            <label htmlFor="ov-owner" className="block text-[11px] text-slate-300 mb-1">Owner</label>
            <select
              id="ov-owner"
              value={filters.owner}
              onChange={(e) => setFilters((prev) => ({ ...prev, owner: e.target.value }))}
              className="w-full px-3 py-1.5 rounded-lg bg-[#031019] border border-white/15 text-white focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
            >
              <option value="all">All Owners</option>
              <option value="unassigned">Unassigned</option>
              {opts.owners.map((u) => (
                <option key={u.id} value={String(u.id)}>{u.username}</option>
              ))}
            </select>
          </div>
          {hasFilters ? (
            <button
              type="button"
              onClick={() => setFilters(DEFAULT_FILTERS)}
              className="px-3 py-1.5 rounded-lg border border-white/15 text-slate-200 hover:text-white hover:border-[#2DD8C9] cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
            >
              Reset
            </button>
          ) : null}
          <span className="ml-auto text-[11px] text-slate-400">
            Timezone: {r.timezone || 'Asia/Karachi'}
          </span>
        </section>

        {/* 8 Required Real Calculated KPI Cards */}
        <section aria-label="Outreach KPI metrics" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
          {kpiCards.map((card) => (
            <button
              key={card.key}
              type="button"
              title={card.def}
              onClick={card.onClick}
              className={`text-left rounded-2xl border bg-[#0A1E2B] hover:border-[#2DD8C9]/60 p-4 sm:p-5 transition-colors focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer flex flex-col justify-between gap-2 ${
                card.danger
                  ? 'border-rose-400/40'
                  : card.highlight
                    ? 'border-amber-400/40'
                    : 'border-white/10'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="text-[11px] uppercase tracking-wider text-slate-300 font-semibold">
                  {card.label}
                </span>
                <Info className="w-3.5 h-3.5 text-slate-400 shrink-0" aria-hidden="true" />
              </div>
              <div className="flex items-baseline justify-between gap-2">
                <span className={`text-2xl font-bold tabular-nums ${
                  card.danger ? 'text-rose-300' : card.highlight ? 'text-amber-300' : 'text-white'
                }`}>
                  {card.value}
                </span>
                <span className="inline-flex items-center gap-1 text-[11px] text-[#2DD8C9]">
                  View <ArrowRight className="w-3 h-3" aria-hidden="true" />
                </span>
              </div>
              <p className="text-[11px] text-slate-400 leading-snug line-clamp-2">{card.def}</p>
            </button>
          ))}
        </section>

        {/* Empty State Banner when no Outreach data exists yet */}
        {!hasAnyData ? (
          <CRMEmptyState
            title="No outreach records match these filters"
            description="Metrics are calculated strictly from live database records (zero demo data). Add prospects or adjust filters to inspect Outreach activity."
            action={
              <button
                type="button"
                onClick={() => onNavigateTab?.('outreach:prospects')}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold text-xs hover:bg-[#5ce5d8] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
              >
                <span>Open Prospects</span>
                <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            }
          />
        ) : null}

        {/* 4 Live Operational Panels */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* Records Needing Review */}
          <section aria-label="Records needing review" className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-amber-300" aria-hidden="true" />
                <span>Records Needing Review</span>
              </h3>
              <button
                type="button"
                onClick={() => navigateWithQuery('outreach:prospects', '/admin/outreach/prospects', {})}
                className="text-[11px] text-[#2DD8C9] hover:underline cursor-pointer"
              >
                Open Prospects
              </button>
            </div>
            {needsReview.length === 0 ? (
              <p className="text-xs text-slate-400">All clear — no replied, overdue, or delivery-issue records need review.</p>
            ) : (
              <ul className="divide-y divide-white/[0.06] text-xs">
                {needsReview.map((item) => (
                  <li key={item.id} className="py-2.5 flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-semibold text-white truncate">{item.full_name}</p>
                      <p className="text-[11px] text-slate-400 truncate">{item.company_name || item.email} · {item.owner}</p>
                    </div>
                    <div className="flex flex-wrap justify-end gap-1 shrink-0">
                      {item.reasons.map((rsn) => (
                        <span key={rsn} className="px-2 py-0.5 rounded-full text-[10px] bg-amber-500/15 text-amber-300 border border-amber-400/30">
                          {rsn}
                        </span>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Upcoming Follow-Ups */}
          <section aria-label="Upcoming follow-ups" className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
                <CalendarClock className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
                <span>Upcoming Follow-Ups</span>
              </h3>
              <button
                type="button"
                onClick={() => onNavigateTab?.('outreach:tasks')}
                className="text-[11px] text-[#2DD8C9] hover:underline cursor-pointer"
              >
                All Tasks
              </button>
            </div>
            {upcomingFollowUps.length === 0 ? (
              <p className="text-xs text-slate-400">No open outreach-linked follow-up tasks scheduled.</p>
            ) : (
              <ul className="divide-y divide-white/[0.06] text-xs">
                {upcomingFollowUps.map((t) => (
                  <li key={t.id} className="py-2.5 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-semibold text-white truncate">{t.title}</p>
                      <p className="text-[11px] text-slate-400 truncate">
                        {t.prospect_name} · {t.assignee} · {t.priority}
                      </p>
                    </div>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] shrink-0 ${
                      t.is_overdue
                        ? 'bg-rose-500/15 text-rose-300 border border-rose-400/30'
                        : 'bg-[#2DD8C9]/15 text-[#2DD8C9] border border-[#2DD8C9]/30'
                    }`}>
                      {t.is_overdue ? 'Overdue' : t.status}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Campaign Snapshot */}
          <section aria-label="Campaign snapshot" className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
                <Megaphone className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
                <span>Campaign Snapshot</span>
              </h3>
              <button
                type="button"
                onClick={() => onNavigateTab?.('outreach:campaigns')}
                className="text-[11px] text-[#2DD8C9] hover:underline cursor-pointer"
              >
                All Campaigns
              </button>
            </div>
            {campaignSnapshot.length === 0 ? (
              <p className="text-xs text-slate-400">No outreach campaigns created yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="text-[10px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                    <tr>
                      <th className="pb-2 pr-2">Campaign</th>
                      <th className="pb-2 pr-2">Status</th>
                      <th className="pb-2 pr-2 text-right">Members</th>
                      <th className="pb-2 pr-2 text-right">Sent</th>
                      <th className="pb-2 text-right">Issues</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {campaignSnapshot.map((c) => (
                      <tr key={c.id}>
                        <td className="py-2 pr-2 font-medium text-white truncate max-w-[160px]">{c.name}</td>
                        <td className="py-2 pr-2 text-[#2DD8C9]">{c.status}</td>
                        <td className="py-2 pr-2 text-right tabular-nums text-slate-200">{c.member_count}</td>
                        <td className="py-2 pr-2 text-right tabular-nums text-slate-200">{c.sent_count}</td>
                        <td className={`py-2 text-right tabular-nums ${c.issue_count > 0 ? 'text-rose-300' : 'text-slate-400'}`}>
                          {c.issue_count}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Recent Activity */}
          <section aria-label="Recent outreach activity" className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
                <History className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
                <span>Recent Activity</span>
              </h3>
              <button
                type="button"
                onClick={() => onNavigateTab?.('crm:activity')}
                className="text-[11px] text-[#2DD8C9] hover:underline cursor-pointer"
              >
                Activity Logs
              </button>
            </div>
            {recentActivity.length === 0 ? (
              <p className="text-xs text-slate-400">No outreach audit events recorded for this selection yet.</p>
            ) : (
              <ul className="divide-y divide-white/[0.06] text-xs">
                {recentActivity.map((ev) => (
                  <li key={ev.id} className="py-2.5 flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-white leading-snug">{ev.summary}</p>
                      <p className="text-[11px] text-slate-400 mt-0.5">{ev.actor} · {ev.action}</p>
                    </div>
                    <span className="text-[10px] text-slate-400 whitespace-nowrap shrink-0">
                      {new Date(ev.created_at).toLocaleDateString()}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        {/* Linked Existing CRM Records Strip */}
        <section aria-label="Linked CRM records" className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white">Linked CRM Workspace</h3>
            <span className="text-[11px] text-slate-300">Shared records — existing CRM dashboard stays intact</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {LINKED_CRM_SHORTCUTS.map((link) => {
              if (link.external) {
                return (
                  <a
                    key={link.key}
                    href={calUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/15 bg-[#031019] text-xs font-medium text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors"
                  >
                    <span>{link.label}</span>
                    <ExternalLink className="w-3 h-3" aria-hidden="true" />
                  </a>
                );
              }
              const count = linked[link.key];
              return (
                <button
                  key={link.key}
                  type="button"
                  onClick={() => onNavigateTab?.(link.tabId)}
                  className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-white/15 bg-[#031019] text-xs font-medium text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
                >
                  <span>{link.label}</span>
                  {count !== null && count !== undefined ? (
                    <span className="px-1.5 py-0.5 rounded bg-[#2DD8C9]/15 text-[#2DD8C9] text-[10px] font-bold tabular-nums">
                      {count}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>
        </section>

        {/* Sending & Integration Readiness */}
        <section aria-label="Outreach readiness" className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
              <span>Sending & Safety Readiness</span>
            </h3>
            <span className="inline-flex items-center gap-1 text-[11px] text-slate-300">
              <Clock className="w-3.5 h-3.5 text-[#2DD8C9]" aria-hidden="true" />
              Secrets masked
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <ReadinessPill
              ok={Boolean(r.sending_enabled)}
              label="Sending Kill-Switch"
              detail={r.sending_enabled ? 'OUTREACH_SENDING_ENABLED is active.' : 'Paused safely (OUTREACH_SENDING_ENABLED=false).'}
            />
            <ReadinessPill
              ok={Boolean(r.email_provider?.configured) && !r.email_provider?.custom_domain_recommended}
              label="Email Provider"
              detail={
                r.email_provider?.configured
                  ? `${String(r.email_provider.provider).toUpperCase()} configured${r.email_provider.custom_domain_recommended ? ' — custom domain API recommended instead of SMTP.' : '.'}`
                  : 'No email provider configured.'
              }
            />
            <ReadinessPill
              ok={Boolean(r.scheduler?.configured)}
              label="Follow-up Scheduler"
              detail={r.scheduler?.reason || 'No cron configured yet.'}
            />
            <ReadinessPill
              ok={Boolean(r.inbound_mailbox?.configured)}
              label="Reply Sync"
              detail={r.inbound_mailbox?.reason || 'Not configured.'}
            />
          </div>
        </section>
      </>
    );
  };

  return (
    <CRMLayout
      title="Outreach Overview"
      subtitle="Real calculated metrics, recent activity, follow-ups, and campaign snapshot — zero demo data."
      breadcrumbs={breadcrumbs}
      roleLabel={roleLabel}
      actions={actions}
      onNavigateTab={onNavigateTab}
    >
      {feedback ? (
        <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} />
      ) : null}
      {renderBody()}
    </CRMLayout>
  );
}
