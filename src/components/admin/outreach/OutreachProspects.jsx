import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Ban,
  ChevronLeft,
  ChevronRight,
  Plus,
  RefreshCw,
  Search,
  Trash2,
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
  'New',
  'Researching',
  'Contacted',
  'Engaged',
  'Replied',
  'Qualified',
  'Unqualified',
  'Converted',
  'Unsubscribed',
  'Bounced',
];

const PRIORITIES = ['Low', 'Medium', 'High', 'Urgent'];

export default function OutreachProspects({ onNavigateTab, crmProfile, showToast }) {
  const [state, setState] = useState({ loading: true, error: null, status: null, data: null });
  const [feedback, setFeedback] = useState(null);
  const [owners, setOwners] = useState([]);
  const [filters, setFilters] = useState(() => {
    const params = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : new URLSearchParams();
    return {
      q: params.get('q') || '',
      stage: params.get('stage') || 'all',
      priority: params.get('priority') || 'all',
      suppressed: params.get('suppressed') || '',
      sort: params.get('sort') || '-created_at',
      page: 1,
    };
  });
  const [showAdd, setShowAdd] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [saving, setSaving] = useState(false);
  const [csvFile, setCsvFile] = useState(null);
  const [csvResult, setCsvResult] = useState(null);
  const [csvBusy, setCsvBusy] = useState(false);
  const [form, setForm] = useState({
    email: '',
    first_name: '',
    last_name: '',
    company_name: '',
    website: '',
    role_title: '',
    country: '',
    phone: '',
    priority: 'Medium',
    tags: '',
    source: 'Manual Entry',
    owner_id: '',
  });
  const seqRef = useRef(0);

  const canWrite = Boolean(crmProfile?.outreach_can_write);
  const isAdmin = crmProfile?.role === 'admin';

  const load = useCallback(async (override = {}) => {
    const seq = ++seqRef.current;
    const f = { ...filters, ...override };
    setState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    const res = await apiClient.getOutreachProspects({
      q: f.q,
      stage: f.stage,
      priority: f.priority,
      suppressed: f.suppressed,
      sort: f.sort,
      page: f.page,
      page_size: 20,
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
    apiClient.getOutreachProspectOwners().then((res) => {
      if (res.ok && Array.isArray(res.data)) setOwners(res.data);
    });
    return () => { seqRef.current += 1; };
  }, [load]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    const res = await apiClient.createOutreachProspect({
      ...form,
      owner_id: form.owner_id ? Number(form.owner_id) : null,
    });
    setSaving(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not create prospect.' });
      return;
    }
    const warn = res.data?.warnings || {};
    const msg = warn.suppressed
      ? 'Prospect saved and automatically marked Unsubscribed (active suppression match).'
      : warn.existing_client_id || warn.matched_inquiry_id
        ? 'Prospect saved and linked to matching existing CRM record.'
        : 'Outreach prospect created.';
    setShowAdd(false);
    setForm({ email: '', first_name: '', last_name: '', company_name: '', website: '', role_title: '', country: '', phone: '', priority: 'Medium', tags: '', source: 'Manual Entry', owner_id: '' });
    setFeedback({ type: 'success', message: msg });
    showToast?.(msg, 'success');
    load({ page: 1 });
  };

  const handleStageChange = async (id, stage) => {
    const res = await apiClient.updateOutreachProspect(id, { stage });
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Failed to update stage.' });
      return;
    }
    load();
  };

  const handlePromote = async (p) => {
    const res = await apiClient.promoteOutreachProspectToLead(p.id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not promote prospect.' });
      return;
    }
    setFeedback({ type: res.data?.duplicate ? 'info' : 'success', message: res.data?.detail || 'Promoted to CRM Lead.' });
    showToast?.(res.data?.detail || 'Promoted to CRM Lead.', 'success');
    load();
  };

  const handleDelete = async (p) => {
    if (!window.confirm(`Delete prospect ${p.full_name} (${p.email})?`)) return;
    const res = await apiClient.deleteOutreachProspect(p.id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not delete prospect.' });
      return;
    }
    setFeedback({ type: 'success', message: 'Prospect deleted.' });
    load();
  };

  const handleCSV = async (dryRun) => {
    if (!csvFile) return;
    setCsvBusy(true);
    setCsvResult(null);
    const res = await apiClient.importOutreachProspectsCSV(csvFile, { dryRun });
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

  const actions = (
    <>
      <button
        type="button"
        onClick={() => load()}
        disabled={state.loading}
        className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] text-xs font-semibold cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
      >
        <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} aria-hidden="true" />
        <span>Refresh</span>
      </button>
      {canWrite ? (
        <>
          <button
            type="button"
            onClick={() => { setShowImport(true); setCsvResult(null); }}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-[#2DD8C9]/40 bg-[#2DD8C9]/10 text-[#2DD8C9] hover:bg-[#2DD8C9]/20 text-xs font-semibold cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
          >
            <Upload className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Import CSV</span>
          </button>
          <button
            type="button"
            onClick={() => setShowAdd(true)}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] text-xs font-semibold cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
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

    const s = state.data?.summary || {};
    const rows = state.data?.results || [];
    const totalPages = state.data?.total_pages || 1;

    return (
      <>
        {/* Summary Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          {[
            { label: 'Total', value: s.total ?? 0 },
            { label: 'New', value: s.new ?? 0 },
            { label: 'Contacted', value: s.contacted ?? 0 },
            { label: 'Replied', value: s.replied ?? 0 },
            { label: 'Converted', value: s.converted ?? 0 },
            { label: 'Suppressed', value: s.suppressed ?? 0 },
          ].map((k) => (
            <div key={k.label} className="rounded-xl border border-white/10 bg-[#0A1E2B] p-3.5">
              <p className="text-[11px] uppercase tracking-wider text-slate-300">{k.label}</p>
              <p className="mt-1 text-xl font-bold text-white tabular-nums">{k.value}</p>
            </div>
          ))}
        </div>

        {/* Filter Bar */}
        <div className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-4 flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search prospects"
              value={filters.q}
              onChange={(e) => setFilters((prev) => ({ ...prev, q: e.target.value, page: 1 }))}
              placeholder="Search name, email, company, role..."
              className="w-full pl-9 pr-3 py-2 rounded-lg bg-[#031019] border border-white/15 text-xs text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
            />
          </div>
          <select
            aria-label="Filter by stage"
            value={filters.stage}
            onChange={(e) => setFilters((prev) => ({ ...prev, stage: e.target.value, page: 1 }))}
            className="px-3 py-2 rounded-lg bg-[#031019] border border-white/15 text-xs text-white focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
          >
            <option value="all">All Stages</option>
            {STAGES.map((st) => <option key={st} value={st}>{st}</option>)}
          </select>
          <select
            aria-label="Filter by priority"
            value={filters.priority}
            onChange={(e) => setFilters((prev) => ({ ...prev, priority: e.target.value, page: 1 }))}
            className="px-3 py-2 rounded-lg bg-[#031019] border border-white/15 text-xs text-white focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
          >
            <option value="all">All Priorities</option>
            {PRIORITIES.map((pr) => <option key={pr} value={pr}>{pr}</option>)}
          </select>
          <select
            aria-label="Filter by suppression"
            value={filters.suppressed}
            onChange={(e) => setFilters((prev) => ({ ...prev, suppressed: e.target.value, page: 1 }))}
            className="px-3 py-2 rounded-lg bg-[#031019] border border-white/15 text-xs text-white focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
          >
            <option value="">All Status</option>
            <option value="false">Not Suppressed</option>
            <option value="true">Suppressed Only</option>
          </select>
        </div>

        {/* Table or Empty */}
        {rows.length === 0 ? (
          <CRMEmptyState
            icon={UserPlus}
            title="No outreach prospects found"
            description="Add a prospect manually or upload a CSV file with dry-run duplicate & suppression checks."
            action={
              canWrite ? (
                <button
                  type="button"
                  onClick={() => setShowAdd(true)}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Add First Prospect</span>
                </button>
              ) : null
            }
          />
        ) : (
          <div className="rounded-2xl border border-white/10 bg-[#0A1E2B] overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-white/10 bg-[#031019]/70 text-slate-300 uppercase tracking-wider text-[11px]">
                  <tr>
                    <th className="py-3 px-4">Prospect</th>
                    <th className="py-3 px-4">Company</th>
                    <th className="py-3 px-4">Stage</th>
                    <th className="py-3 px-4">CRM Link</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {rows.map((p) => (
                    <tr key={p.id} className="hover:bg-white/[0.03]">
                      <td className="py-3 px-4">
                        <div className="font-semibold text-white flex items-center gap-1.5">
                          <span>{p.full_name}</span>
                          {p.is_suppressed ? (
                            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-400/35 text-rose-300 text-[10px]">
                              <Ban className="w-2.5 h-2.5" aria-hidden="true" /> Suppressed
                            </span>
                          ) : null}
                        </div>
                        <div className="text-[11px] text-slate-300">{p.email}</div>
                      </td>
                      <td className="py-3 px-4 text-slate-200">
                        <div>{p.company_name || '—'}</div>
                        <div className="text-[11px] text-slate-400">{p.role_title || p.country || ''}</div>
                      </td>
                      <td className="py-3 px-4">
                        {canWrite ? (
                          <select
                            aria-label={`Stage for ${p.full_name}`}
                            value={p.stage}
                            onChange={(e) => handleStageChange(p.id, e.target.value)}
                            className="px-2 py-1 rounded bg-[#031019] border border-white/15 text-[11px] text-[#2DD8C9]"
                          >
                            {STAGES.map((st) => <option key={st} value={st}>{st}</option>)}
                          </select>
                        ) : (
                          <span className="px-2 py-0.5 rounded-full bg-[#2DD8C9]/15 text-[#2DD8C9] text-[11px]">{p.stage}</span>
                        )}
                      </td>
                      <td className="py-3 px-4">
                        {p.linked_lead_id ? (
                          <button
                            type="button"
                            onClick={() => onNavigateTab?.('crm:leads')}
                            className="inline-flex items-center gap-1 text-[#2DD8C9] hover:underline text-[11px] cursor-pointer"
                          >
                            <span>Lead {p.linked_lead_id}</span>
                            <ArrowRight className="w-3 h-3" aria-hidden="true" />
                          </button>
                        ) : p.linked_client_id ? (
                          <button
                            type="button"
                            onClick={() => onNavigateTab?.('crm:clients')}
                            className="inline-flex items-center gap-1 text-emerald-300 hover:underline text-[11px] cursor-pointer"
                          >
                            <span>Client</span>
                          </button>
                        ) : p.matched_inquiry_id ? (
                          <span className="inline-flex items-center gap-1 text-amber-300 text-[11px]">
                            <AlertTriangle className="w-3 h-3" aria-hidden="true" /> Inquiry match
                          </span>
                        ) : (
                          <span className="text-slate-400 text-[11px]">—</span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          {canWrite && !p.linked_lead_id ? (
                            <button
                              type="button"
                              onClick={() => handlePromote(p)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#2DD8C9]/15 border border-[#2DD8C9]/35 text-[#2DD8C9] hover:bg-[#2DD8C9]/25 text-[11px] font-medium cursor-pointer"
                            >
                              <UserPlus className="w-3 h-3" aria-hidden="true" />
                              <span>Promote to Lead</span>
                            </button>
                          ) : null}
                          {isAdmin && !p.linked_lead_id ? (
                            <button
                              type="button"
                              onClick={() => handleDelete(p)}
                              aria-label={`Delete ${p.full_name}`}
                              className="p-1.5 rounded text-slate-400 hover:text-rose-300 hover:bg-rose-500/10 cursor-pointer"
                            >
                              <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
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
                  <button
                    type="button"
                    disabled={filters.page <= 1}
                    onClick={() => setFilters((prev) => ({ ...prev, page: Math.max(1, prev.page - 1) }))}
                    className="p-1.5 rounded border border-white/15 disabled:opacity-40 cursor-pointer"
                    aria-label="Previous page"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    disabled={filters.page >= totalPages}
                    onClick={() => setFilters((prev) => ({ ...prev, page: prev.page + 1 }))}
                    className="p-1.5 rounded border border-white/15 disabled:opacity-40 cursor-pointer"
                    aria-label="Next page"
                  >
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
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
      subtitle="Target contacts, company metadata, deduplication status, and Lead linking."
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

      {/* Add Prospect Modal */}
      {showAdd ? (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="New Outreach Prospect">
          <form onSubmit={handleCreate} className="w-full max-w-lg rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-white">Add Outreach Prospect</h3>
              <button type="button" onClick={() => setShowAdd(false)} aria-label="Close" className="text-slate-300 hover:text-white cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div className="sm:col-span-2">
                <label className="block text-slate-300 mb-1">Email *</label>
                <input required type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">First Name</label>
                <input type="text" value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Last Name</label>
                <input type="text" value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Company</label>
                <input type="text" value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Website / Domain</label>
                <input type="text" value={form.website} onChange={(e) => setForm({ ...form, website: e.target.value })} placeholder="https://example.com" className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Role / Title</label>
                <input type="text" value={form.role_title} onChange={(e) => setForm({ ...form, role_title: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Country</label>
                <input type="text" value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Priority</label>
                <select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                  {PRIORITIES.map((pr) => <option key={pr} value={pr}>{pr}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Owner</label>
                <select value={form.owner_id} onChange={(e) => setForm({ ...form, owner_id: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                  <option value="">Unassigned</option>
                  {owners.map((o) => <option key={o.id} value={o.id}>{o.username}</option>)}
                </select>
              </div>
              <div className="sm:col-span-2">
                <label className="block text-slate-300 mb-1">Tags (comma separated)</label>
                <input type="text" value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} placeholder="ai, saas, enterprise" className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowAdd(false)} className="px-4 py-2 rounded-lg border border-white/15 text-xs text-white cursor-pointer">Cancel</button>
              <button type="submit" disabled={saving} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold disabled:opacity-50 cursor-pointer">
                {saving ? 'Saving...' : 'Save Prospect'}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      {/* CSV Import Modal */}
      {showImport ? (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Import Prospects CSV">
          <div className="w-full max-w-lg rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4 text-xs">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-white">Import Prospects (CSV)</h3>
              <button type="button" onClick={() => setShowImport(false)} aria-label="Close" className="text-slate-300 hover:text-white cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-slate-300">
              In-memory import (max 2 MB, 500 rows). Columns supported: <code>email</code> (required), <code>first_name</code>, <code>last_name</code>, <code>company</code>, <code>website</code>, <code>role_title</code>, <code>country</code>, <code>phone</code>.
            </p>
            <input
              type="file"
              accept=".csv,text/csv"
              aria-label="Choose CSV file"
              onChange={(e) => { setCsvFile(e.target.files?.[0] || null); setCsvResult(null); }}
              className="w-full text-slate-200 file:mr-3 file:px-3 file:py-1.5 file:rounded file:border-0 file:bg-[#2DD8C9] file:text-[#0A1E2B] file:font-semibold"
            />
            {csvResult ? (
              <div className="rounded-xl border border-white/10 bg-[#031019] p-3 space-y-1 text-slate-200">
                <p className="font-semibold text-[#2DD8C9]">{csvResult.dry_run ? 'Dry-Run Preview' : 'Import Complete'}</p>
                <p>Processed: {csvResult.processed_rows} · {csvResult.dry_run ? 'Would create' : 'Created'}: {csvResult.created}</p>
                <p>Duplicates skipped: {csvResult.skipped_duplicate} · Invalid skipped: {csvResult.skipped_invalid}</p>
                <p>Suppressed flagged: {csvResult.flagged_suppressed} · CRM matches: {csvResult.matched_crm}</p>
              </div>
            ) : null}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowImport(false)} className="px-4 py-2 rounded-lg border border-white/15 text-white cursor-pointer">Close</button>
              <button type="button" disabled={!csvFile || csvBusy} onClick={() => handleCSV(true)} className="px-4 py-2 rounded-lg border border-[#2DD8C9]/40 text-[#2DD8C9] disabled:opacity-40 cursor-pointer">
                {csvBusy ? 'Checking...' : 'Dry-Run Preview'}
              </button>
              <button type="button" disabled={!csvFile || csvBusy} onClick={() => handleCSV(false)} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold disabled:opacity-40 cursor-pointer">
                {csvBusy ? 'Importing...' : 'Import Now'}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </CRMLayout>
  );
}

