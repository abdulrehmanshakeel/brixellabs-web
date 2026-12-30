import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  FolderKanban,
  History,
  Lock,
  Paperclip,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { ConfirmationModal } from '../../common/ConfirmationModal';
import { CRMLayout } from './CRMLayout';
import {
  CRMErrorState,
  CRMFeedbackBanner,
  CRMLoadingState,
  CRMUnauthorizedState,
} from './CRMStates';
import { decodeDisplayText, formatInquiryDate } from '../../../utils/inquiryUtils';

const STATUSES = ['Planned', 'Active', 'On Hold', 'Completed', 'Delivered', 'Cancelled'];
const CURRENCIES = ['USD', 'EUR', 'GBP', 'PKR', 'CAD', 'AUD', 'AED'];

const STATUS_BADGE = {
  Planned: 'bg-white/5 text-slate-200 border-white/15',
  Active: 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35',
  'On Hold': 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  Completed: 'bg-sky-400/15 text-sky-200 border-sky-400/35',
  Delivered: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  Cancelled: 'bg-rose-500/20 text-rose-200 border-rose-500/40',
};

const EMPTY_CREATE = {
  name: '',
  description: '',
  client: '',
  originating_deal: '',
  originating_proposal: '',
  category: '',
  budget: '',
  currency: 'USD',
  start_date: '',
  deadline: '',
  delivery_date: '',
  status: 'Planned',
  progress: '0',
  assigned_member: '',
};

export default function CRMProjects({ onNavigateTab, crmProfile, showToast, embedded = false }) {
  const role = crmProfile?.role || null;
  const canWrite = role === 'admin' || role === 'delivery';
  const canDeleteProject = role === 'admin';
  const canManageFiles = role === 'admin' || role === 'delivery';

  const [listState, setListState] = useState({
    loading: true,
    error: null,
    httpStatus: null,
    results: [],
    count: 0,
    page: 1,
    totalPages: 1,
    summary: { total: 0, planned: 0, active: 0, on_hold: 0, completed: 0, delivered: 0, cancelled: 0 },
  });

  const [teamOptions, setTeamOptions] = useState([]);
  const [clientsOptions, setClientsOptions] = useState([]);
  const [dealsOptions, setDealsOptions] = useState([]);
  const [proposalsOptions, setProposalsOptions] = useState([]);

  const [searchInput, setSearchInput] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [sortBy, setSortBy] = useState('-created_at');
  const [page, setPage] = useState(1);

  const [selectedId, setSelectedId] = useState(null);
  const [detailState, setDetailState] = useState({ loading: false, error: null, data: null });
  const [editDraft, setEditDraft] = useState(null);
  const [newLink, setNewLink] = useState({ label: '', url: '' });
  const [detailFeedback, setDetailFeedback] = useState(null);
  const [detailBusy, setDetailBusy] = useState(false);

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(EMPTY_CREATE);
  const [createError, setCreateError] = useState('');
  const [createBusy, setCreateBusy] = useState(false);
  const [confirmDeleteProj, setConfirmDeleteProj] = useState(null);
  const [confirmDeleteFile, setConfirmDeleteFile] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const seqRef = useRef(0);
  const detailSeqRef = useRef(0);
  const fileInputRef = useRef(null);

  const loadProjects = useCallback(async () => {
    const seq = ++seqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, httpStatus: null }));
    const res = await apiClient.getCRMProjects({
      q: searchInput.trim() || undefined,
      status: statusFilter !== 'all' ? statusFilter : undefined,
      sort: sortBy,
      page,
      page_size: 15,
    });
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setListState((prev) => ({
        ...prev,
        loading: false,
        httpStatus: res.status || (res.networkError ? 0 : 500),
        error: res.networkError ? 'Cannot reach server.' : res.error || 'Failed to load CRM projects.',
      }));
      return;
    }
    setListState({
      loading: false,
      error: null,
      httpStatus: 200,
      results: res.data.results || [],
      count: res.data.count ?? 0,
      page: res.data.page ?? page,
      totalPages: res.data.total_pages ?? 1,
      summary: res.data.summary || { total: 0, planned: 0, active: 0, on_hold: 0, completed: 0, delivered: 0, cancelled: 0 },
    });
  }, [searchInput, statusFilter, sortBy, page]);

  useEffect(() => {
    loadProjects();
    return () => { seqRef.current += 1; };
  }, [loadProjects]);

  useEffect(() => {
    let active = true;
    (async () => {
      const [tRes, cRes] = await Promise.all([
        apiClient.getCRMProjectTeam(),
        apiClient.getCRMClients(),
      ]);
      if (!active) return;
      if (tRes.ok && Array.isArray(tRes.data)) setTeamOptions(tRes.data);
      if (cRes.ok) setClientsOptions(Array.isArray(cRes.data) ? cRes.data : (cRes.data?.results || []));

      if (role === 'admin') {
        const [dRes, pRes] = await Promise.all([
          apiClient.getCRMDeals(),
          apiClient.getCRMProposals(),
        ]);
        if (!active) return;
        if (dRes.ok) setDealsOptions(Array.isArray(dRes.data) ? dRes.data : (dRes.data?.results || []));
        if (pRes.ok) setProposalsOptions(Array.isArray(pRes.data) ? pRes.data : (pRes.data?.results || []));
      }
    })();
    return () => { active = false; };
  }, [role]);

  const hydrateDraft = (p) => {
    setEditDraft({
      name: decodeDisplayText(p.name || ''),
      description: decodeDisplayText(p.description || ''),
      category: decodeDisplayText(p.category || ''),
      budget: p.budget !== null && p.budget !== undefined ? String(p.budget) : '',
      currency: p.currency || 'USD',
      start_date: p.start_date || '',
      deadline: p.deadline || '',
      delivery_date: p.delivery_date || '',
      status: p.status || 'Planned',
      progress: String(p.progress ?? 0),
      assigned_member: p.assigned_member || '',
      external_links: Array.isArray(p.external_links) ? p.external_links : [],
    });
  };

  const openDetail = useCallback(async (id) => {
    if (!id) return;
    const seq = ++detailSeqRef.current;
    setSelectedId(id);
    setEditDraft(null);
    setDetailFeedback(null);
    setDetailState({ loading: true, error: null, data: null });
    const res = await apiClient.getCRMProject(id);
    if (seq !== detailSeqRef.current) return;
    if (!res.ok) {
      setDetailState({ loading: false, error: res.error || 'Could not load project.', data: null });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
  }, []);

  const closeDetail = () => {
    detailSeqRef.current += 1;
    setSelectedId(null);
    setEditDraft(null);
    setDetailFeedback(null);
  };

  const validateDatesAndProgress = (obj) => {
    const prog = Number(obj.progress);
    if (!Number.isInteger(prog) || prog < 0 || prog > 100) {
      return 'Progress must be a whole number between 0 and 100.';
    }
    if (obj.start_date && obj.deadline && obj.deadline < obj.start_date) {
      return 'Deadline cannot be earlier than start date.';
    }
    if (obj.start_date && obj.delivery_date && obj.delivery_date < obj.start_date) {
      return 'Delivery date cannot be earlier than start date.';
    }
    if (obj.budget !== '' && (Number.isNaN(Number(obj.budget)) || Number(obj.budget) < 0)) {
      return 'Budget must be zero or greater.';
    }
    return '';
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreateError('');
    const err = validateDatesAndProgress(createForm);
    if (err) { setCreateError(err); return; }
    setCreateBusy(true);
    const res = await apiClient.createCRMProject({
      name: createForm.name.trim(),
      description: createForm.description.trim(),
      client: createForm.client || null,
      originating_deal: createForm.originating_deal || null,
      originating_proposal: createForm.originating_proposal || null,
      category: createForm.category.trim(),
      budget: createForm.budget !== '' ? Number(createForm.budget).toFixed(2) : null,
      currency: createForm.currency,
      start_date: createForm.start_date || null,
      deadline: createForm.deadline || null,
      delivery_date: createForm.delivery_date || null,
      status: createForm.status,
      progress: Number(createForm.progress),
      assigned_member: createForm.assigned_member || null,
    });
    setCreateBusy(false);
    if (!res.ok) { setCreateError(res.error || 'Could not create project.'); return; }
    setIsCreateOpen(false);
    setCreateForm(EMPTY_CREATE);
    setFeedback({ type: 'success', message: `Project "${decodeDisplayText(res.data.name)}" created.` });
    showToast?.('CRM project created.', 'success');
    loadProjects();
  };

  const handleSaveDetail = async (e) => {
    e.preventDefault();
    if (!detailState.data || !editDraft || !canWrite) return;
    setDetailFeedback(null);
    const err = validateDatesAndProgress(editDraft);
    if (err) { setDetailFeedback({ type: 'error', message: err }); return; }
    setDetailBusy(true);
    const res = await apiClient.updateCRMProject(detailState.data.id, {
      name: editDraft.name.trim(),
      description: editDraft.description.trim(),
      category: editDraft.category.trim(),
      budget: editDraft.budget !== '' ? Number(editDraft.budget).toFixed(2) : null,
      currency: editDraft.currency,
      start_date: editDraft.start_date || null,
      deadline: editDraft.deadline || null,
      delivery_date: editDraft.delivery_date || null,
      status: editDraft.status,
      progress: Number(editDraft.progress),
      assigned_member: editDraft.assigned_member || null,
      external_links: editDraft.external_links,
    });
    setDetailBusy(false);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not update project.' });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
    setDetailFeedback({ type: 'success', message: 'Project updated.' });
    loadProjects();
  };

  const handleAddLink = () => {
    if (!newLink.url.trim()) return;
    const raw = newLink.url.trim();
    if (!raw.startsWith('http://') && !raw.startsWith('https://')) {
      setDetailFeedback({ type: 'error', message: 'Only http:// and https:// links are allowed.' });
      return;
    }
    setEditDraft((prev) => ({
      ...prev,
      external_links: [...(prev.external_links || []), { label: newLink.label.trim() || raw, url: raw }],
    }));
    setNewLink({ label: '', url: '' });
  };

  const handleUploadFile = async (e) => {
    const file = e.target.files?.[0];
    if (!file || !detailState.data) return;
    setDetailBusy(true);
    setDetailFeedback(null);
    const res = await apiClient.uploadCRMProjectFile(detailState.data.id, file);
    setDetailBusy(false);
    if (fileInputRef.current) fileInputRef.current.value = '';
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Upload rejected.' });
      return;
    }
    setDetailFeedback({ type: 'success', message: `Uploaded "${res.data.original_name}" securely.` });
    openDetail(detailState.data.id);
    loadProjects();
  };

  const handleDownloadFile = async (f) => {
    const res = await apiClient.downloadCRMProjectFile(detailState.data.id, f.id, f.original_name);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not download file.' });
    }
  };

  const handleDeleteFile = async () => {
    if (!confirmDeleteFile || !detailState.data) return;
    const f = confirmDeleteFile;
    setConfirmDeleteFile(null);
    const res = await apiClient.deleteCRMProjectFile(detailState.data.id, f.id);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not delete file.' });
      return;
    }
    openDetail(detailState.data.id);
    loadProjects();
  };

  const handleDeleteProject = async () => {
    if (!confirmDeleteProj) return;
    const p = confirmDeleteProj;
    setConfirmDeleteProj(null);
    const res = await apiClient.deleteCRMProject(p.id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not delete project.' });
      return;
    }
    setSelectedId(null);
    setFeedback({ type: 'success', message: `Project "${decodeDisplayText(p.name)}" deleted.` });
    loadProjects();
  };

  const content = (
    <div className="space-y-4">
      {listState.httpStatus === 401 || listState.httpStatus === 403 ? (
        <CRMUnauthorizedState
          statusCode={listState.httpStatus}
          message="Internal CRM Projects are restricted to Admin, Delivery, and Viewer roles (Sales blocked)."
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
      ) : (
        <>
          <div className="rounded-xl border border-[#2DD8C9]/25 bg-[#0A1E2B]/80 px-4 py-2.5 flex items-start gap-2.5 text-xs text-slate-200">
            <Lock className="w-4 h-4 text-[#2DD8C9] shrink-0 mt-0.5" />
            <span>
              <strong className="text-white">Private Client Delivery Workspace:</strong> Internal budgets, deadlines, deals, and uploaded files are never automatically published to the public website portfolio.
            </span>
          </div>

          <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
            {[
              { label: 'Total', value: listState.summary.total, filter: 'all' },
              { label: 'Planned', value: listState.summary.planned, filter: 'Planned' },
              { label: 'Active', value: listState.summary.active, filter: 'Active' },
              { label: 'On Hold', value: listState.summary.on_hold, filter: 'On Hold' },
              { label: 'Completed', value: listState.summary.completed, filter: 'Completed' },
              { label: 'Delivered', value: listState.summary.delivered, filter: 'Delivered' },
            ].map((c) => (
              <button key={c.label} type="button" onClick={() => { setStatusFilter(c.filter); setPage(1); }} className={`text-left rounded-xl border p-3 cursor-pointer ${statusFilter === c.filter && c.filter !== 'all' ? 'border-[#2DD8C9] bg-[#2DD8C9]/10' : 'border-white/10 bg-[#0A1E2B]/85'}`}>
                <div className="text-[11px] text-slate-400">{c.label}</div>
                <div className="text-xl font-bold text-white mt-0.5">{c.value}</div>
              </button>
            ))}
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2 flex-1 min-w-[200px]">
              <div className="relative flex-1 min-w-[180px]">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input type="search" aria-label="Search CRM projects" placeholder="Search project, client, deal..." value={searchInput} onChange={(e) => { setSearchInput(e.target.value); setPage(1); }} className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-white" />
              </div>
              <select aria-label="Sort projects" value={sortBy} onChange={(e) => { setSortBy(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white">
                <option value="-created_at">Newest First</option>
                <option value="deadline">Deadline</option>
                <option value="-progress">Highest Progress</option>
                <option value="name">Name (A–Z)</option>
              </select>
            </div>
            <div className="flex items-center gap-2">
              <button type="button" onClick={loadProjects} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white cursor-pointer"><RefreshCw className={`w-3.5 h-3.5 ${listState.loading ? 'animate-spin' : ''}`} /><span>Refresh</span></button>
              {canWrite ? (
                <button type="button" onClick={() => { setCreateError(''); setCreateForm(EMPTY_CREATE); setIsCreateOpen(true); }} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer"><Plus className="w-3.5 h-3.5" /><span>New CRM Project</span></button>
              ) : null}
            </div>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
            {listState.loading ? <div className="p-6"><CRMLoadingState label="Loading CRM projects..." /></div> : listState.error ? <div className="p-6"><CRMErrorState message={listState.error} onRetry={loadProjects} /></div> : listState.results.length === 0 ? (
              <div className="p-10 text-center space-y-2">
                <FolderKanban className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
                <h3 className="text-sm font-semibold text-white">No internal CRM projects yet</h3>
                <p className="text-xs text-slate-400">Create a client delivery project linked to a client, deal, or proposal.</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs text-slate-200">
                  <thead className="bg-[#031019]/70 text-[11px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                    <tr>
                      <th className="py-3 px-4">Project</th>
                      <th className="py-3 px-4">Client &amp; Deal</th>
                      <th className="py-3 px-4">Status</th>
                      <th className="py-3 px-4">Progress</th>
                      <th className="py-3 px-4">Deadline</th>
                      <th className="py-3 px-4">Assigned</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {listState.results.map((p) => (
                      <tr key={p.id} onClick={() => openDetail(p.id)} className="hover:bg-white/[0.04] cursor-pointer">
                        <td className="py-3 px-4">
                          <div className="font-semibold text-white">{decodeDisplayText(p.name)}</div>
                          <div className="text-[10px] font-mono text-slate-400">{decodeDisplayText(p.category || 'Delivery')} {p.file_count > 0 ? `· ${p.file_count} file(s)` : ''}</div>
                        </td>
                        <td className="py-3 px-4">
                          <div className="text-white">{p.client_name ? decodeDisplayText(p.client_name) : '—'}</div>
                          {p.deal_title ? <div className="text-[10px] text-slate-400">Deal: {decodeDisplayText(p.deal_title)}</div> : null}
                        </td>
                        <td className="py-3 px-4"><span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${STATUS_BADGE[p.status] || STATUS_BADGE.Planned}`}>{p.status}</span></td>
                        <td className="py-3 px-4">
                          <div className="flex items-center gap-2">
                            <div className="w-16 h-1.5 rounded-full bg-white/10 overflow-hidden"><div className="h-full bg-[#2DD8C9]" style={{ width: `${Math.min(100, Math.max(0, p.progress))}%` }} /></div>
                            <span className="font-mono text-[11px]">{p.progress}%</span>
                          </div>
                        </td>
                        <td className="py-3 px-4 font-mono text-[11px] text-slate-300">{p.deadline || '—'}</td>
                        <td className="py-3 px-4 text-slate-300">{p.assigned_member_name || p.owner_username || 'Unassigned'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {!listState.loading && listState.count > 0 ? (
              <div className="px-4 py-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-300">
                <span>Page <strong className="text-white">{listState.page}</strong> of <strong className="text-white">{listState.totalPages}</strong> ({listState.count} projects)</span>
                <div className="flex items-center gap-2">
                  <button type="button" disabled={listState.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronLeft className="w-3.5 h-3.5" /></button>
                  <button type="button" disabled={listState.page >= listState.totalPages} onClick={() => setPage((p) => Math.min(listState.totalPages, p + 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronRight className="w-3.5 h-3.5" /></button>
                </div>
              </div>
            ) : null}
          </div>
        </>
      )}

      {/* Detail Drawer */}
      {selectedId ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm" onClick={closeDetail}>
          <div role="dialog" aria-modal="true" aria-label="CRM project detail" className="w-full max-w-2xl h-full bg-[#0A1E2B] border-l border-white/15 shadow-2xl overflow-y-auto p-6 space-y-5 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between border-b border-white/10 pb-3">
              <div>
                <div className="text-[11px] font-mono text-[#2DD8C9] uppercase">CRM Project · {selectedId}</div>
                <h2 className="text-base font-bold text-white">{detailState.data ? decodeDisplayText(detailState.data.name) : 'Loading...'}</h2>
              </div>
              <button type="button" onClick={closeDetail} aria-label="Close project detail" className="p-2 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            <CRMFeedbackBanner type={detailFeedback?.type} message={detailFeedback?.message} onDismiss={() => setDetailFeedback(null)} />
            {detailState.loading ? <CRMLoadingState label="Loading project..." /> : detailState.error ? <CRMErrorState message={detailState.error} onRetry={() => openDetail(selectedId)} /> : detailState.data && editDraft ? (
              <div className="space-y-5">
                <form onSubmit={handleSaveDetail} className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-3">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div><label htmlFor="prj-edit-name" className="text-slate-400 block mb-1">Project Name *</label><input id="prj-edit-name" type="text" required disabled={!canWrite} value={editDraft.name} onChange={(e) => setEditDraft({ ...editDraft, name: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label htmlFor="prj-edit-cat" className="text-slate-400 block mb-1">Category / Service</label><input id="prj-edit-cat" type="text" disabled={!canWrite} value={editDraft.category} onChange={(e) => setEditDraft({ ...editDraft, category: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label htmlFor="prj-edit-status" className="text-slate-400 block mb-1">Status</label><select id="prj-edit-status" disabled={!canWrite} value={editDraft.status} onChange={(e) => setEditDraft({ ...editDraft, status: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60">{STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
                    <div><label htmlFor="prj-edit-prog" className="text-slate-400 block mb-1">Progress (0–100%)</label><input id="prj-edit-prog" type="number" min="0" max="100" step="1" disabled={!canWrite} value={editDraft.progress} onChange={(e) => setEditDraft({ ...editDraft, progress: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label htmlFor="prj-edit-budget" className="text-slate-400 block mb-1">Budget</label><input id="prj-edit-budget" type="number" min="0" step="0.01" disabled={!canWrite} value={editDraft.budget} onChange={(e) => setEditDraft({ ...editDraft, budget: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label htmlFor="prj-edit-curr" className="text-slate-400 block mb-1">Currency</label><select id="prj-edit-curr" disabled={!canWrite} value={editDraft.currency} onChange={(e) => setEditDraft({ ...editDraft, currency: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60">{CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
                    <div><label htmlFor="prj-edit-start" className="text-slate-400 block mb-1">Start Date</label><input id="prj-edit-start" type="date" disabled={!canWrite} value={editDraft.start_date} onChange={(e) => setEditDraft({ ...editDraft, start_date: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label htmlFor="prj-edit-dead" className="text-slate-400 block mb-1">Deadline</label><input id="prj-edit-dead" type="date" disabled={!canWrite} value={editDraft.deadline} onChange={(e) => setEditDraft({ ...editDraft, deadline: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label htmlFor="prj-edit-deliv" className="text-slate-400 block mb-1">Delivery Date</label><input id="prj-edit-deliv" type="date" disabled={!canWrite} value={editDraft.delivery_date} onChange={(e) => setEditDraft({ ...editDraft, delivery_date: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                    <div><label htmlFor="prj-edit-member" className="text-slate-400 block mb-1">Assigned Team Member</label><select id="prj-edit-member" disabled={!canWrite} value={editDraft.assigned_member} onChange={(e) => setEditDraft({ ...editDraft, assigned_member: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60"><option value="">Unassigned</option>{teamOptions.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.role})</option>)}</select></div>
                  </div>
                  <div><label className="text-slate-400 block mb-1">Description</label><textarea rows={3} disabled={!canWrite} value={editDraft.description} onChange={(e) => setEditDraft({ ...editDraft, description: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 resize-y" /></div>
                  <div className="space-y-1.5">
                    <div className="text-slate-400 font-semibold">External Links</div>
                    {(editDraft.external_links || []).map((lnk, idx) => (
                      <div key={idx} className="flex items-center justify-between gap-2 bg-[#0A1E2B] border border-white/10 rounded px-2.5 py-1.5">
                        <a href={lnk.url} target="_blank" rel="noopener noreferrer" className="text-[#2DD8C9] inline-flex items-center gap-1 truncate hover:underline"><ExternalLink className="w-3 h-3 shrink-0" /><span>{decodeDisplayText(lnk.label)}</span></a>
                        {canWrite ? <button type="button" onClick={() => setEditDraft((prev) => ({ ...prev, external_links: prev.external_links.filter((_, i) => i !== idx) }))} className="text-slate-400 hover:text-rose-300 cursor-pointer"><X className="w-3 h-3" /></button> : null}
                      </div>
                    ))}
                    {canWrite ? (
                      <div className="flex gap-2">
                        <input type="text" placeholder="Label" value={newLink.label} onChange={(e) => setNewLink({ ...newLink, label: e.target.value })} className="w-1/3 rounded bg-[#0A1E2B] border border-white/15 px-2 py-1 text-white" />
                        <input type="url" placeholder="https://..." value={newLink.url} onChange={(e) => setNewLink({ ...newLink, url: e.target.value })} className="flex-1 rounded bg-[#0A1E2B] border border-white/15 px-2 py-1 text-white" />
                        <button type="button" onClick={handleAddLink} className="px-2.5 py-1 rounded bg-white/10 text-white cursor-pointer">Add</button>
                      </div>
                    ) : null}
                  </div>
                  <div className="flex items-center justify-between pt-2">
                    {canDeleteProject ? (
                      <button type="button" onClick={() => setConfirmDeleteProj(detailState.data)} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-rose-500/35 text-rose-200 cursor-pointer"><Trash2 className="w-3.5 h-3.5" /><span>Delete</span></button>
                    ) : <span />}
                    {canWrite ? <button type="submit" disabled={detailBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{detailBusy ? 'Saving...' : 'Save Project'}</button> : null}
                  </div>
                </form>

                {/* Protected Internal Files */}
                <section aria-label="Internal project files" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2"><Paperclip className="w-4 h-4 text-[#2DD8C9]" /><h3 className="font-semibold uppercase tracking-wider text-slate-400">Protected Files ({(detailState.data.files || []).length})</h3></div>
                    {canManageFiles ? (
                      <>
                        <input ref={fileInputRef} type="file" accept=".png,.jpg,.jpeg,.webp,.pdf" className="hidden" onChange={handleUploadFile} />
                        <button type="button" disabled={detailBusy} onClick={() => fileInputRef.current?.click()} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#2DD8C9]/15 border border-[#2DD8C9]/40 text-[#2DD8C9] font-semibold cursor-pointer"><Upload className="w-3 h-3" /><span>Upload (PNG/JPG/WEBP/PDF)</span></button>
                      </>
                    ) : null}
                  </div>
                  {!canManageFiles ? (
                    <p className="text-slate-400">Internal file downloads/uploads are restricted to Admin and Delivery roles.</p>
                  ) : (detailState.data.files || []).length === 0 ? (
                    <p className="text-slate-400">No internal files uploaded yet.</p>
                  ) : (
                    <ul className="space-y-1.5">
                      {detailState.data.files.map((f) => (
                        <li key={f.id} className="flex items-center justify-between gap-2 bg-[#0A1E2B]/80 border border-white/10 rounded-lg px-3 py-2">
                          <div className="min-w-0">
                            <div className="text-white truncate">{f.original_name}</div>
                            <div className="text-[10px] font-mono text-slate-400">{(f.size_bytes / 1024).toFixed(1)} KB · {f.uploaded_by}</div>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            <button type="button" onClick={() => handleDownloadFile(f)} aria-label={`Download ${f.original_name}`} className="p-1.5 rounded text-[#2DD8C9] hover:bg-white/10 cursor-pointer"><Download className="w-3.5 h-3.5" /></button>
                            <button type="button" onClick={() => setConfirmDeleteFile(f)} aria-label={`Delete ${f.original_name}`} className="p-1.5 rounded text-rose-300 hover:bg-rose-500/15 cursor-pointer"><Trash2 className="w-3.5 h-3.5" /></button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                {/* Activity History */}
                <section aria-label="Project activity history" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2">
                  <div className="flex items-center gap-2"><History className="w-4 h-4 text-[#2DD8C9]" /><h3 className="font-semibold uppercase tracking-wider text-slate-400">Activity ({(detailState.data.activities || []).length})</h3></div>
                  <ul className="space-y-2">
                    {(detailState.data.activities || []).map((a) => (
                      <li key={a.id} className="rounded-lg bg-[#0A1E2B]/80 border border-white/10 p-3">
                        <div className="flex justify-between gap-2"><span className="font-semibold text-white">{a.action}</span><span className="text-[10px] font-mono text-slate-400">{a.actor}</span></div>
                        <p className="text-slate-200 mt-0.5">{decodeDisplayText(a.summary)}</p>
                        <div className="text-[10px] font-mono text-slate-400 mt-0.5">{formatInquiryDate(a.created_at)}</div>
                      </li>
                    ))}
                  </ul>
                </section>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Create Modal */}
      {isCreateOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setIsCreateOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Create CRM project" className="w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="text-base font-bold text-white">New Internal CRM Project</h2>
              <button type="button" onClick={() => setIsCreateOpen(false)} className="p-1.5 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            {createError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-rose-100">{createError}</div> : null}
            <form onSubmit={handleCreate} className="space-y-3">
              <div><label htmlFor="prj-name" className="text-slate-400 block mb-1">Project Name *</label><input id="prj-name" type="text" required value={createForm.name} onChange={(e) => setCreateForm({ ...createForm, name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div className="grid grid-cols-2 gap-3">
                <div><label className="text-slate-400 block mb-1">Client</label><select value={createForm.client} onChange={(e) => setCreateForm({ ...createForm, client: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"><option value="">None</option>{clientsOptions.map((c) => <option key={c.id} value={c.id}>{decodeDisplayText(c.company_name || c.contact_name)}</option>)}</select></div>
                <div><label className="text-slate-400 block mb-1">Category / Service</label><input type="text" value={createForm.category} onChange={(e) => setCreateForm({ ...createForm, category: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                {role === 'admin' ? (
                  <>
                    <div><label className="text-slate-400 block mb-1">Originating Deal</label><select value={createForm.originating_deal} onChange={(e) => setCreateForm({ ...createForm, originating_deal: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"><option value="">None</option>{dealsOptions.map((d) => <option key={d.id} value={d.id}>{decodeDisplayText(d.title)}</option>)}</select></div>
                    <div><label className="text-slate-400 block mb-1">Originating Proposal</label><select value={createForm.originating_proposal} onChange={(e) => setCreateForm({ ...createForm, originating_proposal: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"><option value="">None</option>{proposalsOptions.map((p) => <option key={p.id} value={p.id}>{decodeDisplayText(p.title)}</option>)}</select></div>
                  </>
                ) : null}
                <div><label className="text-slate-400 block mb-1">Budget</label><input type="number" min="0" step="0.01" value={createForm.budget} onChange={(e) => setCreateForm({ ...createForm, budget: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Currency</label><select value={createForm.currency} onChange={(e) => setCreateForm({ ...createForm, currency: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">{CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
                <div><label className="text-slate-400 block mb-1">Start Date</label><input type="date" value={createForm.start_date} onChange={(e) => setCreateForm({ ...createForm, start_date: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Deadline</label><input type="date" value={createForm.deadline} onChange={(e) => setCreateForm({ ...createForm, deadline: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Progress (0–100%)</label><input type="number" min="0" max="100" step="1" value={createForm.progress} onChange={(e) => setCreateForm({ ...createForm, progress: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Assigned Member</label><select value={createForm.assigned_member} onChange={(e) => setCreateForm({ ...createForm, assigned_member: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"><option value="">Unassigned</option>{teamOptions.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></div>
              </div>
              <div><label className="text-slate-400 block mb-1">Description</label><textarea rows={3} value={createForm.description} onChange={(e) => setCreateForm({ ...createForm, description: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-none" /></div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setIsCreateOpen(false)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={createBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{createBusy ? 'Creating...' : 'Create Project'}</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}

      <ConfirmationModal
        isOpen={Boolean(confirmDeleteProj)}
        onClose={() => setConfirmDeleteProj(null)}
        onConfirm={handleDeleteProject}
        title="Delete CRM Project"
        message={`Delete "${decodeDisplayText(confirmDeleteProj?.name || '')}" and all its protected files? Public portfolio case studies are NOT affected.`}
        confirmText="Delete Project"
        cancelText="Cancel"
        isDestructive
      />

      <ConfirmationModal
        isOpen={Boolean(confirmDeleteFile)}
        onClose={() => setConfirmDeleteFile(null)}
        onConfirm={handleDeleteFile}
        title="Delete Internal File"
        message={`Delete "${confirmDeleteFile?.original_name || ''}" permanently from protected project storage?`}
        confirmText="Delete File"
        cancelText="Cancel"
        isDestructive
      />
    </div>
  );

  if (embedded) return content;

  return (
    <CRMLayout
      title="Client Projects (CRM)"
      subtitle="Internal delivery tracking, team assignments, and protected files — strictly separate from public case studies."
      breadcrumbs={[{ label: 'Admin', tabId: 'overview' }, { label: 'CRM', tabId: 'crm:overview' }, { label: 'Client Projects' }]}
      roleLabel={crmProfile?.role_label || null}
      onNavigateTab={onNavigateTab}
    >
      {content}
    </CRMLayout>
  );
}

