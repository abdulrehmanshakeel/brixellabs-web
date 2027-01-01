import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  ArchiveRestore,
  ArrowRight,
  Ban,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Download,
  Eye,
  GitBranch,
  History,
  Mail,
  Megaphone,
  Plus,
  RefreshCw,
  Search,
  Upload,
  UserPlus,
  X,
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

const STAGES = [
  'New Prospect', 'First Outreach', 'Waiting', 'Reply Received', 'Needs Attention', 'Qualified',
  'Not Interested', 'Unsubscribed', 'Bounced', 'Invalid Address', 'Archived',
];
const DELIVERY_BLOCK_STAGES = new Set(['Unsubscribed', 'Bounced', 'Invalid Address']);
const PRIORITIES = ['Low', 'Medium', 'High', 'Urgent'];
const QUICK_TABS = [
  { key: 'all', label: 'All' },
  { key: 'new', label: 'New Prospects' },
  { key: 'first_outreach', label: 'First Outreach' },
  { key: 'replies', label: 'Replies' },
  { key: 'waiting', label: 'Waiting' },
  { key: 'needs_attention', label: 'Needs Attention' },
  { key: 'qualified', label: 'Qualified' },
  { key: 'delivery_issues', label: 'Delivery Issues' },
];
const CSV_FIELD_LABELS = {
  email: 'Email *',
  first_name: 'First Name',
  last_name: 'Last Name',
  full_name: 'Full Name',
  company_name: 'Company',
  website: 'Website / Domain',
  role_title: 'Role / Title',
  country: 'Country / Location',
  phone: 'Phone / WhatsApp',
  service_fit: 'Service Fit',
  source: 'Source',
  notes: 'Notes',
  tags: 'Tags',
};

export default function OutreachProspects({ onNavigateTab, crmProfile, showToast }) {
  const [state, setState] = useState({ loading: true, error: null, status: null, data: null });
  const [feedback, setFeedback] = useState(null);
  const [owners, setOwners] = useState([]);
  const [filters, setFilters] = useState(() => {
    const params = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : new URLSearchParams();
    return {
      tab: params.get('tab') || 'all',
      q: params.get('q') || '',
      stage: params.get('stage') || 'all',
      priority: params.get('priority') || 'all',
      owner: params.get('owner') || 'all',
      source: params.get('source') || 'all',
      campaign: params.get('campaign') || 'all',
      archived: params.get('archived') || 'false',
      sort: params.get('sort') || '-updated_at',
      page: 1,
    };
  });

  // Add modal
  const [showAdd, setShowAdd] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    email: '', first_name: '', last_name: '', company_name: '', website: '',
    role_title: '', country: '', phone: '', service_fit: '', priority: 'Medium',
    score: 0, tags: '', source: 'Manual Entry', owner_id: '', notes: '',
  });

  // CSV Import modal (upload -> column mapping -> dry-run -> import)
  const [showImport, setShowImport] = useState(false);
  const [csvFile, setCsvFile] = useState(null);
  const [csvMeta, setCsvMeta] = useState(null);
  const [csvMap, setCsvMap] = useState({});
  const [csvResult, setCsvResult] = useState(null);
  const [csvBusy, setCsvBusy] = useState(false);

  // Profile detail drawer
  const [detail, setDetail] = useState({ open: false, loading: false, error: null, data: null });
  const [editForm, setEditForm] = useState(null);
  const [editSaving, setEditSaving] = useState(false);

  const seqRef = useRef(0);
  const canWrite = Boolean(crmProfile?.outreach_can_write);

  const load = useCallback(async (override = {}) => {
    const seq = ++seqRef.current;
    const f = { ...filters, ...override };
    setState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    const res = await apiClient.getOutreachProspects({
      tab: f.tab, q: f.q, stage: f.stage, priority: f.priority,
      owner: f.owner, source: f.source, campaign: f.campaign,
      archived: f.archived, sort: f.sort, page: f.page, page_size: 20,
    });
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setState({
        loading: false,
        error: res.networkError ? 'Cannot reach the Django API server.' : res.error || 'Failed to load prospects.',
        status: res.status || (res.networkError ? 0 : 500),
        data: null,
      });
      return;
    }
    setState({ loading: false, error: null, status: 200, data: res.data });
  }, [filters]);

  useEffect(() => {
    load();
    return () => { seqRef.current += 1; };
  }, [load]);

  useEffect(() => {
    apiClient.getOutreachProspectOwners().then((res) => {
      if (res.ok && Array.isArray(res.data)) setOwners(res.data);
    });
  }, []);

  const openDetail = async (id) => {
    setDetail({ open: true, loading: true, error: null, data: null });
    const res = await apiClient.getOutreachProspectDetail(id);
    if (!res.ok) {
      setDetail({ open: true, loading: false, error: res.error || 'Failed to load profile.', data: null });
      return;
    }
    const d = res.data;
    setDetail({ open: true, loading: false, error: null, data: d });
    setEditForm({
      full_name: d.full_name || '',
      role_title: d.role_title || '',
      phone: d.phone || '',
      country: d.country || '',
      company_name: d.company_name || '',
      website: d.website || '',
      service_fit: d.service_fit || '',
      source: d.source || '',
      stage: d.stage || 'New',
      priority: d.priority || 'Medium',
      score: d.score ?? 0,
      owner_id: d.owner_id ? String(d.owner_id) : '',
      next_action: d.next_action || '',
      next_action_at: d.next_action_at ? d.next_action_at.slice(0, 16) : '',
      tags: Array.isArray(d.tags) ? d.tags.join(', ') : '',
      notes: d.notes || '',
    });
  };

  const handleSaveDetail = async (e) => {
    e.preventDefault();
    if (!detail.data || !editForm) return;
    setEditSaving(true);
    const res = await apiClient.updateOutreachProspect(detail.data.id, {
      ...editForm,
      score: Number(editForm.score) || 0,
      owner_id: editForm.owner_id ? Number(editForm.owner_id) : null,
      next_action_at: editForm.next_action_at || null,
    });
    setEditSaving(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Failed to save changes.' });
      return;
    }
    setFeedback({ type: 'success', message: 'Prospect profile saved.' });
    showToast?.('Prospect profile updated.', 'success');
    await openDetail(detail.data.id);
    load();
  };

  const handleArchiveToggle = async (p) => {
    const res = p.is_archived
      ? await apiClient.restoreOutreachProspect(p.id)
      : await apiClient.archiveOutreachProspect(p.id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Action failed.' });
      return;
    }
    const msg = p.is_archived ? 'Prospect restored.' : 'Prospect archived safely.';
    setFeedback({ type: 'success', message: msg });
    showToast?.(msg, 'success');
    if (detail.open && detail.data?.id === p.id) {
      openDetail(p.id);
    }
    load();
  };

  const handlePromote = async (p) => {
    const res = await apiClient.promoteOutreachProspectToLead(p.id, p.service_fit || 'Outreach Inquiry');
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not promote prospect.' });
      return;
    }
    setFeedback({ type: res.data?.duplicate ? 'info' : 'success', message: res.data?.detail || 'Promoted to CRM Lead.' });
    showToast?.(res.data?.detail || 'Promoted to CRM Lead.', 'success');
    if (detail.open && detail.data?.id === p.id) openDetail(p.id);
    load();
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    const res = await apiClient.createOutreachProspect({
      ...form,
      score: Number(form.score) || 0,
      owner_id: form.owner_id ? Number(form.owner_id) : null,
    });
    setSaving(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not create prospect.' });
      return;
    }
    setShowAdd(false);
    setForm({
      email: '', first_name: '', last_name: '', company_name: '', website: '',
      role_title: '', country: '', phone: '', service_fit: '', priority: 'Medium',
      score: 0, tags: '', source: 'Manual Entry', owner_id: '', notes: '',
    });
    setFeedback({ type: 'success', message: 'Outreach prospect created.' });
    showToast?.('Outreach prospect created.', 'success');
    load({ page: 1 });
  };

  const handleCSVSelect = async (file) => {
    setCsvFile(file);
    setCsvMeta(null);
    setCsvResult(null);
    if (!file) return;
    setCsvBusy(true);
    const res = await apiClient.importOutreachProspectsCSV(file, { inspectOnly: true });
    setCsvBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not read CSV headers.' });
      return;
    }
    setCsvMeta(res.data);
    setCsvMap(res.data.suggested_mapping || {});
  };

  const handleCSVRun = async (dryRun) => {
    if (!csvFile) return;
    setCsvBusy(true);
    setCsvResult(null);
    const res = await apiClient.importOutreachProspectsCSV(csvFile, { dryRun, columnMap: csvMap });
    setCsvBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'CSV import failed.' });
      return;
    }
    setCsvResult(res.data);
    if (!dryRun) {
      setFeedback({ type: 'success', message: `Imported ${res.data.created} prospect(s).` });
      load({ page: 1 });
    }
  };

  const handleExport = async () => {
    const res = await apiClient.exportOutreachProspectsCSV(filters);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Export failed.' });
      return;
    }
    showToast?.('Outreach prospects exported to CSV.', 'success');
  };

  const actions = (
    <>
      <button
        type="button"
        onClick={() => load()}
        disabled={state.loading}
        className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] text-xs font-semibold cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
      >
        <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} aria-hidden="true" />
        <span>Refresh</span>
      </button>
      <button
        type="button"
        onClick={handleExport}
        className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] text-xs font-semibold cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
      >
        <Download className="w-3.5 h-3.5" aria-hidden="true" />
        <span>Export CSV</span>
      </button>
      {canWrite ? (
        <>
          <button
            type="button"
            onClick={() => { setShowImport(true); setCsvFile(null); setCsvMeta(null); setCsvResult(null); }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[#2DD8C9]/40 bg-[#2DD8C9]/10 text-[#2DD8C9] hover:bg-[#2DD8C9]/20 text-xs font-semibold cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
          >
            <Upload className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Import CSV</span>
          </button>
          <button
            type="button"
            onClick={() => setShowAdd(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] text-xs font-semibold cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
          >
            <Plus className="w-3.5 h-3.5" aria-hidden="true" />
            <span>New Prospect</span>
          </button>
        </>
      ) : null}
    </>
  );

  const renderBody = () => {
    if (state.loading && !state.data) return <CRMLoadingState label="Loading outreach prospects..." />;
    if (state.status === 401 || state.status === 403) {
      return <CRMUnauthorizedState statusCode={state.status} message={state.error} onGoBack={() => onNavigateTab?.('outreach:overview')} />;
    }
    if (state.error) return <CRMErrorState title="Unable to load prospects" message={state.error} onRetry={() => load()} />;

    const rows = state.data?.results || [];
    const tabCounts = state.data?.tab_counts || {};
    const opts = state.data?.filter_options || { sources: [], campaigns: [] };
    const totalPages = state.data?.total_pages || 1;

    return (
      <>
        {/* 8 Quick Tabs */}
        <div role="tablist" aria-label="Prospect quick views" className="flex flex-wrap gap-1.5">
          {QUICK_TABS.map((t) => {
            const active = filters.tab === t.key;
            return (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setFilters((prev) => ({ ...prev, tab: t.key, page: 1 }))}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] ${
                  active
                    ? 'bg-[#2DD8C9] text-[#0A1E2B] border-[#2DD8C9] font-semibold'
                    : 'bg-[#0A1E2B] text-slate-200 border-white/10 hover:border-[#2DD8C9]/50'
                }`}
              >
                <span>{t.label}</span>
                <span className={`px-1.5 py-0.5 rounded text-[10px] tabular-nums ${active ? 'bg-[#0A1E2B]/15 text-[#0A1E2B]' : 'bg-white/10 text-[#2DD8C9]'}`}>
                  {tabCounts[t.key] ?? 0}
                </span>
              </button>
            );
          })}
        </div>

        {/* Search, Filters & Sort */}
        <div className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-4 flex flex-wrap items-center gap-2 text-xs">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search company, contact, email, or location"
              value={filters.q}
              onChange={(e) => setFilters((prev) => ({ ...prev, q: e.target.value, page: 1 }))}
              placeholder="Search company, contact, email, location..."
              className="w-full pl-9 pr-3 py-2 rounded-lg bg-[#031019] border border-white/15 text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
            />
          </div>
          <select aria-label="Filter stage" value={filters.stage} onChange={(e) => setFilters((p) => ({ ...p, stage: e.target.value, page: 1 }))} className="px-2.5 py-2 rounded-lg bg-[#031019] border border-white/15 text-white">
            <option value="all">All Stages</option>
            {STAGES.map((st) => <option key={st} value={st}>{st}</option>)}
          </select>
          <select aria-label="Filter priority" value={filters.priority} onChange={(e) => setFilters((p) => ({ ...p, priority: e.target.value, page: 1 }))} className="px-2.5 py-2 rounded-lg bg-[#031019] border border-white/15 text-white">
            <option value="all">All Priorities</option>
            {PRIORITIES.map((pr) => <option key={pr} value={pr}>{pr}</option>)}
          </select>
          <select aria-label="Filter owner" value={filters.owner} onChange={(e) => setFilters((p) => ({ ...p, owner: e.target.value, page: 1 }))} className="px-2.5 py-2 rounded-lg bg-[#031019] border border-white/15 text-white">
            <option value="all">All Owners</option>
            <option value="unassigned">Unassigned</option>
            {owners.map((o) => <option key={o.id} value={String(o.id)}>{o.username}</option>)}
          </select>
          <select aria-label="Filter source" value={filters.source} onChange={(e) => setFilters((p) => ({ ...p, source: e.target.value, page: 1 }))} className="px-2.5 py-2 rounded-lg bg-[#031019] border border-white/15 text-white">
            <option value="all">All Sources</option>
            {opts.sources.map((src) => <option key={src} value={src}>{src}</option>)}
          </select>
          <select aria-label="Filter campaign" value={filters.campaign} onChange={(e) => setFilters((p) => ({ ...p, campaign: e.target.value, page: 1 }))} className="px-2.5 py-2 rounded-lg bg-[#031019] border border-white/15 text-white">
            <option value="all">All Campaigns</option>
            {opts.campaigns.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          <select aria-label="Filter archive status" value={filters.archived} onChange={(e) => setFilters((p) => ({ ...p, archived: e.target.value, page: 1 }))} className="px-2.5 py-2 rounded-lg bg-[#031019] border border-white/15 text-white">
            <option value="false">Active Only</option>
            <option value="true">Archived Only</option>
            <option value="all">Active & Archived</option>
          </select>
          <select aria-label="Sort prospects" value={filters.sort} onChange={(e) => setFilters((p) => ({ ...p, sort: e.target.value, page: 1 }))} className="px-2.5 py-2 rounded-lg bg-[#031019] border border-white/15 text-white">
            <option value="-updated_at">Recent Update</option>
            <option value="priority">Priority (High First)</option>
            <option value="next_step">Next Step Due</option>
            <option value="score">Highest Score</option>
            <option value="-created_at">Newest Created</option>
          </select>
        </div>

        {/* Table */}
        {rows.length === 0 ? (
          <CRMEmptyState
            icon={UserPlus}
            title="No matching prospects"
            description="Adjust filters or tabs, add a prospect manually, or import a CSV with column mapping and duplicate checks."
            action={canWrite ? (
              <button type="button" onClick={() => setShowAdd(true)} className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer">
                <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Add Prospect</span>
              </button>
            ) : null}
          />
        ) : (
          <div className="rounded-2xl border border-white/10 bg-[#0A1E2B] overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-white/10 bg-[#031019]/70 text-slate-300 uppercase tracking-wider text-[11px]">
                  <tr>
                    <th className="py-3 px-4">Prospect</th>
                    <th className="py-3 px-4">Company & Location</th>
                    <th className="py-3 px-4">Stage / Score</th>
                    <th className="py-3 px-4">Next Step</th>
                    <th className="py-3 px-4">CRM Link</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {rows.map((p) => (
                    <tr key={p.id} onClick={() => openDetail(p.id)} className="hover:bg-white/[0.04] cursor-pointer">
                      <td className="py-3 px-4">
                        <div className="font-semibold text-white flex flex-wrap items-center gap-1.5">
                          <span>{p.full_name}</span>
                          {p.is_archived ? <span className="px-1.5 py-0.5 rounded bg-slate-500/20 text-slate-300 text-[10px]">Archived</span> : null}
                          {p.is_suppressed ? <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-400/35 text-rose-300 text-[10px]"><Ban className="w-2.5 h-2.5" aria-hidden="true" /> Suppressed</span> : null}
                        </div>
                        <div className="text-[11px] text-slate-300">{p.email}</div>
                      </td>
                      <td className="py-3 px-4 text-slate-200">
                        <div>{p.company_name || '—'}</div>
                        <div className="text-[11px] text-slate-400">{[p.country, p.service_fit].filter(Boolean).join(' · ') || '—'}</div>
                      </td>
                      <td className="py-3 px-4">
                        <span className="px-2 py-0.5 rounded-full bg-[#2DD8C9]/15 text-[#2DD8C9] text-[11px] font-medium">{p.stage}</span>
                        <span className="ml-2 text-[11px] text-slate-300 tabular-nums">{p.priority} · {p.score}/100</span>
                      </td>
                      <td className="py-3 px-4 text-slate-300 max-w-[180px] truncate">{p.next_action || '—'}</td>
                      <td className="py-3 px-4">
                        {p.linked_lead_id ? (
                          <span className="text-[#2DD8C9] text-[11px]">Lead {p.linked_lead_id}</span>
                        ) : p.linked_client_id ? (
                          <span className="text-emerald-300 text-[11px]">Client</span>
                        ) : p.matched_inquiry_id ? (
                          <span className="inline-flex items-center gap-1 text-amber-300 text-[11px]"><AlertTriangle className="w-3 h-3" aria-hidden="true" /> Inquiry</span>
                        ) : (
                          <span className="text-slate-400 text-[11px]">—</span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                        <div className="inline-flex items-center gap-1">
                          <button type="button" onClick={() => openDetail(p.id)} aria-label={`View profile for ${p.full_name}`} className="p-1.5 rounded text-slate-300 hover:text-[#2DD8C9] hover:bg-white/10 cursor-pointer">
                            <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                          {canWrite ? (
                            <button type="button" onClick={() => handleArchiveToggle(p)} aria-label={p.is_archived ? `Restore ${p.full_name}` : `Archive ${p.full_name}`} className="p-1.5 rounded text-slate-300 hover:text-amber-300 hover:bg-amber-500/10 cursor-pointer">
                              {p.is_archived ? <ArchiveRestore className="w-3.5 h-3.5" aria-hidden="true" /> : <Archive className="w-3.5 h-3.5" aria-hidden="true" />}
                            </button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {totalPages > 1 ? (
              <div className="px-4 py-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-300">
                <span>Page {filters.page} of {totalPages} ({state.data.count} total)</span>
                <div className="flex gap-1.5">
                  <button type="button" disabled={filters.page <= 1} onClick={() => setFilters((p) => ({ ...p, page: Math.max(1, p.page - 1) }))} className="p-1.5 rounded border border-white/15 disabled:opacity-40 cursor-pointer" aria-label="Previous page"><ChevronLeft className="w-3.5 h-3.5" /></button>
                  <button type="button" disabled={filters.page >= totalPages} onClick={() => setFilters((p) => ({ ...p, page: p.page + 1 }))} className="p-1.5 rounded border border-white/15 disabled:opacity-40 cursor-pointer" aria-label="Next page"><ChevronRight className="w-3.5 h-3.5" /></button>
                </div>
              </div>
            ) : null}
          </div>
        )}
      </>
    );
  };

  return (
    <CRMLayout
      title="Prospects"
      subtitle="Search, filter, import with column mapping, export, and manage full prospect profiles safely."
      breadcrumbs={[
        { label: 'Admin', tabId: 'overview' },
        { label: 'Outreach', tabId: 'outreach:overview' },
        { label: 'Prospects' },
      ]}
      roleLabel={crmProfile?.role_label}
      actions={actions}
      onNavigateTab={onNavigateTab}
    >
      {feedback ? <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} /> : null}
      {renderBody()}

      {/* Full Prospect Profile Drawer */}
      {detail.open ? (
        <div className="fixed inset-0 z-50 bg-black/70 flex justify-end" role="dialog" aria-modal="true" aria-label="Prospect Profile">
          <div className="w-full max-w-2xl h-full bg-[#061523] border-l border-white/10 overflow-y-auto p-5 sm:p-6 space-y-5">
            <div className="flex items-start justify-between gap-3 border-b border-white/10 pb-4">
              <div className="min-w-0">
                <p className="text-[11px] font-mono uppercase tracking-wider text-[#2DD8C9]">Prospect Profile · {detail.data?.id || ''}</p>
                <h2 className="text-xl font-bold text-white truncate">{detail.data?.full_name || 'Loading...'}</h2>
                <p className="text-xs text-slate-300 truncate">{detail.data?.email}</p>
              </div>
              <button type="button" onClick={() => setDetail({ open: false, loading: false, error: null, data: null })} aria-label="Close profile" className="p-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>

            {detail.loading ? (
              <CRMLoadingState label="Loading prospect profile..." />
            ) : detail.error ? (
              <CRMErrorState message={detail.error} onRetry={() => detail.data?.id && openDetail(detail.data.id)} />
            ) : detail.data && editForm ? (
              <>
                {/* Action Buttons */}
                <div className="flex flex-wrap gap-2">
                  {canWrite && !detail.data.linked_lead_id ? (
                    <button type="button" onClick={() => handlePromote(detail.data)} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer">
                      <UserPlus className="w-3.5 h-3.5" /> Promote to Lead
                    </button>
                  ) : null}
                  {canWrite ? (
                    <button type="button" onClick={() => handleArchiveToggle(detail.data)} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-amber-400/40 bg-amber-500/10 text-amber-200 text-xs font-semibold cursor-pointer">
                      {detail.data.is_archived ? <ArchiveRestore className="w-3.5 h-3.5" /> : <Archive className="w-3.5 h-3.5" />}
                      {detail.data.is_archived ? 'Restore Prospect' : 'Archive'}
                    </button>
                  ) : null}
                </div>

                {/* Linked CRM Strip */}
                <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2 text-xs">
                  <h3 className="font-semibold text-white">Linked CRM Records</h3>
                  <div className="flex flex-wrap gap-2">
                    {detail.data.linked_crm?.lead ? (
                      <button type="button" onClick={() => onNavigateTab?.('crm:leads')} className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#2DD8C9]/15 text-[#2DD8C9] cursor-pointer">
                        Lead: {detail.data.linked_crm.lead.name} ({detail.data.linked_crm.lead.stage}) <ArrowRight className="w-3 h-3" />
                      </button>
                    ) : <span className="text-slate-400">No linked Lead</span>}
                    {detail.data.linked_crm?.client ? (
                      <button type="button" onClick={() => onNavigateTab?.('crm:clients')} className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500/15 text-emerald-300 cursor-pointer">
                        Client: {detail.data.linked_crm.client.company_name} <ArrowRight className="w-3 h-3" />
                      </button>
                    ) : null}
                    {(detail.data.linked_crm?.deals || []).map((dl) => (
                      <button key={dl.id} type="button" onClick={() => onNavigateTab?.('crm:pipeline')} className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-cyan-500/15 text-cyan-200 cursor-pointer">
                        Deal: {dl.title} ({dl.currency} {dl.estimated_value})
                      </button>
                    ))}
                  </div>
                </div>

                {/* Delivery Block Warning */}
                {detail.data.delivery_blocked || DELIVERY_BLOCK_STAGES.has(detail.data.stage) ? (
                  <div className="rounded-xl border border-rose-400/40 bg-rose-500/10 p-3 text-xs text-rose-100">
                    <p className="font-semibold text-white">Delivery Blocked ({detail.data.stage})</p>
                    <p className="mt-0.5 text-rose-200/90">
                      {detail.data.delivery_blocked_reason || 'Unsafe retries are blocked for this address until corrected or overridden by CRM Admin.'}
                    </p>
                  </div>
                ) : null}

                {/* Editable Profile Form */}
                <form onSubmit={handleSaveDetail} className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-3 text-xs">
                  <h3 className="font-semibold text-white">Contact & Company Profile</h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div><label className="text-slate-300 block mb-1">Full Name</label><input type="text" disabled={!canWrite} value={editForm.full_name} onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-300 block mb-1">Role / Title</label><input type="text" disabled={!canWrite} value={editForm.role_title} onChange={(e) => setEditForm({ ...editForm, role_title: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-300 block mb-1">Company</label><input type="text" disabled={!canWrite} value={editForm.company_name} onChange={(e) => setEditForm({ ...editForm, company_name: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-300 block mb-1">Website</label><input type="text" disabled={!canWrite} value={editForm.website} onChange={(e) => setEditForm({ ...editForm, website: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-300 block mb-1">Country / Location</label><input type="text" disabled={!canWrite} value={editForm.country} onChange={(e) => setEditForm({ ...editForm, country: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-300 block mb-1">Service Fit</label><input type="text" disabled={!canWrite} value={editForm.service_fit} onChange={(e) => setEditForm({ ...editForm, service_fit: e.target.value })} placeholder="e.g. AI Automation, SaaS" className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-300 block mb-1">Source</label><input type="text" disabled={!canWrite} value={editForm.source} onChange={(e) => setEditForm({ ...editForm, source: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-300 block mb-1">Owner</label><select disabled={!canWrite} value={editForm.owner_id} onChange={(e) => setEditForm({ ...editForm, owner_id: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60"><option value="">Unassigned</option>{owners.map((o) => <option key={o.id} value={String(o.id)}>{o.username}</option>)}</select></div>
                    <div><label className="text-slate-300 block mb-1">Stage</label><select disabled={!canWrite} value={editForm.stage} onChange={(e) => setEditForm({ ...editForm, stage: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60">{STAGES.map((st) => <option key={st} value={st}>{st}</option>)}</select></div>
                    <div><label className="text-slate-300 block mb-1">Priority</label><select disabled={!canWrite} value={editForm.priority} onChange={(e) => setEditForm({ ...editForm, priority: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60">{PRIORITIES.map((pr) => <option key={pr} value={pr}>{pr}</option>)}</select></div>
                    <div><label className="text-slate-300 block mb-1">Score (0–100)</label><input type="number" min={0} max={100} disabled={!canWrite} value={editForm.score} onChange={(e) => setEditForm({ ...editForm, score: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div><label className="text-slate-300 block mb-1">Next Step Date</label><input type="datetime-local" disabled={!canWrite} value={editForm.next_action_at} onChange={(e) => setEditForm({ ...editForm, next_action_at: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div className="sm:col-span-2"><label className="text-slate-300 block mb-1">Next Step</label><input type="text" disabled={!canWrite} value={editForm.next_action} onChange={(e) => setEditForm({ ...editForm, next_action: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                    <div className="sm:col-span-2"><label className="text-slate-300 block mb-1">Notes</label><textarea rows={3} disabled={!canWrite} value={editForm.notes} onChange={(e) => setEditForm({ ...editForm, notes: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white disabled:opacity-60" /></div>
                  </div>
                  {canWrite ? (
                    <div className="flex justify-end"><button type="submit" disabled={editSaving} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{editSaving ? 'Saving...' : 'Save Changes'}</button></div>
                  ) : null}
                </form>

                {/* Canonical Stage Transition & History Panel */}
                <ProspectStagePanel
                  prospect={detail.data}
                  canWrite={canWrite}
                  isAdmin={crmProfile?.role === 'admin'}
                  onUpdated={async () => {
                    await openDetail(detail.data.id);
                    load();
                  }}
                  onFeedback={setFeedback}
                />

                {/* Email Timeline */}
                <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2 text-xs">
                  <h3 className="font-semibold text-white inline-flex items-center gap-1.5"><Mail className="w-3.5 h-3.5 text-[#2DD8C9]" /> Email Timeline ({detail.data.email_timeline?.length || 0})</h3>
                  {(detail.data.email_timeline || []).length === 0 ? <p className="text-slate-400">No outreach emails recorded yet.</p> : (
                    <ul className="divide-y divide-white/[0.06]">{detail.data.email_timeline.map((m) => (
                      <li key={m.id} className="py-2 flex justify-between gap-2">
                        <div><p className="text-white font-medium">{m.subject}</p><p className="text-[11px] text-slate-400">{m.direction} · {m.provider}</p></div>
                        <span className="text-[11px] text-[#2DD8C9]">{m.delivery_status}</span>
                      </li>
                    ))}</ul>
                  )}
                </div>

                {/* Tasks */}
                <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2 text-xs">
                  <h3 className="font-semibold text-white inline-flex items-center gap-1.5"><CalendarClock className="w-3.5 h-3.5 text-[#2DD8C9]" /> Tasks ({detail.data.tasks?.length || 0})</h3>
                  {(detail.data.tasks || []).length === 0 ? <p className="text-slate-400">No tasks linked to this prospect.</p> : (
                    <ul className="divide-y divide-white/[0.06]">{detail.data.tasks.map((t) => (
                      <li key={t.id} className="py-2 flex justify-between gap-2">
                        <span className="text-white">{t.title}</span><span className="text-slate-300">{t.status} · {t.assignee}</span>
                      </li>
                    ))}</ul>
                  )}
                </div>

                {/* Campaign & Sequence History */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                    <h3 className="font-semibold text-white inline-flex items-center gap-1.5"><Megaphone className="w-3.5 h-3.5 text-[#2DD8C9]" /> Campaigns</h3>
                    {(detail.data.campaign_history || []).length === 0 ? <p className="text-slate-400">None yet.</p> : detail.data.campaign_history.map((c) => <p key={c.id} className="text-slate-200">{c.campaign_name} <span className="text-[#2DD8C9]">({c.member_status})</span></p>)}
                  </div>
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                    <h3 className="font-semibold text-white inline-flex items-center gap-1.5"><GitBranch className="w-3.5 h-3.5 text-[#2DD8C9]" /> Sequences</h3>
                    {(detail.data.sequence_history || []).length === 0 ? <p className="text-slate-400">None yet.</p> : detail.data.sequence_history.map((s) => <p key={s.id} className="text-slate-200">{s.sequence_name} <span className="text-[#2DD8C9]">({s.status} · step {s.current_step_order})</span></p>)}
                  </div>
                </div>

                {/* Activity */}
                <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2 text-xs">
                  <h3 className="font-semibold text-white inline-flex items-center gap-1.5"><History className="w-3.5 h-3.5 text-[#2DD8C9]" /> Activity History</h3>
                  {(detail.data.audit_events || []).length === 0 ? <p className="text-slate-400">No events logged yet.</p> : (
                    <ul className="divide-y divide-white/[0.06]">{detail.data.audit_events.map((a) => (
                      <li key={a.id} className="py-1.5 text-slate-300"><span className="text-white">{a.summary}</span> — {a.actor}</li>
                    ))}</ul>
                  )}
                </div>
              </>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Add Prospect Modal */}
      {showAdd ? (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="New Outreach Prospect">
          <form onSubmit={handleCreate} className="w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4 text-xs">
            <div className="flex items-center justify-between"><h3 className="text-base font-bold text-white">Add Outreach Prospect</h3><button type="button" onClick={() => setShowAdd(false)} aria-label="Close" className="text-slate-300 hover:text-white cursor-pointer"><X className="w-4 h-4" /></button></div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="sm:col-span-2"><label className="block text-slate-300 mb-1">Email *</label><input required type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="block text-slate-300 mb-1">First Name</label><input type="text" value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="block text-slate-300 mb-1">Last Name</label><input type="text" value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="block text-slate-300 mb-1">Company</label><input type="text" value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="block text-slate-300 mb-1">Website</label><input type="text" value={form.website} onChange={(e) => setForm({ ...form, website: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="block text-slate-300 mb-1">Country</label><input type="text" value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="block text-slate-300 mb-1">Service Fit</label><input type="text" value={form.service_fit} onChange={(e) => setForm({ ...form, service_fit: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="block text-slate-300 mb-1">Priority</label><select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">{PRIORITIES.map((pr) => <option key={pr} value={pr}>{pr}</option>)}</select></div>
              <div><label className="block text-slate-300 mb-1">Score (0–100)</label><input type="number" min={0} max={100} value={form.score} onChange={(e) => setForm({ ...form, score: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div className="sm:col-span-2"><label className="block text-slate-300 mb-1">Notes</label><textarea rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
            </div>
            <div className="flex justify-end gap-2"><button type="button" onClick={() => setShowAdd(false)} className="px-4 py-2 rounded-lg border border-white/15 text-white cursor-pointer">Cancel</button><button type="submit" disabled={saving} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{saving ? 'Saving...' : 'Save Prospect'}</button></div>
          </form>
        </div>
      ) : null}

      {/* CSV Import with Column Mapping Preview */}
      {showImport ? (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Import Prospects CSV">
          <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4 text-xs">
            <div className="flex items-center justify-between"><h3 className="text-base font-bold text-white">Import Prospects (CSV Mapping & Validation)</h3><button type="button" onClick={() => setShowImport(false)} aria-label="Close" className="text-slate-300 hover:text-white cursor-pointer"><X className="w-4 h-4" /></button></div>
            <input type="file" accept=".csv,text/csv" aria-label="Choose CSV file" onChange={(e) => handleCSVSelect(e.target.files?.[0] || null)} className="w-full text-slate-200 file:mr-3 file:px-3 file:py-1.5 file:rounded file:border-0 file:bg-[#2DD8C9] file:text-[#0A1E2B] file:font-semibold" />

            {csvMeta ? (
              <div className="space-y-3">
                <p className="text-slate-300 font-semibold">Column Mapping Preview ({csvMeta.headers.length} columns detected)</p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {Object.entries(CSV_FIELD_LABELS).map(([field, label]) => (
                    <div key={field} className="flex items-center justify-between gap-2 bg-[#031019] border border-white/10 rounded px-2.5 py-1.5">
                      <span className="text-slate-300 truncate">{label}</span>
                      <select aria-label={`Map ${label}`} value={csvMap[field] || ''} onChange={(e) => setCsvMap((prev) => ({ ...prev, [field]: e.target.value }))} className="bg-[#0A1E2B] border border-white/15 rounded px-2 py-1 text-white max-w-[140px]">
                        <option value="">— Skip —</option>
                        {csvMeta.headers.map((h) => <option key={h} value={h}>{h}</option>)}
                      </select>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            {csvResult ? (
              <div className="rounded-xl border border-[#2DD8C9]/30 bg-[#031019] p-3 space-y-1 text-slate-200">
                <p className="font-semibold text-[#2DD8C9]">{csvResult.dry_run ? 'Dry-Run Validation Report' : 'Import Complete'}</p>
                <p>Processed: {csvResult.processed_rows} · {csvResult.dry_run ? 'Would create' : 'Created'}: {csvResult.created}</p>
                <p>Duplicates skipped: {csvResult.skipped_duplicate} · Invalid skipped: {csvResult.skipped_invalid}</p>
                <p>Suppressed flagged: {csvResult.flagged_suppressed} · CRM overlaps: {csvResult.matched_crm}</p>
              </div>
            ) : null}

            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setShowImport(false)} className="px-4 py-2 rounded-lg border border-white/15 text-white cursor-pointer">Close</button>
              <button type="button" disabled={!csvMeta || csvBusy} onClick={() => handleCSVRun(true)} className="px-4 py-2 rounded-lg border border-[#2DD8C9]/40 text-[#2DD8C9] disabled:opacity-40 cursor-pointer">{csvBusy ? 'Checking...' : 'Validate (Dry Run)'}</button>
              <button type="button" disabled={!csvMeta || csvBusy} onClick={() => handleCSVRun(false)} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold disabled:opacity-40 cursor-pointer">{csvBusy ? 'Importing...' : 'Import Now'}</button>
            </div>
          </div>
        </div>
      ) : null}
    </CRMLayout>
  );
}

function ProspectStagePanel({ prospect, canWrite, isAdmin, onUpdated, onFeedback }) {
  const [targetStage, setTargetStage] = useState(prospect.stage || 'New Prospect');
  const [reason, setReason] = useState('');
  const [nextAction, setNextAction] = useState(prospect.next_action || '');
  const [overrideCompliance, setOverrideCompliance] = useState(false);
  const [history, setHistory] = useState([]);
  const [saving, setSaving] = useState(false);

  const loadHistory = useCallback(async () => {
    const res = await apiClient.getOutreachProspectStageHistory(prospect.id);
    if (res.ok) setHistory(res.data.results || []);
  }, [prospect.id]);

  useEffect(() => {
    setTargetStage(prospect.stage || 'New Prospect');
    setNextAction(prospect.next_action || '');
    setReason('');
    setOverrideCompliance(false);
    loadHistory();
  }, [prospect.id, prospect.stage, prospect.next_action, loadHistory]);

  const handleTransition = async (e) => {
    e.preventDefault();
    setSaving(true);
    const res = await apiClient.transitionOutreachProspectStage(prospect.id, {
      stage: targetStage,
      reason: reason.trim(),
      next_action: nextAction.trim(),
      expected_stage: prospect.stage,
      override_compliance: overrideCompliance,
    });
    setSaving(false);
    if (!res.ok) {
      onFeedback?.({ type: 'error', message: res.error || 'Stage transition blocked.' });
      return;
    }
    onFeedback?.({ type: 'success', message: `Stage updated to ${res.data.prospect.stage}.` });
    await loadHistory();
    await onUpdated?.();
  };

  const needsAttentionSelected = targetStage === 'Needs Attention';

  return (
    <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold text-white">Stage Transition & History</h3>
        <span className="px-2 py-0.5 rounded bg-[#2DD8C9]/15 text-[#2DD8C9] text-[11px]">{prospect.stage}</span>
      </div>
      {canWrite ? (
        <form onSubmit={handleTransition} className="space-y-2.5">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <div>
              <label className="text-slate-300 block mb-1">Move to Stage / Exception</label>
              <select value={targetStage} onChange={(e) => setTargetStage(e.target.value)} className="w-full rounded bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white">
                {STAGES.map((st) => <option key={st} value={st}>{st}</option>)}
              </select>
            </div>
            <div>
              <label className="text-slate-300 block mb-1">Reason {needsAttentionSelected ? '*' : '(logged)'}</label>
              <input type="text" required={needsAttentionSelected} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why is the stage changing?" className="w-full rounded bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white" />
            </div>
          </div>
          {needsAttentionSelected ? (
            <div>
              <label className="text-slate-300 block mb-1">Required Next Action *</label>
              <input type="text" required value={nextAction} onChange={(e) => setNextAction(e.target.value)} placeholder="e.g. Verify decision maker email or call Tuesday" className="w-full rounded bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white" />
            </div>
          ) : null}
          {isAdmin && (prospect.delivery_blocked || DELIVERY_BLOCK_STAGES.has(prospect.stage)) ? (
            <label className="inline-flex items-center gap-2 text-amber-200 cursor-pointer">
              <input type="checkbox" checked={overrideCompliance} onChange={(e) => setOverrideCompliance(e.target.checked)} />
              Admin compliance override (requires documented reason)
            </label>
          ) : null}
          <div className="flex justify-end">
            <button type="submit" disabled={saving} className="px-3.5 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50">
              {saving ? 'Updating...' : 'Update Stage'}
            </button>
          </div>
        </form>
      ) : null}
      <div className="pt-1 border-t border-white/10">
        <p className="text-[11px] font-semibold text-slate-300 mb-1.5">Stage History ({history.length})</p>
        {history.length === 0 ? (
          <p className="text-slate-400">No stage transitions logged yet.</p>
        ) : (
          <ul className="divide-y divide-white/[0.06] max-h-40 overflow-y-auto">
            {history.map((h) => (
              <li key={h.id} className="py-1.5 space-y-0.5">
                <p className="text-white">
                  {h.from_stage || '—'} → <span className="text-[#2DD8C9] font-semibold">{h.to_stage}</span>
                  <span className="text-slate-400 ml-2">by {h.actor}</span>
                </p>
                <p className="text-[11px] text-slate-400">{h.reason || '—'} · {new Date(h.created_at).toLocaleString()}</p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
