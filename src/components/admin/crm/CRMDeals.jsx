import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileSpreadsheet,
  History,
  Kanban,
  Plus,
  RefreshCw,
  Search,
  User,
  X,
  XCircle,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { ConfirmationModal } from '../../common/ConfirmationModal';
import { CRMLayout } from './CRMLayout';
import { CRMErrorState, CRMFeedbackBanner, CRMLoadingState, CRMUnauthorizedState } from './CRMStates';
import { decodeDisplayText, formatInquiryDate } from '../../../utils/inquiryUtils';

const DEAL_STAGES = ['Discovery', 'Qualified', 'Proposal', 'Negotiation', 'Won', 'Lost'];
const CURRENCIES = ['USD', 'EUR', 'GBP', 'PKR', 'CAD', 'AUD', 'AED'];

const STAGE_BADGE = {
  Discovery: 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35',
  Qualified: 'bg-sky-400/15 text-sky-200 border-sky-400/35',
  Proposal: 'bg-purple-400/15 text-purple-200 border-purple-400/35',
  Negotiation: 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  Won: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  Lost: 'bg-rose-500/15 text-rose-200 border-rose-500/35',
};

const EMPTY_CREATE = {
  title: '',
  linkType: 'lead',
  lead: '',
  client: '',
  service: '',
  scope: '',
  estimated_value: '',
  currency: 'USD',
  stage: 'Discovery',
  expected_close_date: '',
  owner: '',
};

export default function CRMDeals({ onNavigateTab, crmProfile, showToast }) {
  const canWrite = Boolean(crmProfile ? crmProfile.can_write : false);

  const [listState, setListState] = useState({
    loading: true,
    error: null,
    status: null,
    results: [],
    count: 0,
    page: 1,
    totalPages: 1,
    summary: { stages: DEAL_STAGES.map((s) => ({ stage: s, count: 0 })), total_deals: 0, active_value_by_currency: [] },
  });

  const [leadsOptions, setLeadsOptions] = useState([]);
  const [clientsOptions, setClientsOptions] = useState([]);
  const [owners, setOwners] = useState([]);

  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [stageFilter, setStageFilter] = useState('all');
  const [currencyFilter, setCurrencyFilter] = useState('all');
  const [sortBy, setSortBy] = useState('-created_at');
  const [page, setPage] = useState(1);

  const [selectedId, setSelectedId] = useState(null);
  const [detailState, setDetailState] = useState({ loading: false, error: null, data: null });
  const [editDraft, setEditDraft] = useState(null);
  const [detailBusy, setDetailBusy] = useState(false);
  const [detailFeedback, setDetailFeedback] = useState(null);

  const [confirmOutcome, setConfirmOutcome] = useState(null); // { type: 'won' | 'lost', deal }
  const [lostReason, setLostReason] = useState('');

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(EMPTY_CREATE);
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState('');
  const [feedback, setFeedback] = useState(null);

  const listSeqRef = useRef(0);
  const detailSeqRef = useRef(0);

  useEffect(() => {
    const trimmed = searchInput.trim();
    if (trimmed === debouncedSearch) return undefined;
    const t = setTimeout(() => { setDebouncedSearch(trimmed); setPage(1); }, 250);
    return () => clearTimeout(t);
  }, [searchInput, debouncedSearch]);

  useEffect(() => {
    let active = true;
    (async () => {
      const [ownersRes, leadsRes, clientsRes] = await Promise.all([
        apiClient.getCRMDealOwners(),
        apiClient.getCRMLeads(),
        apiClient.getCRMClients(),
      ]);
      if (!active) return;
      if (ownersRes.ok && Array.isArray(ownersRes.data)) setOwners(ownersRes.data);
      if (leadsRes.ok && Array.isArray(leadsRes.data)) setLeadsOptions(leadsRes.data);
      else if (leadsRes.ok && Array.isArray(leadsRes.data?.results)) setLeadsOptions(leadsRes.data.results);
      if (clientsRes.ok && Array.isArray(clientsRes.data)) setClientsOptions(clientsRes.data);
      else if (clientsRes.ok && Array.isArray(clientsRes.data?.results)) setClientsOptions(clientsRes.data.results);
    })();
    return () => { active = false; };
  }, []);

  const loadDeals = useCallback(async () => {
    const seq = ++listSeqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    const res = await apiClient.getCRMDeals({
      q: debouncedSearch || undefined,
      stage: stageFilter !== 'all' ? stageFilter : undefined,
      currency: currencyFilter !== 'all' ? currencyFilter : undefined,
      sort: sortBy,
      page,
      page_size: 12,
    });
    if (seq !== listSeqRef.current) return;
    if (!res.ok) {
      setListState((prev) => ({
        ...prev,
        loading: false,
        error: res.networkError ? 'Cannot reach the Django API server.' : res.error || 'Failed to load deals.',
        status: res.status || (res.networkError ? 0 : 500),
      }));
      return;
    }
    setListState((prev) => ({
      loading: false,
      error: null,
      status: 200,
      results: res.data.results || [],
      count: res.data.count ?? 0,
      page: res.data.page ?? page,
      totalPages: res.data.total_pages ?? 1,
      summary: res.data.summary || prev.summary,
    }));
  }, [debouncedSearch, stageFilter, currencyFilter, sortBy, page]);

  useEffect(() => {
    loadDeals();
    return () => { listSeqRef.current += 1; };
  }, [loadDeals]);

  const hydrateDraft = (deal) => {
    setEditDraft({
      title: decodeDisplayText(deal.title || ''),
      service: decodeDisplayText(deal.service || ''),
      scope: decodeDisplayText(deal.scope || ''),
      estimated_value: String(deal.estimated_value ?? ''),
      currency: deal.currency || 'USD',
      stage: deal.stage || 'Discovery',
      expected_close_date: deal.expected_close_date || '',
      owner: deal.owner ? String(deal.owner) : '',
    });
  };

  const openDealDetail = useCallback(async (id) => {
    if (!id) return;
    setSelectedId(id);
    setEditDraft(null);
    setDetailFeedback(null);
    const seq = ++detailSeqRef.current;
    setDetailState({ loading: true, error: null, data: null });
    const res = await apiClient.getCRMDeal(id);
    if (seq !== detailSeqRef.current) return;
    if (!res.ok) {
      setDetailState({ loading: false, error: res.error || 'Could not load deal.', data: null });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
  }, []);

  useEffect(() => {
    const deepId = new URLSearchParams(window.location.search).get('deal');
    if (deepId) openDealDetail(deepId);
  }, [openDealDetail]);

  const closeDetail = () => {
    detailSeqRef.current += 1;
    setSelectedId(null);
    setEditDraft(null);
    setDetailState({ loading: false, error: null, data: null });
    setDetailFeedback(null);
  };

  const handleSaveDetail = async (e) => {
    e.preventDefault();
    if (!canWrite || !detailState.data || !editDraft || detailBusy) return;
    const val = Number(editDraft.estimated_value);
    if (!Number.isFinite(val) || val < 0) {
      setDetailFeedback({ type: 'error', message: 'Estimated value must be zero or greater.' });
      return;
    }
    setDetailBusy(true);
    const res = await apiClient.updateCRMDeal(detailState.data.id, {
      title: editDraft.title.trim(),
      service: editDraft.service.trim(),
      scope: editDraft.scope.trim(),
      estimated_value: val.toFixed(2),
      currency: editDraft.currency,
      stage: editDraft.stage,
      expected_close_date: editDraft.expected_close_date || null,
      owner: editDraft.owner ? Number(editDraft.owner) : null,
    });
    setDetailBusy(false);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not save deal.' });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
    setDetailFeedback({ type: 'success', message: 'Deal saved.' });
    loadDeals();
  };

  const executeConfirmOutcome = async () => {
    if (!confirmOutcome) return;
    const { type, deal } = confirmOutcome;
    setConfirmOutcome(null);
    setDetailBusy(true);
    const res = type === 'won'
      ? await apiClient.markCRMDealWon(deal.id)
      : await apiClient.markCRMDealLost(deal.id, lostReason.trim());
    setDetailBusy(false);
    setLostReason('');
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not update deal outcome.' });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
    setDetailFeedback({ type: 'success', message: `Deal marked ${type === 'won' ? 'Won' : 'Lost'}.` });
    showToast?.(`Deal marked ${type === 'won' ? 'Won' : 'Lost'}.`, 'success');
    loadDeals();
  };

  const handleCreateDeal = async (e) => {
    e.preventDefault();
    setCreateError('');
    if (createForm.title.trim().length < 2) {
      setCreateError('Deal title is required (at least 2 characters).');
      return;
    }
    const val = Number(createForm.estimated_value);
    if (createForm.estimated_value === '' || !Number.isFinite(val) || val < 0) {
      setCreateError('Estimated value must be a non-negative number.');
      return;
    }
    const leadId = createForm.linkType === 'lead' ? createForm.lead : '';
    const clientId = createForm.linkType === 'client' ? createForm.client : '';
    if (!leadId && !clientId) {
      setCreateError('Select a linked lead or client.');
      return;
    }

    setCreateBusy(true);
    const res = await apiClient.createCRMDeal({
      title: createForm.title.trim(),
      lead: leadId || null,
      client: clientId || null,
      service: createForm.service.trim(),
      scope: createForm.scope.trim(),
      estimated_value: val.toFixed(2),
      currency: createForm.currency,
      stage: createForm.stage,
      expected_close_date: createForm.expected_close_date || null,
      owner: createForm.owner ? Number(createForm.owner) : null,
    });
    setCreateBusy(false);
    if (!res.ok) {
      setCreateError(res.error || 'Could not create deal.');
      return;
    }
    setIsCreateOpen(false);
    setCreateForm(EMPTY_CREATE);
    setFeedback({ type: 'success', message: `Deal "${decodeDisplayText(res.data.title)}" created.` });
    loadDeals();
  };

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: 'Pipeline & Deals' },
  ];

  const actions = (
    <>
      <button type="button" onClick={loadDeals} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-medium cursor-pointer">
        <RefreshCw className={`w-3.5 h-3.5 ${listState.loading ? 'animate-spin' : ''}`} />
        <span>Refresh</span>
      </button>
      {canWrite ? (
        <button type="button" onClick={() => { setCreateError(''); setCreateForm(EMPTY_CREATE); setIsCreateOpen(true); }} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer">
          <Plus className="w-3.5 h-3.5" /><span>New Deal</span>
        </button>
      ) : null}
    </>
  );

  return (
    <CRMLayout title="Pipeline & Deals" subtitle="Track deal opportunities linked to leads and clients (no payment processing in this phase)." breadcrumbs={breadcrumbs} roleLabel={crmProfile?.role_label || null} actions={actions} onNavigateTab={onNavigateTab}>
      {listState.status === 401 || listState.status === 403 ? (
        <CRMUnauthorizedState statusCode={listState.status} message="You do not have permission to access Pipeline & Deals." onGoBack={() => onNavigateTab?.('crm:overview')} />
      ) : (
        <>
          <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />

          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center gap-3 text-xs text-slate-300">
              <span>Total Deals: <strong className="text-white">{listState.summary.total_deals}</strong></span>
              {(listState.summary.active_value_by_currency || []).map((c) => (
                <span key={c.currency} className="px-2 py-0.5 rounded bg-[#0A1E2B] border border-[#2DD8C9]/30 text-[#2DD8C9] font-mono">
                  {c.currency} {Number(c.total).toLocaleString()}
                </span>
              ))}
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
              {(listState.summary.stages || []).map((row) => (
                <button key={row.stage} type="button" onClick={() => { setStageFilter(stageFilter === row.stage ? 'all' : row.stage); setPage(1); }} className={`text-left rounded-xl border p-3 cursor-pointer ${stageFilter === row.stage ? 'border-[#2DD8C9] bg-[#2DD8C9]/10' : 'border-white/10 bg-[#0A1E2B]/85 hover:border-[#2DD8C9]/50'}`}>
                  <div className="text-[11px] text-slate-300">{row.stage}</div>
                  <div className="text-lg font-bold text-white mt-0.5">{row.count}</div>
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-3 flex flex-wrap items-center gap-2 text-xs">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input type="search" aria-label="Search deals" placeholder="Search title, service, lead, client..." value={searchInput} onChange={(e) => setSearchInput(e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-white placeholder-slate-400 focus:outline-none focus:border-[#2DD8C9]" />
            </div>
            <select aria-label="Filter by currency" value={currencyFilter} onChange={(e) => { setCurrencyFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white">
              <option value="all">All Currencies</option>
              {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <select aria-label="Sort deals" value={sortBy} onChange={(e) => { setSortBy(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white">
              <option value="-created_at">Newest First</option>
              <option value="-estimated_value">Highest Value</option>
              <option value="expected_close_date">Expected Close</option>
              <option value="title">Title (A–Z)</option>
            </select>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
            {listState.loading ? (
              <div className="p-6"><CRMLoadingState label="Loading deals..." /></div>
            ) : listState.error ? (
              <div className="p-6"><CRMErrorState message={listState.error} onRetry={loadDeals} /></div>
            ) : listState.results.length === 0 ? (
              <div className="p-10 text-center space-y-2">
                <Kanban className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
                <h3 className="text-sm font-semibold text-white">No deals yet</h3>
                <p className="text-xs text-slate-400">Create a deal linked to an existing lead or client.</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs text-slate-200">
                  <thead className="bg-[#031019]/70 text-[11px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                    <tr>
                      <th className="py-3 px-4">Deal</th>
                      <th className="py-3 px-4">Linked Record</th>
                      <th className="py-3 px-4">Value</th>
                      <th className="py-3 px-4">Stage</th>
                      <th className="py-3 px-4">Owner &amp; Close</th>
                      <th className="py-3 px-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {listState.results.map((d) => (
                      <tr key={d.id} onClick={() => openDealDetail(d.id)} className="hover:bg-white/[0.04] cursor-pointer">
                        <td className="py-3 px-4">
                          <div className="font-semibold text-white">{decodeDisplayText(d.title)}</div>
                          <div className="text-[11px] text-slate-400">{decodeDisplayText(d.service || '—')}</div>
                        </td>
                        <td className="py-3 px-4">
                          {d.client_name ? <div className="text-white">Client: {decodeDisplayText(d.client_name)}</div> : null}
                          {d.lead_name ? <div className="text-slate-300">Lead: {decodeDisplayText(d.lead_name)}</div> : null}
                        </td>
                        <td className="py-3 px-4 font-mono text-[#2DD8C9] font-semibold">{d.currency} {Number(d.estimated_value).toLocaleString()}</td>
                        <td className="py-3 px-4"><span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${STAGE_BADGE[d.stage] || STAGE_BADGE.Discovery}`}>{d.stage}</span></td>
                        <td className="py-3 px-4">
                          <div className="flex items-center gap-1"><User className="w-3 h-3 text-slate-400" /><span>{d.owner_username || 'Unassigned'}</span></div>
                          <div className="text-[11px] text-slate-400 font-mono">{d.expected_close_date || 'No close date'}</div>
                        </td>
                        <td className="py-3 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                          <button type="button" onClick={() => openDealDetail(d.id)} className="p-1.5 rounded-lg text-slate-300 hover:text-[#2DD8C9] cursor-pointer" aria-label={`Open deal ${decodeDisplayText(d.title)}`}><Eye className="w-3.5 h-3.5" /></button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {!listState.loading && listState.count > 0 ? (
              <div className="px-4 py-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-300">
                <span>Page <strong className="text-white">{listState.page}</strong> of <strong className="text-white">{listState.totalPages}</strong> ({listState.count} deals)</span>
                <div className="flex items-center gap-2">
                  <button type="button" disabled={listState.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronLeft className="w-3.5 h-3.5" /></button>
                  <button type="button" disabled={listState.page >= listState.totalPages} onClick={() => setPage((p) => Math.min(listState.totalPages, p + 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronRight className="w-3.5 h-3.5" /></button>
                </div>
              </div>
            ) : null}
          </div>
        </>
      )}

      {/* Deal Detail Drawer */}
      {selectedId ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm" onClick={closeDetail}>
          <div role="dialog" aria-modal="true" aria-label="CRM Deal detail" className="w-full max-w-2xl h-full bg-[#0A1E2B] border-l border-white/15 shadow-2xl overflow-y-auto p-5 sm:p-6 space-y-5" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between border-b border-white/10 pb-4">
              <div>
                <div className="text-[11px] font-mono text-[#2DD8C9] uppercase">Deal · {selectedId}</div>
                <h2 className="text-lg font-bold text-white">{detailState.data ? decodeDisplayText(detailState.data.title) : 'Loading...'}</h2>
              </div>
              <button type="button" onClick={closeDetail} aria-label="Close deal detail" className="p-2 rounded-lg text-slate-300 hover:text-white cursor-pointer"><X className="w-4 h-4" /></button>
            </div>

            <CRMFeedbackBanner type={detailFeedback?.type} message={detailFeedback?.message} onDismiss={() => setDetailFeedback(null)} />

            {detailState.loading ? <CRMLoadingState label="Loading deal..." /> : detailState.error ? <CRMErrorState message={detailState.error} onRetry={() => openDealDetail(selectedId)} /> : detailState.data && editDraft ? (
              <div className="space-y-5">
                {canWrite ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <button type="button" disabled={detailBusy || detailState.data.stage === 'Won'} onClick={() => setConfirmOutcome({ type: 'won', deal: detailState.data })} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 text-[#031422] font-semibold text-xs cursor-pointer disabled:opacity-40">
                      <CheckCircle2 className="w-3.5 h-3.5" /><span>Mark Deal Won</span>
                    </button>
                    <button type="button" disabled={detailBusy || detailState.data.stage === 'Lost'} onClick={() => { setLostReason(''); setConfirmOutcome({ type: 'lost', deal: detailState.data }); }} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 text-rose-200 font-semibold text-xs cursor-pointer disabled:opacity-40">
                      <XCircle className="w-3.5 h-3.5" /><span>Mark Deal Lost</span>
                    </button>
                    <button type="button" onClick={() => { closeDetail(); onNavigateTab?.('crm:proposals'); }} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#2DD8C9]/40 text-[#2DD8C9] text-xs font-semibold cursor-pointer">
                      <FileSpreadsheet className="w-3.5 h-3.5" /><span>Open Proposals</span>
                    </button>
                  </div>
                ) : null}

                {detailState.data.stage === 'Won' || detailState.data.stage === 'Lost' ? (
                  <div className={`rounded-lg border px-3 py-2 text-xs ${detailState.data.stage === 'Won' ? 'border-emerald-400/35 bg-emerald-950/30 text-emerald-100' : 'border-rose-500/35 bg-rose-950/30 text-rose-100'}`}>
                    <strong>Outcome: {detailState.data.stage}</strong>
                    {detailState.data.closed_at ? <span className="ml-2 font-mono text-[11px] opacity-85">({formatInquiryDate(detailState.data.closed_at)})</span> : null}
                    {detailState.data.stage === 'Lost' && detailState.data.lost_reason ? (
                      <div className="mt-1">Reason: {decodeDisplayText(detailState.data.lost_reason)}</div>
                    ) : null}
                  </div>
                ) : null}

                <form onSubmit={handleSaveDetail} className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-3 text-xs">
                  <h3 className="font-semibold uppercase tracking-wider text-slate-400">Deal Details</h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="text-slate-400 block mb-1">Title *</label>
                      <input type="text" required disabled={!canWrite} value={editDraft.title} onChange={(e) => setEditDraft({ ...editDraft, title: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Service</label>
                      <input type="text" disabled={!canWrite} value={editDraft.service} onChange={(e) => setEditDraft({ ...editDraft, service: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Estimated Value *</label>
                      <input type="number" min="0" step="0.01" required disabled={!canWrite} value={editDraft.estimated_value} onChange={(e) => setEditDraft({ ...editDraft, estimated_value: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Currency</label>
                      <select disabled={!canWrite} value={editDraft.currency} onChange={(e) => setEditDraft({ ...editDraft, currency: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60">
                        {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
                      </select>
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Stage</label>
                      <select disabled={!canWrite} value={editDraft.stage} onChange={(e) => setEditDraft({ ...editDraft, stage: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60">
                        {DEAL_STAGES.map((s) => <option key={s} value={s}>{s}</option>)}
                      </select>
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Expected Close Date</label>
                      <input type="date" disabled={!canWrite} value={editDraft.expected_close_date} onChange={(e) => setEditDraft({ ...editDraft, expected_close_date: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" />
                    </div>
                    <div className="sm:col-span-2">
                      <label htmlFor="deal-detail-owner" className="text-slate-400 block mb-1">Owner</label>
                      <select id="deal-detail-owner" disabled={!canWrite} value={editDraft.owner} onChange={(e) => setEditDraft({ ...editDraft, owner: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60">
                        <option value="">Unassigned</option>
                        {owners.map((o) => <option key={o.id} value={String(o.id)}>{o.username}</option>)}
                      </select>
                    </div>
                  </div>
                  <div>
                    <label className="text-slate-400 block mb-1">Scope / Description</label>
                    <textarea rows={3} disabled={!canWrite} value={editDraft.scope} onChange={(e) => setEditDraft({ ...editDraft, scope: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 resize-none" />
                  </div>
                  {canWrite ? <div className="flex justify-end"><button type="submit" disabled={detailBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Save Deal</button></div> : null}
                </form>

                {/* Linked Proposals */}
                <section className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2 text-xs">
                  <h3 className="font-semibold uppercase tracking-wider text-slate-400">Proposals ({(detailState.data.proposals || []).length})</h3>
                  {(detailState.data.proposals || []).length === 0 ? <p className="text-slate-400">No proposals created for this deal yet.</p> : (
                    <ul className="space-y-1.5">
                      {detailState.data.proposals.map((p) => (
                        <li key={p.id} className="flex items-center justify-between gap-2 rounded-lg bg-[#0A1E2B]/80 border border-white/10 px-3 py-2">
                          <div>
                            <div className="font-semibold text-white">{decodeDisplayText(p.title)} (v{p.current_version})</div>
                            <div className="text-[10px] text-slate-400 font-mono">{p.currency} {Number(p.total_value).toLocaleString()} · {p.status}</div>
                          </div>
                          <button type="button" onClick={() => { closeDetail(); window.history.pushState({}, '', `/admin/crm/proposals?proposal=${encodeURIComponent(p.id)}`); onNavigateTab?.('crm:proposals'); }} className="inline-flex items-center gap-1 text-[#2DD8C9] hover:underline cursor-pointer">
                            <span>Open</span><ArrowRight className="w-3 h-3" />
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                {/* Activity History */}
                <section aria-label="Deal activity history" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2 text-xs">
                  <div className="flex items-center gap-2"><History className="w-4 h-4 text-[#2DD8C9]" /><h3 className="font-semibold uppercase tracking-wider text-slate-400">Activity History ({(detailState.data.activities || []).length})</h3></div>
                  <ul className="space-y-2">
                    {(detailState.data.activities || []).map((a) => (
                      <li key={a.id} className="rounded-lg bg-[#0A1E2B]/80 border border-white/10 p-3">
                        <div className="flex justify-between gap-2"><span className="font-semibold text-white">{a.action}</span><span className="text-[10px] text-slate-400 font-mono">{a.actor}</span></div>
                        <p className="text-slate-200 mt-0.5">{decodeDisplayText(a.summary)}</p>
                        <div className="text-[10px] text-slate-400 font-mono mt-0.5">{formatInquiryDate(a.created_at)}</div>
                      </li>
                    ))}
                  </ul>
                </section>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Create Deal Modal */}
      {isCreateOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setIsCreateOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Create new deal" className="w-full max-w-lg rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="text-base font-bold text-white">Create Deal</h2>
              <button type="button" onClick={() => setIsCreateOpen(false)} className="p-1.5 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            {createError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-100">{createError}</div> : null}
            <form onSubmit={handleCreateDeal} className="space-y-3 text-xs">
              <div>
                <label htmlFor="deal-title" className="text-slate-400 block mb-1">Deal Title *</label>
                <input id="deal-title" type="text" required value={createForm.title} onChange={(e) => setCreateForm({ ...createForm, title: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-slate-400 block mb-1">Link To</label>
                  <select value={createForm.linkType} onChange={(e) => setCreateForm({ ...createForm, linkType: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                    <option value="lead">Lead</option>
                    <option value="client">Client</option>
                  </select>
                </div>
                <div>
                  <label className="text-slate-400 block mb-1">{createForm.linkType === 'lead' ? 'Select Lead *' : 'Select Client *'}</label>
                  {createForm.linkType === 'lead' ? (
                    <select value={createForm.lead} onChange={(e) => setCreateForm({ ...createForm, lead: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                      <option value="">Choose lead...</option>
                      {leadsOptions.map((l) => <option key={l.id} value={l.id}>{decodeDisplayText(l.name)} ({l.id})</option>)}
                    </select>
                  ) : (
                    <select value={createForm.client} onChange={(e) => setCreateForm({ ...createForm, client: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                      <option value="">Choose client...</option>
                      {clientsOptions.map((c) => <option key={c.id} value={c.id}>{decodeDisplayText(c.company_name || c.contact_name)} ({c.id})</option>)}
                    </select>
                  )}
                </div>
                <div>
                  <label htmlFor="deal-value" className="text-slate-400 block mb-1">Estimated Value *</label>
                  <input id="deal-value" type="number" min="0" step="0.01" required value={createForm.estimated_value} onChange={(e) => setCreateForm({ ...createForm, estimated_value: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
                </div>
                <div>
                  <label htmlFor="deal-currency" className="text-slate-400 block mb-1">Currency</label>
                  <select id="deal-currency" value={createForm.currency} onChange={(e) => setCreateForm({ ...createForm, currency: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                    {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </div>
                <div>
                  <label className="text-slate-400 block mb-1">Service</label>
                  <input type="text" value={createForm.service} onChange={(e) => setCreateForm({ ...createForm, service: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
                </div>
                <div>
                  <label className="text-slate-400 block mb-1">Expected Close</label>
                  <input type="date" value={createForm.expected_close_date} onChange={(e) => setCreateForm({ ...createForm, expected_close_date: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
                </div>
                <div className="col-span-2">
                  <label htmlFor="deal-create-owner" className="text-slate-400 block mb-1">Owner</label>
                  <select id="deal-create-owner" value={createForm.owner} onChange={(e) => setCreateForm({ ...createForm, owner: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                    <option value="">Assign to me</option>
                    {owners.map((o) => <option key={o.id} value={String(o.id)}>{o.username}</option>)}
                  </select>
                </div>
              </div>
              <div>
                <label className="text-slate-400 block mb-1">Scope / Description</label>
                <textarea rows={3} value={createForm.scope} onChange={(e) => setCreateForm({ ...createForm, scope: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-none" />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setIsCreateOpen(false)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={createBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{createBusy ? 'Creating...' : 'Create Deal'}</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}

      {/* Confirmation Modal for Won */}
      <ConfirmationModal
        isOpen={confirmOutcome?.type === 'won'}
        onClose={() => setConfirmOutcome(null)}
        onConfirm={executeConfirmOutcome}
        title="Mark Deal as Won"
        message={`Confirm marking "${decodeDisplayText(confirmOutcome?.deal?.title || '')}" as Won? This will be logged in deal activity history.`}
        confirmText="Confirm Won"
        cancelText="Cancel"
        isDestructive={false}
      />

      {/* Confirmation Modal with Lost Reason for Lost */}
      {confirmOutcome?.type === 'lost' ? (
        <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setConfirmOutcome(null)}>
          <div role="dialog" aria-modal="true" aria-label="Mark Deal as Lost" className="w-full max-w-md rounded-2xl border border-rose-500/35 bg-[#0A1E2B] p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="space-y-1">
              <h2 className="text-base font-bold text-white">Mark Deal as Lost</h2>
              <p className="text-slate-300">
                Confirm marking &ldquo;{decodeDisplayText(confirmOutcome?.deal?.title || '')}&rdquo; as Lost? This will be logged in deal activity history.
              </p>
            </div>
            <div>
              <label htmlFor="deal-lost-reason" className="text-slate-400 block mb-1">Lost Reason (optional)</label>
              <input
                id="deal-lost-reason"
                type="text"
                maxLength={255}
                placeholder="e.g. Budget freeze, timing, competitor..."
                value={lostReason}
                onChange={(e) => setLostReason(e.target.value)}
                className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white placeholder-slate-500 focus:outline-none focus:border-rose-400"
              />
            </div>
            <div className="flex justify-end gap-2 pt-1">
              <button type="button" onClick={() => setConfirmOutcome(null)} className="px-3.5 py-2 rounded-lg text-slate-300 hover:text-white cursor-pointer">Cancel</button>
              <button type="button" onClick={executeConfirmOutcome} className="px-4 py-2 rounded-lg bg-rose-500 text-white font-semibold hover:bg-rose-400 cursor-pointer">Confirm Lost</button>
            </div>
          </div>
        </div>
      ) : null}
    </CRMLayout>
  );
}
