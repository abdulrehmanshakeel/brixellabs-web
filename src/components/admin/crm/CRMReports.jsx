import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  BarChart3,
  Building2,
  Calendar,
  Download,
  FileSpreadsheet,
  FolderKanban,
  Info,
  ReceiptText,
  RefreshCw,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from './CRMLayout';
import { CRMErrorState, CRMLoadingState, CRMUnauthorizedState } from './CRMStates';
import { decodeDisplayText } from '../../../utils/inquiryUtils';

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
  if (preset === 'year') {
    return { date_from: `${now.getFullYear()}-01-01`, date_to: today };
  }
  return { date_from: '', date_to: '' };
}

function BarRow({ label, count, max, accent = 'bg-[#2DD8C9]' }) {
  const pct = max > 0 ? Math.max(2, Math.round((count / max) * 100)) : 0;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs gap-2">
        <span className="text-slate-200 truncate">{decodeDisplayText(label)}</span>
        <span className="font-mono text-white font-semibold shrink-0">{count}</span>
      </div>
      <div className="h-2 rounded-full bg-white/[0.06] overflow-hidden">
        <div className={`h-full rounded-full ${accent}`} style={{ width: count > 0 ? `${pct}%` : '0%' }} />
      </div>
    </div>
  );
}

export default function CRMReports({ onNavigateTab, crmProfile, showToast }) {
  const [preset, setPreset] = useState('all');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [state, setState] = useState({ loading: true, error: null, httpStatus: null, data: null });
  const [exporting, setExporting] = useState(false);
  const seqRef = useRef(0);

  const loadReports = useCallback(async () => {
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, httpStatus: null }));
    const res = await apiClient.getCRMReports({
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
    });
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setState({
        loading: false,
        httpStatus: res.status || (res.networkError ? 0 : 500),
        error: res.networkError ? 'Cannot reach server.' : res.error || 'Failed to load reports.',
        data: null,
      });
      return;
    }
    setState({ loading: false, error: null, httpStatus: 200, data: res.data });
  }, [dateFrom, dateTo]);

  useEffect(() => {
    loadReports();
    return () => { seqRef.current += 1; };
  }, [loadReports]);

  const applyPreset = (key) => {
    setPreset(key);
    const range = getPresetRange(key);
    setDateFrom(range.date_from);
    setDateTo(range.date_to);
  };

  const handleExport = async () => {
    setExporting(true);
    const res = await apiClient.exportCRMReportsCsv({
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
    });
    setExporting(false);
    if (!res.ok) {
      showToast?.(res.error || 'CSV export failed.', 'error');
    } else {
      showToast?.('CRM report CSV exported safely.', 'success');
    }
  };

  const d = state.data;
  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: 'Reports & Analytics' },
  ];

  const canExport = Boolean(d?.visibility?.export_csv);

  return (
    <CRMLayout
      title="Reports & Analytics"
      subtitle="Live database-aggregated metrics only — zero demo or fabricated figures."
      breadcrumbs={breadcrumbs}
      roleLabel={crmProfile?.role_label || null}
      actions={
        state.httpStatus === 401 || state.httpStatus === 403 ? null : (
          <>
            <button type="button" onClick={loadReports} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white text-xs font-medium cursor-pointer">
              <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
            {canExport ? (
              <button type="button" disabled={exporting} onClick={handleExport} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer disabled:opacity-50">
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
          statusCode={state.httpStatus}
          message="Sign in with an authorized CRM account to view Reports & Analytics."
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
      ) : (
        <div className="space-y-4">
          {/* Date-Range Controls */}
          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-3 flex flex-wrap items-center gap-2 text-xs">
            <Calendar className="w-4 h-4 text-[#2DD8C9] shrink-0" />
            {[
              { id: 'all', label: 'All Time' },
              { id: '7d', label: 'Last 7d' },
              { id: '30d', label: 'Last 30d' },
              { id: '90d', label: 'Last 90d' },
              { id: 'year', label: 'This Year' },
            ].map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => applyPreset(p.id)}
                className={`px-2.5 py-1.5 rounded-lg font-medium cursor-pointer border ${preset === p.id ? 'bg-[#2DD8C9] text-[#0A1E2B] border-[#2DD8C9]' : 'bg-white/5 text-slate-200 border-white/10 hover:bg-white/10'}`}
              >
                {p.label}
              </button>
            ))}
            <div className="flex flex-wrap items-center gap-2 ml-auto">
              <input type="date" aria-label="Date from" value={dateFrom} onChange={(e) => { setPreset('custom'); setDateFrom(e.target.value); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white" />
              <span className="text-slate-400">to</span>
              <input type="date" aria-label="Date to" value={dateTo} onChange={(e) => { setPreset('custom'); setDateTo(e.target.value); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white" />
            </div>
          </div>

          {state.loading ? (
            <div className="p-8 rounded-xl border border-white/10 bg-[#0A1E2B]/80"><CRMLoadingState label="Aggregating verified CRM metrics..." /></div>
          ) : state.error ? (
            <div className="p-6 rounded-xl border border-white/10 bg-[#0A1E2B]/80"><CRMErrorState message={state.error} onRetry={loadReports} /></div>
          ) : d ? (
            <>
              <div className="rounded-xl border border-[#2DD8C9]/25 bg-[#0A1E2B]/80 px-4 py-2.5 flex items-start gap-2.5 text-xs text-slate-200">
                <ShieldCheck className="w-4 h-4 text-[#2DD8C9] shrink-0 mt-0.5" />
                <span>
                  <strong className="text-white">Verified Database Metrics</strong> · Timezone: <code className="text-[#2DD8C9]">{d.timezone}</code> · Granularity: <strong className="text-white">{d.granularity}</strong> · As of <span className="font-mono">{d.as_of_date}</span>. Sections restricted by your role ({crmProfile?.role_label || d.role}) are omitted server-side.
                </span>
              </div>

              {/* Revenue & Balances (Admin ONLY) */}
              {d.visibility.revenue && d.revenue ? (
                <section aria-label="Revenue and balances" className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <ReceiptText className="w-4 h-4 text-[#2DD8C9]" />
                      <h2 className="text-sm font-bold text-white">Revenue &amp; Outstanding Balances (Admin Only)</h2>
                    </div>
                    <span className="text-[11px] text-slate-400">
                      Excluded: {d.revenue.draft_invoices_excluded} draft, {d.revenue.cancelled_invoices_excluded} cancelled
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-300">{d.revenue.note}</p>
                  {d.revenue.by_currency.length === 0 ? (
                    <div className="rounded-lg border border-white/10 bg-[#031019]/70 p-6 text-center text-xs text-slate-400">
                      No issued invoices or recorded payments exist in this date range.
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs text-slate-200">
                        <thead className="bg-[#031019]/70 text-[11px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                          <tr>
                            <th className="py-2.5 px-3">Currency</th>
                            <th className="py-2.5 px-3">Issued #</th>
                            <th className="py-2.5 px-3">Invoiced (Not Cash)</th>
                            <th className="py-2.5 px-3">Payments Received (Cash)</th>
                            <th className="py-2.5 px-3">Pending Balance</th>
                            <th className="py-2.5 px-3">Overdue Balance</th>
                            <th className="py-2.5 px-3">Total Outstanding</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/[0.06]">
                          {d.revenue.by_currency.map((row) => (
                            <tr key={row.currency}>
                              <td className="py-2.5 px-3 font-mono font-bold text-white">{row.currency}</td>
                              <td className="py-2.5 px-3 font-mono">{row.issued_invoice_count}</td>
                              <td className="py-2.5 px-3 font-mono text-white">{Number(row.invoiced_amount).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                              <td className="py-2.5 px-3 font-mono text-emerald-300 font-semibold">{Number(row.payments_received).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                              <td className="py-2.5 px-3 font-mono text-amber-200">{Number(row.pending_balance).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                              <td className="py-2.5 px-3 font-mono text-rose-300 font-semibold">{Number(row.overdue_balance).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                              <td className="py-2.5 px-3 font-mono text-[#2DD8C9] font-bold">{Number(row.total_outstanding).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              ) : null}

              {/* KPI Strip */}
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                {d.inquiries ? (
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-4">
                    <div className="text-slate-400">Inquiries</div>
                    <div className="text-2xl font-bold text-white mt-1">{d.inquiries.total}</div>
                    <div className="text-[11px] text-[#2DD8C9] mt-1">
                      {d.inquiries.converted_to_lead} converted ({d.inquiries.conversion_rate_pct !== null ? `${d.inquiries.conversion_rate_pct}%` : 'n/a'})
                    </div>
                  </div>
                ) : null}
                {d.leads ? (
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-4">
                    <div className="text-slate-400">CRM Leads</div>
                    <div className="text-2xl font-bold text-white mt-1">{d.leads.total}</div>
                    <div className="text-[11px] text-emerald-300 mt-1">
                      {d.leads.won_count} won · {d.leads.converted_to_client_count} became clients
                    </div>
                  </div>
                ) : null}
                {d.proposals ? (
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-4">
                    <div className="text-slate-400">Proposals</div>
                    <div className="text-2xl font-bold text-white mt-1">{d.proposals.total}</div>
                    <div className="text-[11px] text-sky-300 mt-1">
                      Acceptance: {d.proposals.acceptance_rate_pct !== null ? `${d.proposals.acceptance_rate_pct}%` : 'No decisions yet'}
                    </div>
                  </div>
                ) : null}
                {d.projects ? (
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-4">
                    <div className="text-slate-400">Client Projects</div>
                    <div className="text-2xl font-bold text-white mt-1">{d.projects.total}</div>
                    <div className="text-[11px] text-purple-300 mt-1">
                      {d.projects.active} active · {d.projects.completed} completed
                    </div>
                  </div>
                ) : null}
              </div>

              {/* Detailed Breakdowns */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {d.inquiries ? (
                  <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
                    <div className="flex items-center gap-2"><BarChart3 className="w-4 h-4 text-[#2DD8C9]" /><h3 className="text-sm font-bold text-white">Inquiries by Period ({d.granularity})</h3></div>
                    {d.inquiries.by_period.length === 0 ? (
                      <p className="text-xs text-slate-400">No inquiries in this period.</p>
                    ) : (
                      <div className="space-y-2">
                        {d.inquiries.by_period.map((row) => (
                          <BarRow key={row.period} label={row.period} count={row.count} max={Math.max(...d.inquiries.by_period.map((x) => x.count), 1)} />
                        ))}
                      </div>
                    )}
                    <div className="pt-3 border-t border-white/10 space-y-2">
                      <h4 className="text-xs font-semibold text-slate-300">By Source</h4>
                      {d.inquiries.by_source.length === 0 ? (
                        <p className="text-xs text-slate-400">No inquiry sources recorded.</p>
                      ) : d.inquiries.by_source.map((row) => (
                        <BarRow key={row.source} label={row.source} count={row.count} max={Math.max(...d.inquiries.by_source.map((x) => x.count), 1)} accent="bg-sky-400" />
                      ))}
                    </div>
                  </section>
                ) : null}

                {d.leads ? (
                  <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
                    <div className="flex items-center gap-2"><TrendingUp className="w-4 h-4 text-[#2DD8C9]" /><h3 className="text-sm font-bold text-white">Leads by Stage</h3></div>
                    {d.leads.total === 0 ? (
                      <p className="text-xs text-slate-400">No CRM leads in this period.</p>
                    ) : (
                      <div className="space-y-2">
                        {d.leads.by_stage.map((row) => (
                          <BarRow key={row.stage} label={row.stage} count={row.count} max={Math.max(...d.leads.by_stage.map((x) => x.count), 1)} accent="bg-emerald-400" />
                        ))}
                      </div>
                    )}
                  </section>
                ) : null}

                {d.proposals ? (
                  <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
                    <div className="flex items-center gap-2"><FileSpreadsheet className="w-4 h-4 text-[#2DD8C9]" /><h3 className="text-sm font-bold text-white">Proposal Outcomes</h3></div>
                    {d.proposals.total === 0 ? (
                      <p className="text-xs text-slate-400">No proposals in this period.</p>
                    ) : (
                      <div className="space-y-2">
                        {d.proposals.by_status.map((row) => (
                          <BarRow key={row.status} label={row.status} count={row.count} max={Math.max(...d.proposals.by_status.map((x) => x.count), 1)} accent="bg-cyan-400" />
                        ))}
                      </div>
                    )}
                  </section>
                ) : null}

                {d.projects ? (
                  <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
                    <div className="flex items-center gap-2"><FolderKanban className="w-4 h-4 text-[#2DD8C9]" /><h3 className="text-sm font-bold text-white">Projects by Status</h3></div>
                    {d.projects.total === 0 ? (
                      <p className="text-xs text-slate-400">No CRM delivery projects in this period.</p>
                    ) : (
                      <div className="space-y-2">
                        {d.projects.by_status.map((row) => (
                          <BarRow key={row.status} label={row.status} count={row.count} max={Math.max(...d.projects.by_status.map((x) => x.count), 1)} accent="bg-purple-400" />
                        ))}
                      </div>
                    )}
                  </section>
                ) : null}

                <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3 lg:col-span-2">
                  <div className="flex items-center gap-2"><Building2 className="w-4 h-4 text-[#2DD8C9]" /><h3 className="text-sm font-bold text-white">Popular Services</h3></div>
                  {d.popular_services.length === 0 ? (
                    <p className="text-xs text-slate-400">No service data recorded in this date range.</p>
                  ) : (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      {d.popular_services.map((row) => (
                        <BarRow key={row.service} label={row.service} count={row.count} max={Math.max(...d.popular_services.map((x) => x.count), 1)} accent="bg-[#2DD8C9]" />
                      ))}
                    </div>
                  )}
                </section>
              </div>

              {/* Explicit Metric Definitions */}
              <details className="rounded-xl border border-white/10 bg-[#0A1E2B]/60 p-4 text-xs">
                <summary className="cursor-pointer font-semibold text-slate-200 inline-flex items-center gap-1.5">
                  <Info className="w-3.5 h-3.5 text-[#2DD8C9]" />
                  <span>Metric Definitions</span>
                </summary>
                <dl className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-2 text-[11px]">
                  {Object.entries(d.definitions || {}).map(([k, v]) => (
                    <div key={k}>
                      <dt className="font-mono text-[#2DD8C9]">{k}</dt>
                      <dd className="text-slate-300">{v}</dd>
                    </div>
                  ))}
                </dl>
              </details>
            </>
          ) : null}
        </div>
      )}
    </CRMLayout>
  );
}
