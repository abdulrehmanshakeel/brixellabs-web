import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  EyeOff,
  Filter,
  GitBranch,
  Info,
  RefreshCw,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from '../crm/CRMLayout';
import { CRMErrorState, CRMLoadingState, CRMUnauthorizedState } from '../crm/CRMStates';

function toIso(d) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function getPresetRange(preset) {
  const now = new Date();
  const today = toIso(now);
  if (preset === '7d') {
    const start = new Date(now);
    start.setDate(start.getDate() - 6);
    return { date_from: toIso(start), date_to: today };
  }
  if (preset === '30d') {
    const start = new Date(now);
    start.setDate(start.getDate() - 29);
    return { date_from: toIso(start), date_to: today };
  }
  if (preset === '90d') {
    const start = new Date(now);
    start.setDate(start.getDate() - 89);
    return { date_from: toIso(start), date_to: today };
  }
  return { date_from: '', date_to: '' };
}

function RateBadge({ rate, fallbackLabel = null }) {
  if (!rate) return null;
  if (rate.insufficient_sample || rate.rate_pct === null) {
    const reasonText =
      rate.reason === 'zero_denominator'
        ? 'No denominator (0)'
        : `Low sample (n=${rate.denominator} < ${rate.min_sample})`;
    return (
      <span
        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-amber-500/10 text-amber-200 border border-amber-400/25"
        title={`Percentage suppressed to avoid misleading ratio. ${rate.numerator}/${rate.denominator}`}
      >
        {fallbackLabel || reasonText}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-[#2DD8C9]/15 text-[#2DD8C9] border border-[#2DD8C9]/30">
      {rate.rate_pct}% ({rate.numerator}/{rate.denominator})
    </span>
  );
}

function MetricCard({ label, value, subtext, rate, tone = 'default' }) {
  const toneBorder =
    tone === 'accent'
      ? 'border-[#2DD8C9]/30 bg-[#0A1E2B]/90'
      : tone === 'warn'
        ? 'border-amber-400/25 bg-[#0A1E2B]/80'
        : 'border-white/10 bg-[#0A1E2B]/80';
  return (
    <div className={`rounded-xl border p-4 flex flex-col justify-between gap-2 ${toneBorder}`}>
      <div className="space-y-1">
        <p className="text-[11px] uppercase tracking-wider text-slate-400 font-medium">{label}</p>
        <p className="text-2xl font-bold font-mono text-white">{value}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2 min-h-[20px]">
        {rate ? <RateBadge rate={rate} /> : null}
        {subtext ? <span className="text-[11px] text-slate-400">{subtext}</span> : null}
      </div>
    </div>
  );
}

export default function OutreachReports({ onNavigateTab, crmProfile, showToast }) {
  const [preset, setPreset] = useState('all');
  const [filters, setFilters] = useState({
    date_from: '',
    date_to: '',
    campaign: 'all',
    owner: 'all',
    sender: 'all',
    channel: 'all',
    include_archived: false,
  });
  const [state, setState] = useState({ loading: true, error: null, httpStatus: null, data: null });
  const [exporting, setExporting] = useState(false);
  const [showDefs, setShowDefs] = useState(false);
  const seqRef = useRef(0);

  const buildQueryParams = useCallback(() => ({
    date_from: filters.date_from || undefined,
    date_to: filters.date_to || undefined,
    campaign: filters.campaign !== 'all' ? filters.campaign : undefined,
    owner: filters.owner !== 'all' ? filters.owner : undefined,
    sender: filters.sender !== 'all' ? filters.sender : undefined,
    channel: filters.channel !== 'all' ? filters.channel : undefined,
    include_archived: filters.include_archived ? 'true' : 'false',
  }), [filters]);

  const loadReports = useCallback(async () => {
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, httpStatus: null }));
    const res = await apiClient.getOutreachReports(buildQueryParams());
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setState({
        loading: false,
        httpStatus: res.status || (res.networkError ? 0 : 500),
        error: res.networkError ? 'Cannot reach Django API server.' : res.error || 'Failed to load outreach reports.',
        data: null,
      });
      return;
    }
    setState({ loading: false, error: null, httpStatus: 200, data: res.data });
  }, [buildQueryParams]);

  useEffect(() => {
    loadReports();
    return () => { seqRef.current += 1; };
  }, [loadReports]);

  const applyPreset = (key) => {
    setPreset(key);
    const range = getPresetRange(key);
    setFilters((prev) => ({ ...prev, date_from: range.date_from, date_to: range.date_to }));
  };

  const resetFilters = () => {
    setPreset('all');
    setFilters({
      date_from: '',
      date_to: '',
      campaign: 'all',
      owner: 'all',
      sender: 'all',
      channel: 'all',
      include_archived: false,
    });
  };

  const handleExport = async () => {
    setExporting(true);
    const res = await apiClient.exportOutreachReportsCsv(buildQueryParams());
    setExporting(false);
    if (!res.ok) {
      showToast?.(res.error || 'CSV export failed.', 'error');
    } else {
      showToast?.('Outreach report CSV exported safely.', 'success');
    }
  };

  const d = state.data;
  const m = d?.metrics;
  const r = d?.rates;
  const rec = d?.reconciliation;
  const canExport = Boolean(d?.visibility?.export_csv);

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'Outreach', tabId: 'outreach:overview' },
    { label: 'Reports' },
  ];

  const allReconciled = rec
    ? rec.total_sent_equals_accepted_plus_delivered &&
      rec.bounced_equals_hard_plus_soft &&
      rec.meetings_total_check
    : false;

  const isEmptyReport =
    m &&
    m.prospects_added === 0 &&
    m.total_sent === 0 &&
    m.replies === 0 &&
    m.meetings_booked === 0 &&
    (d?.sequence_step_performance?.length || 0) === 0 &&
    (d?.owner_follow_up_completion?.length || 0) === 0;

  return (
    <CRMLayout
      title="Outreach Reports"
      subtitle="Verified database aggregates across prospects, delivery, replies, meetings, CRM conversions, sequences, and follow-ups."
      breadcrumbs={breadcrumbs}
      roleLabel={crmProfile?.role_label || null}
      actions={
        state.httpStatus === 401 || state.httpStatus === 403 ? null : (
          <>
            <button
              type="button"
              onClick={loadReports}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white text-xs font-medium hover:bg-white/10 cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
            {canExport ? (
              <button
                type="button"
                disabled={exporting || state.loading}
                onClick={handleExport}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold hover:bg-[#2DD8C9]/90 cursor-pointer disabled:opacity-50"
              >
                <Download className="w-3.5 h-3.5" />
                <span>{exporting ? 'Exporting...' : 'Export CSV'}</span>
              </button>
            ) : null}
          </>
        )
      }
      onNavigateTab={onNavigateTab}
    >
      {state.httpStatus === 401 || state.httpStatus === 403 ? (
        <CRMUnauthorizedState
          status={state.httpStatus}
          message={state.error || 'You do not have permission to view Outreach Reports.'}
          onNavigateTab={onNavigateTab}
        />
      ) : (
        <div className="space-y-5">
          {/* Filter Bar */}
          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/90 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-white">
                <Filter className="w-3.5 h-3.5 text-[#2DD8C9]" />
                <span>Filters</span>
                {d?.timezone ? (
                  <span className="text-[10px] font-mono text-slate-400">({d.timezone})</span>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {[
                  { key: 'all', label: 'All Time' },
                  { key: '7d', label: '7D' },
                  { key: '30d', label: '30D' },
                  { key: '90d', label: '90D' },
                ].map((p) => (
                  <button
                    key={p.key}
                    type="button"
                    onClick={() => applyPreset(p.key)}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-medium border cursor-pointer ${
                      preset === p.key
                        ? 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/40'
                        : 'bg-white/5 text-slate-300 border-white/10 hover:bg-white/10'
                    }`}
                  >
                    {p.label}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={resetFilters}
                  className="px-2.5 py-1 rounded-md text-[11px] text-slate-400 hover:text-white cursor-pointer"
                >
                  Reset
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5">
              <label className="text-[11px] text-slate-400 space-y-1">
                <span>Date From</span>
                <input
                  type="date"
                  value={filters.date_from}
                  onChange={(e) => {
                    setPreset('custom');
                    setFilters((prev) => ({ ...prev, date_from: e.target.value }));
                  }}
                  className="w-full rounded-lg border border-white/15 bg-[#031019] px-2.5 py-1.5 text-xs text-white"
                />
              </label>
              <label className="text-[11px] text-slate-400 space-y-1">
                <span>Date To</span>
                <input
                  type="date"
                  value={filters.date_to}
                  onChange={(e) => {
                    setPreset('custom');
                    setFilters((prev) => ({ ...prev, date_to: e.target.value }));
                  }}
                  className="w-full rounded-lg border border-white/15 bg-[#031019] px-2.5 py-1.5 text-xs text-white"
                />
              </label>
              <label className="text-[11px] text-slate-400 space-y-1">
                <span>Campaign</span>
                <select
                  value={filters.campaign}
                  onChange={(e) => setFilters((prev) => ({ ...prev, campaign: e.target.value }))}
                  className="w-full rounded-lg border border-white/15 bg-[#031019] px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="all">All Campaigns</option>
                  {(d?.filter_options?.campaigns || []).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.status})
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-[11px] text-slate-400 space-y-1">
                <span>Owner</span>
                <select
                  value={filters.owner}
                  onChange={(e) => setFilters((prev) => ({ ...prev, owner: e.target.value }))}
                  className="w-full rounded-lg border border-white/15 bg-[#031019] px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="all">All Owners</option>
                  <option value="unassigned">Unassigned</option>
                  {(d?.filter_options?.owners || []).map((u) => (
                    <option key={u.id} value={String(u.id)}>
                      {u.username}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-[11px] text-slate-400 space-y-1">
                <span>Sender</span>
                <select
                  value={filters.sender}
                  onChange={(e) => setFilters((prev) => ({ ...prev, sender: e.target.value }))}
                  className="w-full rounded-lg border border-white/15 bg-[#031019] px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="all">All Senders</option>
                  {(d?.filter_options?.senders || []).map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-[11px] text-slate-400 space-y-1">
                <span>Channel</span>
                <select
                  value={filters.channel}
                  onChange={(e) => setFilters((prev) => ({ ...prev, channel: e.target.value }))}
                  className="w-full rounded-lg border border-white/15 bg-[#031019] px-2.5 py-1.5 text-xs text-white capitalize"
                >
                  {(d?.filter_options?.channels || ['all', 'email', 'linkedin', 'whatsapp', 'sms', 'call']).map((ch) => (
                    <option key={ch} value={ch}>
                      {ch === 'all' ? 'All Channels' : ch}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={filters.include_archived}
                  onChange={(e) => setFilters((prev) => ({ ...prev, include_archived: e.target.checked }))}
                  className="rounded border-white/20 bg-[#031019] accent-[#2DD8C9]"
                />
                <span>Include archived prospects & campaigns</span>
              </label>
              {d?.min_sample_size ? (
                <span className="text-[11px] text-slate-400 inline-flex items-center gap-1">
                  <Info className="w-3.5 h-3.5 text-[#2DD8C9]" />
                  Percentages suppressed when denominator &lt; {d.min_sample_size}
                </span>
              ) : null}
            </div>
          </div>

          {state.loading && !d ? (
            <CRMLoadingState title="Calculating verified outreach metrics..." subtitle="Aggregating live database records only." />
          ) : state.error ? (
            <CRMErrorState title="Could not load Outreach Reports" message={state.error} onRetry={loadReports} />
          ) : d ? (
            <>
              {/* Reconciliation & Non-Email Banner */}
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/10 bg-[#031019]/80 px-4 py-2.5 text-xs">
                <div className="flex items-center gap-2 text-slate-200">
                  {allReconciled ? (
                    <CheckCircle2 className="w-4 h-4 text-[#2DD8C9]" />
                  ) : (
                    <AlertTriangle className="w-4 h-4 text-amber-300" />
                  )}
                  <span>
                    Source reconciliation:{' '}
                    <strong className="text-white">{allReconciled ? 'Verified' : 'Check Needed'}</strong>
                    {' · '}
                    {rec.test_mode_messages_excluded} test-mode send(s) excluded
                    {' · '}
                    {rec.archived_prospects_included ? 'Archived included' : 'Archived excluded'}
                  </span>
                </div>
                {!d.filters.email_metrics_applicable ? (
                  <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-200 border border-amber-400/30 text-[11px]">
                    Non-email channel selected — email delivery/reply counts set to 0
                  </span>
                ) : null}
              </div>

              {isEmptyReport ? (
                <div className="rounded-xl border border-dashed border-white/15 bg-[#0A1E2B]/60 p-10 text-center space-y-2">
                  <BarChart3 className="w-8 h-8 text-slate-500 mx-auto" />
                  <h3 className="text-sm font-semibold text-white">No matching outreach records</h3>
                  <p className="text-xs text-slate-400 max-w-md mx-auto">
                    Zero fabricated or demo numbers are shown. Adjust your filters or begin logging prospects, messages, sequences, or consultations.
                  </p>
                </div>
              ) : null}

              {/* KPI Grid: Funnel & Delivery */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <MetricCard label="Prospects Added" value={m.prospects_added} subtext={`Qualified: ${m.prospects_qualified}`} rate={r.qualification_rate} tone="accent" />
                <MetricCard label="First Outreach (Unique)" value={m.first_outreach} subtext="Distinct contacted prospects" rate={r.first_outreach_rate} />
                <MetricCard label="Total Sent (Live)" value={m.total_sent} subtext={`Accepted-only (unconfirmed): ${m.accepted_only}`} />
                <MetricCard label="Provider-Confirmed Delivery" value={m.provider_confirmed_delivery} subtext="Excludes accepted-only handoffs" rate={r.confirmed_delivery_rate} tone="accent" />
                <MetricCard label="Bounces & Failures" value={m.bounced + m.failed} subtext={`Hard: ${m.hard_bounced} · Soft: ${m.soft_bounced} · Failed: ${m.failed}`} rate={r.bounce_failure_rate} tone="warn" />
                <MetricCard label="Replies Received" value={m.replies} subtext="Distinct reply threads" rate={r.reply_rate} />
                <MetricCard label="Positive Replies" value={m.positive_replies} subtext="Classified Interested" rate={r.positive_reply_rate} />
                <MetricCard label="Unsubscribes / Suppressions" value={m.active_suppressions} subtext={`Unsub stage: ${m.prospects_unsubscribed} · Blocked msgs: ${m.suppressed_messages}`} rate={r.unsubscribe_rate} tone="warn" />
              </div>

              {/* Meetings & CRM Conversions */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
                <MetricCard label="Meetings Booked" value={m.meetings_booked} subtext={`Cancelled: ${m.meetings_cancelled} · No-show: ${m.meetings_no_show}`} rate={r.meeting_booked_rate} />
                <MetricCard label="Meetings Attended" value={m.meetings_attended} subtext="Status = attended" rate={r.meeting_attendance_rate} />
                <MetricCard label="Converted → CRM Lead" value={m.converted_to_lead} subtext={`Qualified leads: ${m.qualified_leads}`} rate={r.lead_conversion_rate} tone="accent" />
                <MetricCard label="Converted → CRM Deal" value={m.converted_to_deal} subtext={`Won deals: ${m.won_deals}`} rate={r.deal_conversion_rate} />
                <MetricCard label="Converted → CRM Client" value={m.converted_to_client} subtext="Distinct linked clients" rate={r.client_conversion_rate} tone="accent" />
              </div>

              {/* Opens Caveat Panel */}
              <div className="rounded-xl border border-amber-400/30 bg-amber-500/5 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-start gap-3">
                  <EyeOff className="w-5 h-5 text-amber-300 shrink-0 mt-0.5" />
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-xs font-semibold text-amber-200 uppercase tracking-wider">
                        Opens (Estimate Only — Not Proof of Reading)
                      </h3>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-amber-500/15 text-amber-200 border border-amber-400/30">
                        Estimate: {d.opens_tracking.opens_estimate}
                      </span>
                      <RateBadge rate={d.opens_tracking.open_rate_estimate} />
                    </div>
                    <p className="text-[11px] text-slate-300">{d.opens_tracking.disclaimer}</p>
                  </div>
                </div>
              </div>

              {/* Channel Breakdown */}
              <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/90 overflow-hidden">
                <div className="px-4 py-3 border-b border-white/10 flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-white">Channel Activity Breakdown</h3>
                  <span className="text-[11px] text-slate-400">{d.channel_breakdown.length} channel(s)</span>
                </div>
                {d.channel_breakdown.length === 0 ? (
                  <p className="p-6 text-xs text-slate-400 text-center">No channel activities recorded for the selected filters.</p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs text-left">
                      <thead className="bg-white/[0.03] text-slate-400 uppercase text-[10px]">
                        <tr>
                          <th className="px-4 py-2.5">Channel</th>
                          <th className="px-4 py-2.5 text-right">Activities</th>
                          <th className="px-4 py-2.5 text-right">Sent / Completed</th>
                          <th className="px-4 py-2.5 text-right">Reminders</th>
                          <th className="px-4 py-2.5 text-right">Blocked</th>
                          <th className="px-4 py-2.5 text-right">Failed</th>
                          <th className="px-4 py-2.5 text-right">Email Sent / Delivered</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/5 text-slate-200">
                        {d.channel_breakdown.map((row) => (
                          <tr key={row.channel} className="hover:bg-white/[0.02]">
                            <td className="px-4 py-2.5 font-medium capitalize text-white">{row.channel}</td>
                            <td className="px-4 py-2.5 text-right font-mono">{row.total}</td>
                            <td className="px-4 py-2.5 text-right font-mono">{row.sent_or_completed}</td>
                            <td className="px-4 py-2.5 text-right font-mono">{row.reminders}</td>
                            <td className="px-4 py-2.5 text-right font-mono">{row.blocked}</td>
                            <td className="px-4 py-2.5 text-right font-mono">{row.failed}</td>
                            <td className="px-4 py-2.5 text-right font-mono text-[#2DD8C9]">
                              {row.email_messages_sent !== undefined
                                ? `${row.email_messages_sent} / ${row.email_provider_delivered}`
                                : '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Sequence Step Performance & Owner Follow-Up Completion */}
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/90 overflow-hidden">
                  <div className="px-4 py-3 border-b border-white/10 flex items-center gap-2">
                    <GitBranch className="w-4 h-4 text-[#2DD8C9]" />
                    <h3 className="text-sm font-semibold text-white">Sequence Step Performance</h3>
                  </div>
                  {d.sequence_step_performance.length === 0 ? (
                    <p className="p-6 text-xs text-slate-400 text-center">No sequence execution logs in scope.</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-white/[0.03] text-slate-400 uppercase text-[10px]">
                          <tr>
                            <th className="px-3 py-2">Sequence / Step</th>
                            <th className="px-3 py-2 text-right">Runs</th>
                            <th className="px-3 py-2 text-right">Prospects</th>
                            <th className="px-3 py-2 text-right">Done</th>
                            <th className="px-3 py-2 text-right">Paused/Stop</th>
                            <th className="px-3 py-2 text-right">Failed</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/5 text-slate-200">
                          {d.sequence_step_performance.map((s) => (
                            <tr key={`${s.sequence_id}-${s.step_order}-${s.step_type}`} className="hover:bg-white/[0.02]">
                              <td className="px-3 py-2">
                                <div className="font-medium text-white">{s.sequence_name}</div>
                                <div className="text-[10px] text-slate-400">
                                  Step {s.step_order} · {s.step_type}
                                </div>
                              </td>
                              <td className="px-3 py-2 text-right font-mono">{s.total_executions}</td>
                              <td className="px-3 py-2 text-right font-mono">{s.unique_prospects}</td>
                              <td className="px-3 py-2 text-right font-mono text-[#2DD8C9]">{s.executed + s.completed}</td>
                              <td className="px-3 py-2 text-right font-mono">{s.paused_or_stopped}</td>
                              <td className="px-3 py-2 text-right">
                                <div className="inline-flex items-center gap-1 font-mono">
                                  <span>{s.failed}</span>
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/90 overflow-hidden">
                  <div className="px-4 py-3 border-b border-white/10 flex items-center gap-2">
                    <Users className="w-4 h-4 text-[#2DD8C9]" />
                    <h3 className="text-sm font-semibold text-white">Owner Follow-Up Completion</h3>
                  </div>
                  {d.owner_follow_up_completion.length === 0 ? (
                    <p className="p-6 text-xs text-slate-400 text-center">No Outreach-linked follow-up tasks in scope.</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-white/[0.03] text-slate-400 uppercase text-[10px]">
                          <tr>
                            <th className="px-3 py-2">Owner</th>
                            <th className="px-3 py-2 text-right">Total</th>
                            <th className="px-3 py-2 text-right">Completed</th>
                            <th className="px-3 py-2 text-right">Open</th>
                            <th className="px-3 py-2 text-right">Overdue</th>
                            <th className="px-3 py-2 text-right">Rate</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/5 text-slate-200">
                          {d.owner_follow_up_completion.map((ow) => (
                            <tr key={ow.owner_id ?? 'unassigned'} className="hover:bg-white/[0.02]">
                              <td className="px-3 py-2 font-medium text-white">{ow.owner_name}</td>
                              <td className="px-3 py-2 text-right font-mono">{ow.total}</td>
                              <td className="px-3 py-2 text-right font-mono text-[#2DD8C9]">{ow.completed}</td>
                              <td className="px-3 py-2 text-right font-mono">{ow.open}</td>
                              <td className={`px-3 py-2 text-right font-mono ${ow.overdue > 0 ? 'text-rose-300' : ''}`}>
                                {ow.overdue}
                              </td>
                              <td className="px-3 py-2 text-right">
                                <RateBadge rate={ow.completion_rate} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </div>

              {/* Metric Definitions & Denominators Accordion */}
              <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
                <button
                  type="button"
                  onClick={() => setShowDefs((v) => !v)}
                  className="w-full px-4 py-3 flex items-center justify-between text-left text-xs font-semibold text-white hover:bg-white/[0.03] cursor-pointer"
                >
                  <span className="inline-flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 text-[#2DD8C9]" />
                    Metric Definitions &amp; Denominators ({Object.keys(d.definitions || {}).length})
                  </span>
                  {showDefs ? <ChevronUp className="w-4 h-4 text-slate-400" /> : <ChevronDown className="w-4 h-4 text-slate-400" />}
                </button>
                {showDefs ? (
                  <div className="border-t border-white/10 divide-y divide-white/5 text-xs">
                    {Object.entries(d.definitions || {}).map(([key, def]) => (
                      <div key={key} className="px-4 py-2.5 grid grid-cols-1 md:grid-cols-4 gap-2">
                        <div className="font-medium text-white">{def.label}</div>
                        <div className="md:col-span-2 text-slate-300">{def.definition}</div>
                        <div className="text-[11px] font-mono text-[#2DD8C9]">
                          {def.denominator ? `Denominator: ${def.denominator}` : 'Count / Policy'}
                        </div>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            </>
          ) : null}
        </div>
      )}
    </CRMLayout>
  );
}

