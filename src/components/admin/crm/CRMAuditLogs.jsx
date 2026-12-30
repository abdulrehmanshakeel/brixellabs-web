import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  Clock,
  RefreshCw,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from './CRMLayout';
import { CRMErrorState, CRMLoadingState, CRMUnauthorizedState } from './CRMStates';
import { decodeDisplayText, formatInquiryDate } from '../../../utils/inquiryUtils';

export default function CRMAuditLogs({ onNavigateTab, crmProfile }) {
  const [state, setState] = useState({
    loading: true,
    error: null,
    httpStatus: null,
    results: [],
    count: 0,
    page: 1,
    totalPages: 1,
    categories: [],
    actors: [],
  });
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('all');
  const [actor, setActor] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [page, setPage] = useState(1);
  const seqRef = useRef(0);

  const loadLogs = useCallback(async () => {
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, httpStatus: null }));
    const res = await apiClient.getCRMAuditLogs({
      q: search.trim() || undefined,
      category: category !== 'all' ? category : undefined,
      actor: actor || undefined,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
      page,
      page_size: 25,
    });
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setState((prev) => ({
        ...prev,
        loading: false,
        httpStatus: res.status || (res.networkError ? 0 : 500),
        error: res.networkError ? 'Cannot reach server.' : res.error || 'Failed to load activity logs.',
      }));
      return;
    }
    setState({
      loading: false,
      error: null,
      httpStatus: 200,
      results: res.data.results || [],
      count: res.data.count ?? 0,
      page: res.data.page ?? page,
      totalPages: res.data.total_pages ?? 1,
      categories: res.data.categories || [],
      actors: res.data.actors || [],
    });
  }, [search, category, actor, dateFrom, dateTo, page]);

  useEffect(() => {
    loadLogs();
    return () => { seqRef.current += 1; };
  }, [loadLogs]);

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: 'Activity Logs' },
  ];

  return (
    <CRMLayout
      title="CRM Activity Logs"
      subtitle="Append-only, secret-redacted audit ledger across CRM and administrative actions."
      breadcrumbs={breadcrumbs}
      roleLabel={crmProfile?.role_label || null}
      actions={
        state.httpStatus === 401 || state.httpStatus === 403 ? null : (
          <button type="button" onClick={loadLogs} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white text-xs font-medium cursor-pointer">
            <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        )
      }
      onNavigateTab={onNavigateTab}
    >
      {state.httpStatus === 401 || state.httpStatus === 403 ? (
        <CRMUnauthorizedState
          statusCode={state.httpStatus}
          message="CRM Activity Logs are strictly restricted to CRM Admin accounts."
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
      ) : (
        <div className="space-y-4">
          <div className="rounded-xl border border-[#2DD8C9]/25 bg-[#0A1E2B]/80 px-4 py-2.5 flex items-start gap-2.5 text-xs text-slate-200">
            <ShieldCheck className="w-4 h-4 text-[#2DD8C9] shrink-0 mt-0.5" />
            <span>
              <strong className="text-white">Append-Only &amp; Masked:</strong> Audit logs cannot be edited or deleted via the API or UI. Passwords, API keys, bearer tokens, DB URLs, and card patterns are automatically redacted before display.
            </span>
          </div>

          {/* Filters */}
          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-3 flex flex-wrap items-center gap-2 text-xs">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="search"
                aria-label="Search activity logs"
                placeholder="Search action, details, actor..."
                value={search}
                onChange={(e) => { setSearch(e.target.value); setPage(1); }}
                className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-white"
              />
            </div>
            <select aria-label="Filter by category" value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
              <option value="all">All Categories</option>
              {state.categories.map((cat) => <option key={cat} value={cat}>{cat}</option>)}
            </select>
            <select aria-label="Filter by actor" value={actor} onChange={(e) => { setActor(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
              <option value="">All Actors</option>
              {state.actors.map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
            <input type="date" aria-label="Log date from" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white" />
            <input type="date" aria-label="Log date to" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white" />
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 overflow-hidden">
            {state.loading ? (
              <div className="p-6"><CRMLoadingState label="Loading activity logs..." /></div>
            ) : state.error ? (
              <div className="p-6"><CRMErrorState message={state.error} onRetry={loadLogs} /></div>
            ) : state.results.length === 0 ? (
              <div className="p-10 text-center space-y-2 text-xs">
                <Activity className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
                <h3 className="text-sm font-semibold text-white">No matching activity events</h3>
                <p className="text-slate-400">Adjust your filters or perform an audited action in the CRM.</p>
              </div>
            ) : (
              <ul className="divide-y divide-white/[0.06] text-xs">
                {state.results.map((log) => (
                  <li key={log.id} className="p-4 flex flex-col sm:flex-row sm:items-start justify-between gap-2 hover:bg-white/[0.02]">
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-white">{decodeDisplayText(log.action)}</span>
                        <span className="px-2 py-0.5 rounded bg-white/5 border border-white/10 text-[10px] font-mono text-[#2DD8C9]">{log.user}</span>
                        {log.ip_address ? <span className="text-[10px] font-mono text-slate-500">{log.ip_address}</span> : null}
                      </div>
                      <p className="text-slate-300 break-words">{decodeDisplayText(log.details)}</p>
                    </div>
                    <div className="inline-flex items-center gap-1 text-[11px] font-mono text-slate-400 shrink-0">
                      <Clock className="w-3 h-3" />
                      <span>{formatInquiryDate(log.timestamp)}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}

            {!state.loading && state.count > 0 ? (
              <div className="px-4 py-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-300">
                <span>Page <strong className="text-white">{state.page}</strong> of <strong className="text-white">{state.totalPages}</strong> ({state.count} events)</span>
                <div className="flex items-center gap-2">
                  <button type="button" aria-label="Previous logs page" disabled={state.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronLeft className="w-3.5 h-3.5" /></button>
                  <button type="button" aria-label="Next logs page" disabled={state.page >= state.totalPages} onClick={() => setPage((p) => Math.min(state.totalPages, p + 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronRight className="w-3.5 h-3.5" /></button>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      )}
    </CRMLayout>
  );
}

