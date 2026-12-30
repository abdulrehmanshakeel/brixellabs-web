import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Download,
  Eye,
  FileSpreadsheet,
  History,
  Plus,
  RefreshCw,
  Search,
  Send,
  X,
  XCircle,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from './CRMLayout';
import { CRMErrorState, CRMFeedbackBanner, CRMLoadingState, CRMUnauthorizedState } from './CRMStates';
import { decodeDisplayText, formatInquiryDate } from '../../../utils/inquiryUtils';

const STATUS_BADGE = {
  Draft: 'bg-white/5 text-slate-200 border-white/15',
  Sent: 'bg-sky-400/15 text-sky-200 border-sky-400/35',
  'Pending Response': 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  Accepted: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  Rejected: 'bg-rose-500/15 text-rose-200 border-rose-500/35',
};

const CURRENCIES = ['USD', 'EUR', 'GBP', 'PKR', 'CAD', 'AUD', 'AED'];

const EMPTY_CREATE = {
  deal: '',
  title: '',
  recipient_name: '',
  recipient_email: '',
  currency: 'USD',
  total_value: '',
  valid_until: '',
  summary: '',
  scope_items_text: '',
  terms_note: '',
};

export default function CRMProposals({ onNavigateTab, crmProfile, showToast }) {
  const [listState, setListState] = useState({
    loading: true,
    error: null,
    status: null,
    results: [],
    summary: { total: 0, draft: 0, sent: 0, pending: 0, accepted: 0, rejected: 0 },
    emailStatus: { configured: false, reason: 'Checking email integration...' },
  });

  const [dealsOptions, setDealsOptions] = useState([]);
  const [searchInput, setSearchInput] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  const [selectedId, setSelectedId] = useState(null);
  const [detailState, setDetailState] = useState({ loading: false, error: null, data: null });
  const [editDraft, setEditDraft] = useState(null);
  const [responseNote, setResponseNote] = useState('');
  const [detailBusy, setDetailBusy] = useState(false);
  const [detailFeedback, setDetailFeedback] = useState(null);

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(EMPTY_CREATE);
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState('');
  const [feedback, setFeedback] = useState(null);

  const listSeqRef = useRef(0);
  const detailSeqRef = useRef(0);

  const loadProposals = useCallback(async () => {
    const seq = ++listSeqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    const res = await apiClient.getCRMProposals({
      q: searchInput.trim() || undefined,
      status: statusFilter !== 'all' ? statusFilter : undefined,
    });
    if (seq !== listSeqRef.current) return;
    if (!res.ok) {
      setListState((prev) => ({
        ...prev,
        loading: false,
        error: res.networkError ? 'Cannot reach server.' : res.error || 'Failed to load proposals.',
        status: res.status || (res.networkError ? 0 : 500),
      }));
      return;
    }
    setListState({
      loading: false,
      error: null,
      status: 200,
      results: res.data.results || [],
      summary: res.data.summary || { total: 0, draft: 0, sent: 0, pending: 0, accepted: 0, rejected: 0 },
      emailStatus: res.data.email_status || { configured: false, reason: 'Email integration not configured.' },
    });
  }, [searchInput, statusFilter]);

  useEffect(() => {
    loadProposals();
    return () => { listSeqRef.current += 1; };
  }, [loadProposals]);

  useEffect(() => {
    let active = true;
    (async () => {
      const res = await apiClient.getCRMDeals();
      if (!active) return;
      if (res.ok && Array.isArray(res.data)) setDealsOptions(res.data);
      else if (res.ok && Array.isArray(res.data?.results)) setDealsOptions(res.data.results);
    })();
    return () => { active = false; };
  }, []);

  const hydrateDraft = (p) => {
    setEditDraft({
      title: decodeDisplayText(p.title || ''),
      recipient_name: decodeDisplayText(p.recipient_name || ''),
      recipient_email: p.recipient_email || '',
      currency: p.currency || 'USD',
      total_value: String(p.total_value ?? ''),
      valid_until: p.valid_until || '',
      summary: decodeDisplayText(p.summary || ''),
      scope_items_text: Array.isArray(p.scope_items) ? p.scope_items.map(decodeDisplayText).join('\n') : '',
      terms_note: decodeDisplayText(p.terms_note || ''),
      change_note: '',
    });
    setResponseNote(decodeDisplayText(p.response_note || ''));
  };

  const openDetail = useCallback(async (id) => {
    if (!id) return;
    setSelectedId(id);
    setEditDraft(null);
    setDetailFeedback(null);
    const seq = ++detailSeqRef.current;
    setDetailState({ loading: true, error: null, data: null });
    const res = await apiClient.getCRMProposal(id);
    if (seq !== detailSeqRef.current) return;
    if (!res.ok) {
      setDetailState({ loading: false, error: res.error || 'Could not load proposal.', data: null });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
  }, []);

  useEffect(() => {
    const deepId = new URLSearchParams(window.location.search).get('proposal');
    if (deepId) openDetail(deepId);
  }, [openDetail]);

  const closeDetail = () => {
    detailSeqRef.current += 1;
    setSelectedId(null);
    setEditDraft(null);
    setDetailState({ loading: false, error: null, data: null });
    setDetailFeedback(null);
  };

  const handleSaveRevision = async (e) => {
    e.preventDefault();
    if (!detailState.data || !editDraft || detailBusy) return;
    const val = Number(editDraft.total_value);
    if (!Number.isFinite(val) || val < 0) {
      setDetailFeedback({ type: 'error', message: 'Proposal value must be non-negative.' });
      return;
    }
    setDetailBusy(true);
    const res = await apiClient.updateCRMProposal(detailState.data.id, {
      title: editDraft.title.trim(),
      recipient_name: editDraft.recipient_name.trim(),
      recipient_email: editDraft.recipient_email.trim(),
      currency: editDraft.currency,
      total_value: val.toFixed(2),
      valid_until: editDraft.valid_until || null,
      summary: editDraft.summary.trim(),
      scope_items: editDraft.scope_items_text.split('\n').map((s) => s.trim()).filter(Boolean),
      terms_note: editDraft.terms_note.trim(),
      change_note: editDraft.change_note.trim(),
    });
    setDetailBusy(false);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not save revision.' });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
    setDetailFeedback({ type: 'success', message: `Saved as version v${res.data.current_version}. Previous versions preserved.` });
    loadProposals();
  };

  const handleSend = async () => {
    if (!detailState.data || detailBusy) return;
    setDetailBusy(true);
    setDetailFeedback(null);
    const res = await apiClient.sendCRMProposal(detailState.data.id);
    setDetailBusy(false);
    if (!res.ok) {
      const msg = res.error || 'Proposal send failed — status was NOT changed to Sent.';
      setDetailFeedback({ type: 'error', message: msg });
      if (res.data?.proposal) {
        setDetailState({ loading: false, error: null, data: res.data.proposal });
      }
      showToast?.(msg, 'error');
      loadProposals();
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
    setDetailFeedback({ type: 'success', message: 'Proposal sent and snapshot locked.' });
    showToast?.('Proposal sent.', 'success');
    loadProposals();
  };

  const handleStatusChange = async (nextStatus) => {
    if (!detailState.data || detailBusy) return;
    setDetailBusy(true);
    const res = await apiClient.updateCRMProposalStatus(detailState.data.id, nextStatus, responseNote.trim());
    setDetailBusy(false);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not update proposal status.' });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
    setDetailFeedback({ type: 'success', message: `Proposal marked '${nextStatus}'.` });
    loadProposals();
  };

  const handleExport = async (proposalId, version = null) => {
    const res = await apiClient.exportCRMProposalHtml(proposalId, version);
    if (res.ok) showToast?.('Proposal HTML exported (open in browser to print/save PDF).', 'success');
    else showToast?.(res.error || 'Export failed.', 'error');
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreateError('');
    if (!createForm.deal) { setCreateError('Select a linked deal.'); return; }
    const val = Number(createForm.total_value);
    if (createForm.total_value === '' || !Number.isFinite(val) || val < 0) {
      setCreateError('Total value must be non-negative.');
      return;
    }
    setCreateBusy(true);
    const res = await apiClient.createCRMProposal({
      deal: createForm.deal,
      title: createForm.title.trim(),
      recipient_name: createForm.recipient_name.trim(),
      recipient_email: createForm.recipient_email.trim(),
      currency: createForm.currency,
      total_value: val.toFixed(2),
      valid_until: createForm.valid_until || null,
      summary: createForm.summary.trim(),
      scope_items: createForm.scope_items_text.split('\n').map((s) => s.trim()).filter(Boolean),
      terms_note: createForm.terms_note.trim(),
    });
    setCreateBusy(false);
    if (!res.ok) { setCreateError(res.error || 'Could not create proposal.'); return; }
    setIsCreateOpen(false);
    setCreateForm(EMPTY_CREATE);
    setFeedback({ type: 'success', message: `Proposal "${decodeDisplayText(res.data.title)}" drafted (v1).` });
    loadProposals();
  };

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: 'Proposals' },
  ];

  return (
    <CRMLayout
      title="Proposals & Quotes"
      subtitle="Versioned proposals linked to CRM Deals. Export as standalone HTML (print-ready PDF) without heavy server dependencies."
      breadcrumbs={breadcrumbs}
      roleLabel={crmProfile?.role_label || null}
      actions={
        <>
          <button type="button" onClick={loadProposals} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white text-xs font-medium cursor-pointer"><RefreshCw className={`w-3.5 h-3.5 ${listState.loading ? 'animate-spin' : ''}`} /><span>Refresh</span></button>
          <button type="button" onClick={() => { setCreateError(''); setCreateForm(EMPTY_CREATE); setIsCreateOpen(true); }} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer"><Plus className="w-3.5 h-3.5" /><span>New Proposal</span></button>
        </>
      }
      onNavigateTab={onNavigateTab}
    >
      {listState.status === 401 || listState.status === 403 ? (
        <CRMUnauthorizedState statusCode={listState.status} message="Proposals are restricted to CRM Admin and Sales roles." onGoBack={() => onNavigateTab?.('crm:overview')} />
      ) : (
        <>
          <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />
          {!listState.emailStatus?.configured ? (
            <div role="status" className="rounded-xl border border-amber-400/35 bg-amber-950/30 px-4 py-3 flex items-start gap-3 text-xs text-amber-100">
              <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold text-white">Email sending not configured</p>
                <p className="text-amber-200/90 mt-0.5">{listState.emailStatus.reason} Proposals can still be drafted, versioned, and exported as HTML, and will never be falsely marked Sent.</p>
              </div>
            </div>
          ) : null}

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
            {[
              { label: 'Total', value: listState.summary.total, filter: 'all' },
              { label: 'Draft', value: listState.summary.draft, filter: 'Draft' },
              { label: 'Sent', value: listState.summary.sent, filter: 'Sent' },
              { label: 'Pending', value: listState.summary.pending, filter: 'Pending Response' },
              { label: 'Accepted', value: listState.summary.accepted, filter: 'Accepted' },
              { label: 'Rejected', value: listState.summary.rejected, filter: 'Rejected' },
            ].map((c) => (
              <button key={c.label} type="button" onClick={() => setStatusFilter(c.filter)} className={`text-left rounded-xl border p-3 cursor-pointer ${statusFilter === c.filter && c.filter !== 'all' ? 'border-[#2DD8C9] bg-[#2DD8C9]/10' : 'border-white/10 bg-[#0A1E2B]/85'}`}>
                <div className="text-[11px] text-slate-400">{c.label}</div>
                <div className="text-xl font-bold text-white mt-0.5">{c.value}</div>
              </button>
            ))}
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-3 flex flex-wrap items-center gap-2 text-xs">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input type="search" aria-label="Search proposals" placeholder="Search title, deal, recipient..." value={searchInput} onChange={(e) => setSearchInput(e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-white" />
            </div>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
            {listState.loading ? <div className="p-6"><CRMLoadingState label="Loading proposals..." /></div> : listState.error ? <div className="p-6"><CRMErrorState message={listState.error} onRetry={loadProposals} /></div> : listState.results.length === 0 ? (
              <div className="p-10 text-center space-y-2">
                <FileSpreadsheet className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
                <h3 className="text-sm font-semibold text-white">No proposals yet</h3>
                <p className="text-xs text-slate-400">Draft a proposal linked to an existing CRM Deal.</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs text-slate-200">
                  <thead className="bg-[#031019]/70 text-[11px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                    <tr>
                      <th className="py-3 px-4">Proposal</th>
                      <th className="py-3 px-4">Deal &amp; Recipient</th>
                      <th className="py-3 px-4">Value</th>
                      <th className="py-3 px-4">Status</th>
                      <th className="py-3 px-4">Valid Until</th>
                      <th className="py-3 px-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {listState.results.map((p) => (
                      <tr key={p.id} onClick={() => openDetail(p.id)} className="hover:bg-white/[0.04] cursor-pointer">
                        <td className="py-3 px-4">
                          <div className="font-semibold text-white">{decodeDisplayText(p.title)}</div>
                          <div className="text-[10px] font-mono text-slate-400">v{p.current_version} · {p.id}</div>
                        </td>
                        <td className="py-3 px-4">
                          <div className="text-white">{decodeDisplayText(p.deal_title)}</div>
                          <div className="text-[11px] text-slate-400">{decodeDisplayText(p.recipient_email || p.recipient_name || '—')}</div>
                        </td>
                        <td className="py-3 px-4 font-mono text-[#2DD8C9] font-semibold">{p.currency} {Number(p.total_value).toLocaleString()}</td>
                        <td className="py-3 px-4"><span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${STATUS_BADGE[p.status] || STATUS_BADGE.Draft}`}>{p.status}</span></td>
                        <td className="py-3 px-4 font-mono text-[11px] text-slate-400">{p.valid_until || '—'}</td>
                        <td className="py-3 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                          <div className="inline-flex items-center gap-1">
                            <button type="button" onClick={() => handleExport(p.id)} className="p-1.5 rounded-lg text-slate-300 hover:text-[#2DD8C9] cursor-pointer" title="Export HTML (Print to PDF)"><Download className="w-3.5 h-3.5" /></button>
                            <button type="button" onClick={() => openDetail(p.id)} className="p-1.5 rounded-lg text-slate-300 hover:text-[#2DD8C9] cursor-pointer" aria-label={`Open proposal ${decodeDisplayText(p.title)}`}><Eye className="w-3.5 h-3.5" /></button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      {/* Proposal Detail Drawer */}
      {selectedId ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm" onClick={closeDetail}>
          <div role="dialog" aria-modal="true" aria-label="Proposal detail" className="w-full max-w-2xl h-full bg-[#0A1E2B] border-l border-white/15 shadow-2xl overflow-y-auto p-5 sm:p-6 space-y-5" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between border-b border-white/10 pb-4">
              <div>
                <div className="text-[11px] font-mono text-[#2DD8C9] uppercase">Proposal · {selectedId}</div>
                <h2 className="text-lg font-bold text-white">{detailState.data ? `${decodeDisplayText(detailState.data.title)} (v${detailState.data.current_version})` : 'Loading...'}</h2>
              </div>
              <button type="button" onClick={closeDetail} aria-label="Close proposal detail" className="p-2 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>

            <CRMFeedbackBanner type={detailFeedback?.type} message={detailFeedback?.message} onDismiss={() => setDetailFeedback(null)} />

            {detailState.loading ? <CRMLoadingState label="Loading proposal..." /> : detailState.error ? <CRMErrorState message={detailState.error} onRetry={() => openDetail(selectedId)} /> : detailState.data && editDraft ? (
              <div className="space-y-5">
                {detailState.data.last_send_error ? (
                  <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-3 text-xs text-rose-100">
                    <strong>Last Send Error:</strong> {detailState.data.last_send_error}
                  </div>
                ) : null}

                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className={`px-2.5 py-1 rounded-full font-semibold border ${STATUS_BADGE[detailState.data.status] || STATUS_BADGE.Draft}`}>Status: {detailState.data.status}</span>
                  <button type="button" onClick={() => handleExport(detailState.data.id)} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/15 bg-white/5 text-white cursor-pointer"><Download className="w-3.5 h-3.5" /><span>Export HTML (Print PDF)</span></button>
                  {detailState.data.status !== 'Accepted' && detailState.data.status !== 'Rejected' ? (
                    <button type="button" disabled={detailBusy} onClick={handleSend} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50"><Send className="w-3.5 h-3.5" /><span>Send Proposal</span></button>
                  ) : null}
                </div>

                {detailState.data.status === 'Sent' || detailState.data.status === 'Pending Response' ? (
                  <div className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2.5 text-xs">
                    <h3 className="font-semibold uppercase tracking-wider text-slate-400">Record Client Response</h3>
                    <input type="text" placeholder="Optional response note..." value={responseNote} onChange={(e) => setResponseNote(e.target.value)} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white" />
                    <div className="flex flex-wrap gap-2">
                      {detailState.data.status === 'Sent' ? <button type="button" disabled={detailBusy} onClick={() => handleStatusChange('Pending Response')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-500/20 border border-amber-400/40 text-amber-200 font-semibold cursor-pointer"><Clock className="w-3.5 h-3.5" /><span>Pending Response</span></button> : null}
                      <button type="button" disabled={detailBusy} onClick={() => handleStatusChange('Accepted')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-500 text-[#031422] font-semibold cursor-pointer"><CheckCircle2 className="w-3.5 h-3.5" /><span>Mark Accepted</span></button>
                      <button type="button" disabled={detailBusy} onClick={() => handleStatusChange('Rejected')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 text-rose-200 font-semibold cursor-pointer"><XCircle className="w-3.5 h-3.5" /><span>Mark Rejected</span></button>
                    </div>
                  </div>
                ) : null}

                {/* Versioned Edit Form */}
                <form onSubmit={handleSaveRevision} className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-3 text-xs">
                  <h3 className="font-semibold uppercase tracking-wider text-slate-400">
                    Proposal Content {detailState.data.status === 'Accepted' || detailState.data.status === 'Rejected' ? '(Locked Final)' : '(Edits Create New Version)'}
                  </h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div><label className="text-slate-400 block mb-1">Title</label><input type="text" required disabled={['Accepted', 'Rejected'].includes(detailState.data.status)} value={editDraft.title} onChange={(e) => setEditDraft({ ...editDraft, title: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-400 block mb-1">Valid Until</label><input type="date" disabled={['Accepted', 'Rejected'].includes(detailState.data.status)} value={editDraft.valid_until} onChange={(e) => setEditDraft({ ...editDraft, valid_until: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-400 block mb-1">Recipient Name</label><input type="text" disabled={['Accepted', 'Rejected'].includes(detailState.data.status)} value={editDraft.recipient_name} onChange={(e) => setEditDraft({ ...editDraft, recipient_name: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-400 block mb-1">Recipient Email</label><input type="email" disabled={['Accepted', 'Rejected'].includes(detailState.data.status)} value={editDraft.recipient_email} onChange={(e) => setEditDraft({ ...editDraft, recipient_email: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-400 block mb-1">Total Value</label><input type="number" min="0" step="0.01" required disabled={['Accepted', 'Rejected'].includes(detailState.data.status)} value={editDraft.total_value} onChange={(e) => setEditDraft({ ...editDraft, total_value: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-400 block mb-1">Currency</label><select disabled={['Accepted', 'Rejected'].includes(detailState.data.status)} value={editDraft.currency} onChange={(e) => setEditDraft({ ...editDraft, currency: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60">{CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
                  </div>
                  <div><label className="text-slate-400 block mb-1">Executive Summary</label><textarea rows={3} disabled={['Accepted', 'Rejected'].includes(detailState.data.status)} value={editDraft.summary} onChange={(e) => setEditDraft({ ...editDraft, summary: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 resize-none" /></div>
                  <div><label className="text-slate-400 block mb-1">Deliverables (one per line)</label><textarea rows={3} disabled={['Accepted', 'Rejected'].includes(detailState.data.status)} value={editDraft.scope_items_text} onChange={(e) => setEditDraft({ ...editDraft, scope_items_text: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 resize-none" /></div>
                  <div><label className="text-slate-400 block mb-1">Terms Note (no payment gateway)</label><textarea rows={2} disabled={['Accepted', 'Rejected'].includes(detailState.data.status)} value={editDraft.terms_note} onChange={(e) => setEditDraft({ ...editDraft, terms_note: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 resize-none" /></div>
                  {!['Accepted', 'Rejected'].includes(detailState.data.status) ? (
                    <>
                      <div><label className="text-slate-400 block mb-1">Revision Note</label><input type="text" placeholder="Optional note explaining changes..." value={editDraft.change_note} onChange={(e) => setEditDraft({ ...editDraft, change_note: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white" /></div>
                      <div className="flex justify-end"><button type="submit" disabled={detailBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Save New Version</button></div>
                    </>
                  ) : null}
                </form>

                {/* Immutable Version History */}
                <section aria-label="Proposal version history" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2 text-xs">
                  <div className="flex items-center gap-2"><History className="w-4 h-4 text-[#2DD8C9]" /><h3 className="font-semibold uppercase tracking-wider text-slate-400">Version History ({(detailState.data.versions || []).length})</h3></div>
                  <ul className="space-y-2">
                    {(detailState.data.versions || []).map((v) => (
                      <li key={v.id} className="rounded-lg bg-[#0A1E2B]/80 border border-white/10 p-3 flex items-center justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-white">v{v.version_number}</span>
                            <span className="text-[10px] font-mono text-slate-400">{v.currency} {Number(v.total_value).toLocaleString()}</span>
                            {v.is_sent_snapshot ? <span className="px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-200 text-[10px] font-semibold">Sent Snapshot</span> : null}
                          </div>
                          <p className="text-slate-300 mt-0.5">{decodeDisplayText(v.change_note || v.title)}</p>
                          <div className="text-[10px] text-slate-400 font-mono">By {v.created_by} · {formatInquiryDate(v.created_at)}</div>
                        </div>
                        <button type="button" onClick={() => handleExport(detailState.data.id, v.version_number)} className="px-2 py-1 rounded border border-white/15 text-[10px] text-white hover:border-[#2DD8C9] cursor-pointer shrink-0">Export v{v.version_number}</button>
                      </li>
                    ))}
                  </ul>
                </section>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Create Proposal Modal */}
      {isCreateOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setIsCreateOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Create proposal" className="w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="text-base font-bold text-white">Draft New Proposal</h2>
              <button type="button" onClick={() => setIsCreateOpen(false)} className="p-1.5 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            {createError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-100">{createError}</div> : null}
            <form onSubmit={handleCreate} className="space-y-3 text-xs">
              <div>
                <label htmlFor="prop-deal" className="text-slate-400 block mb-1">Linked Deal *</label>
                <select id="prop-deal" required value={createForm.deal} onChange={(e) => {
                  const chosen = dealsOptions.find((d) => d.id === e.target.value);
                  setCreateForm({
                    ...createForm,
                    deal: e.target.value,
                    title: chosen ? `${decodeDisplayText(chosen.title)} Proposal` : createForm.title,
                    currency: chosen?.currency || createForm.currency,
                    total_value: chosen ? String(chosen.estimated_value) : createForm.total_value,
                  });
                }} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                  <option value="">Choose deal...</option>
                  {dealsOptions.map((d) => <option key={d.id} value={d.id}>{decodeDisplayText(d.title)} ({d.currency} {d.estimated_value})</option>)}
                </select>
              </div>
              <div><label htmlFor="prop-title" className="text-slate-400 block mb-1">Title *</label><input id="prop-title" type="text" required value={createForm.title} onChange={(e) => setCreateForm({ ...createForm, title: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div className="grid grid-cols-2 gap-3">
                <div><label htmlFor="prop-value" className="text-slate-400 block mb-1">Total Value *</label><input id="prop-value" type="number" min="0" step="0.01" required value={createForm.total_value} onChange={(e) => setCreateForm({ ...createForm, total_value: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label htmlFor="prop-currency" className="text-slate-400 block mb-1">Currency</label><select id="prop-currency" value={createForm.currency} onChange={(e) => setCreateForm({ ...createForm, currency: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">{CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
                <div><label className="text-slate-400 block mb-1">Recipient Email</label><input type="email" placeholder="Auto from deal if blank" value={createForm.recipient_email} onChange={(e) => setCreateForm({ ...createForm, recipient_email: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Valid Until</label><input type="date" value={createForm.valid_until} onChange={(e) => setCreateForm({ ...createForm, valid_until: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              </div>
              <div><label className="text-slate-400 block mb-1">Executive Summary</label><textarea rows={3} value={createForm.summary} onChange={(e) => setCreateForm({ ...createForm, summary: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-none" /></div>
              <div><label className="text-slate-400 block mb-1">Deliverables (one per line)</label><textarea rows={3} value={createForm.scope_items_text} onChange={(e) => setCreateForm({ ...createForm, scope_items_text: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-none" /></div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setIsCreateOpen(false)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={createBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{createBusy ? 'Drafting...' : 'Create Draft'}</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </CRMLayout>
  );
}
