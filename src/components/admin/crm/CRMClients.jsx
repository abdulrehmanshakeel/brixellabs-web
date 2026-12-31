import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Eye,
  Globe,
  Link2,
  Mail,
  MessageCircle,
  Plus,
  RefreshCw,
  Search,
  User,
  X,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from './CRMLayout';
import CRMPrivateNotesPanel from './CRMPrivateNotesPanel';
import {
  CRMErrorState,
  CRMFeedbackBanner,
  CRMLoadingState,
  CRMUnauthorizedState,
} from './CRMStates';
import { buildSafeWhatsAppUrl, decodeDisplayText, formatInquiryDate } from '../../../utils/inquiryUtils';

const STATUS_OPTIONS = ['Active', 'Onboarding', 'Paused', 'Inactive'];

const STATUS_BADGE = {
  Active: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  Onboarding: 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35',
  Paused: 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  Inactive: 'bg-white/5 text-slate-300 border-white/15',
};

const EMPTY_CREATE = {
  company_name: '',
  contact_name: '',
  email: '',
  phone: '',
  country: '',
  website: '',
  services_text: '',
  status: 'Active',
  owner: '',
};

export default function CRMClients({ onNavigateTab, crmProfile, showToast }) {
  const role = crmProfile?.role || null;
  const canWrite = Boolean(crmProfile ? crmProfile.can_write : false);
  const canCreateClient = role === 'admin' || role === 'sales';

  const [listState, setListState] = useState({
    loading: true,
    error: null,
    status: null,
    results: [],
    count: 0,
    page: 1,
    totalPages: 1,
    summary: { total: 0, active: 0, onboarding: 0, paused: 0, inactive: 0 },
  });

  const [owners, setOwners] = useState([]);
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [ownerFilter, setOwnerFilter] = useState('all');
  const [sortBy, setSortBy] = useState('-created_at');
  const [page, setPage] = useState(1);

  const [selectedId, setSelectedId] = useState(null);
  const [detailState, setDetailState] = useState({ loading: false, error: null, data: null });
  const [editDraft, setEditDraft] = useState(null);
  const [detailBusy, setDetailBusy] = useState(false);
  const [detailFeedback, setDetailFeedback] = useState(null);

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(EMPTY_CREATE);
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState('');
  const [duplicateConflict, setDuplicateConflict] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const listSeqRef = useRef(0);
  const detailSeqRef = useRef(0);

  useEffect(() => {
    const trimmed = searchInput.trim();
    if (trimmed === debouncedSearch) return undefined;
    const timer = setTimeout(() => {
      setDebouncedSearch(trimmed);
      setPage(1);
    }, 250);
    return () => clearTimeout(timer);
  }, [searchInput, debouncedSearch]);

  useEffect(() => {
    let active = true;
    (async () => {
      const res = await apiClient.getCRMClientOwners();
      if (!active) return;
      if (res.ok && Array.isArray(res.data)) setOwners(res.data);
    })();
    return () => {
      active = false;
    };
  }, []);

  const loadClients = useCallback(async () => {
    const seq = ++listSeqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, status: null }));

    const res = await apiClient.getCRMClients({
      q: debouncedSearch || undefined,
      status: statusFilter !== 'all' ? statusFilter : undefined,
      owner: ownerFilter !== 'all' ? ownerFilter : undefined,
      sort: sortBy,
      page,
      page_size: 12,
    });
    if (seq !== listSeqRef.current) return;

    if (!res.ok) {
      setListState((prev) => ({
        ...prev,
        loading: false,
        error: res.networkError
          ? 'Cannot reach the Django API server. Start the backend and retry.'
          : res.error || 'Failed to load clients.',
        status: res.status || (res.networkError ? 0 : 500),
      }));
      return;
    }

    setListState((prev) => {
      const payload = Array.isArray(res.data)
        ? { count: res.data.length, page: 1, total_pages: 1, results: res.data, summary: prev.summary }
        : res.data;
      return {
        loading: false,
        error: null,
        status: 200,
        results: payload.results || [],
        count: payload.count ?? 0,
        page: payload.page ?? page,
        totalPages: payload.total_pages ?? 1,
        summary: payload.summary || prev.summary,
      };
    });
  }, [debouncedSearch, statusFilter, ownerFilter, sortBy, page]);

  useEffect(() => {
    loadClients();
    return () => {
      listSeqRef.current += 1;
    };
  }, [loadClients]);

  const hydrateDraft = (client) => {
    setEditDraft({
      company_name: decodeDisplayText(client.company_name || ''),
      contact_name: decodeDisplayText(client.contact_name || ''),
      email: decodeDisplayText(client.email || ''),
      phone: decodeDisplayText(client.phone || ''),
      country: decodeDisplayText(client.country || ''),
      website: client.website || '',
      services_text: Array.isArray(client.services) ? client.services.map(decodeDisplayText).join(', ') : '',
      status: client.status || 'Active',
      owner: client.owner ? String(client.owner) : '',
    });
  };

  const openClientDetail = useCallback(async (id) => {
    if (!id) return;
    setSelectedId(id);
    setEditDraft(null);
    setDetailFeedback(null);
    const seq = ++detailSeqRef.current;
    setDetailState({ loading: true, error: null, data: null });

    const res = await apiClient.getCRMClient(id);
    if (seq !== detailSeqRef.current) return;

    if (!res.ok) {
      setDetailState({ loading: false, error: res.error || 'Could not load client profile.', data: null });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const deepId = params.get('client');
    if (deepId) openClientDetail(deepId);
  }, [openClientDetail]);

  const closeDetail = () => {
    detailSeqRef.current += 1;
    setSelectedId(null);
    setEditDraft(null);
    setDetailState({ loading: false, error: null, data: null });
    setDetailFeedback(null);
    const url = new URL(window.location.href);
    if (url.searchParams.has('client')) {
      url.searchParams.delete('client');
      window.history.replaceState({}, '', url.pathname + url.search);
    }
  };

  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === 'Escape') {
        if (isCreateOpen) setIsCreateOpen(false);
        else if (selectedId) closeDetail();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isCreateOpen, selectedId]);

  const parseServices = (text) =>
    String(text || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

  const handleSaveDetail = async (e) => {
    e.preventDefault();
    if (!canWrite || !detailState.data || !editDraft || detailBusy) return;
    if (editDraft.contact_name.trim().length < 2) {
      setDetailFeedback({ type: 'error', message: 'Contact name must be at least 2 characters.' });
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(editDraft.email.trim())) {
      setDetailFeedback({ type: 'error', message: 'Please enter a valid email address.' });
      return;
    }

    setDetailBusy(true);
    setDetailFeedback(null);
    const res = await apiClient.updateCRMClient(detailState.data.id, {
      company_name: editDraft.company_name.trim(),
      contact_name: editDraft.contact_name.trim(),
      email: editDraft.email.trim(),
      phone: editDraft.phone.trim(),
      country: editDraft.country.trim(),
      website: editDraft.website.trim(),
      services: parseServices(editDraft.services_text),
      status: editDraft.status,
      owner: editDraft.owner ? Number(editDraft.owner) : null,
    });
    setDetailBusy(false);

    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not update client profile.' });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
    setDetailFeedback({ type: 'success', message: 'Client profile updated.' });
    showToast?.('Client updated.', 'success');
    loadClients();
  };

  const submitCreateClient = async (confirmSeparate = false) => {
    setCreateError('');
    if (!confirmSeparate) setDuplicateConflict(null);
    if (createForm.contact_name.trim().length < 2) {
      setCreateError('Contact name is required (at least 2 characters).');
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(createForm.email.trim())) {
      setCreateError('Please enter a valid email address.');
      return;
    }

    setCreateBusy(true);
    const res = await apiClient.createCRMClient({
      company_name: createForm.company_name.trim(),
      contact_name: createForm.contact_name.trim(),
      email: createForm.email.trim(),
      phone: createForm.phone.trim(),
      country: createForm.country.trim(),
      website: createForm.website.trim(),
      services: parseServices(createForm.services_text),
      status: createForm.status,
      owner: createForm.owner ? Number(createForm.owner) : null,
      confirm_create_separate: confirmSeparate,
    });
    setCreateBusy(false);

    if (res.status === 409) {
      setDuplicateConflict(res.data || { detail: res.error, matches: [], match_type: 'exact' });
      return;
    }
    if (!res.ok) {
      setCreateError(res.error || 'Could not create client.');
      return;
    }
    setDuplicateConflict(null);
    setCreateForm(EMPTY_CREATE);
    setIsCreateOpen(false);
    setFeedback({ type: 'success', message: `Client "${decodeDisplayText(res.data.company_name || res.data.contact_name)}" created.` });
    showToast?.('Client created.', 'success');
    loadClients();
  };

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: 'Clients' },
  ];

  const actions = (
    <>
      <button type="button" onClick={loadClients} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] text-xs font-medium cursor-pointer">
        <RefreshCw className={`w-3.5 h-3.5 ${listState.loading ? 'animate-spin' : ''}`} aria-hidden="true" />
        <span>Refresh</span>
      </button>
      {canCreateClient ? (
        <button
          type="button"
          onClick={() => {
            setCreateError('');
            setDuplicateConflict(null);
            setCreateForm(EMPTY_CREATE);
            setIsCreateOpen(true);
          }}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] text-xs font-semibold cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" aria-hidden="true" />
          <span>New Client</span>
        </button>
      ) : null}
    </>
  );

  const renderContent = () => {
    if (listState.status === 401 || listState.status === 403) {
      return (
        <CRMUnauthorizedState
          statusCode={listState.status}
          message={listState.status === 401 ? 'Please sign in with a Django staff account to view Clients.' : 'Your role does not have permission to view Clients.'}
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
      );
    }

    const { summary } = listState;

    return (
      <>
        <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
          {[
            { label: 'Total Clients', value: summary.total, filter: 'all' },
            { label: 'Active', value: summary.active, filter: 'Active', accent: true },
            { label: 'Onboarding', value: summary.onboarding, filter: 'Onboarding' },
            { label: 'Paused', value: summary.paused, filter: 'Paused' },
          ].map((card) => (
            <button
              key={card.label}
              type="button"
              onClick={() => { setStatusFilter(card.filter); setPage(1); }}
              className={`text-left rounded-xl border p-3 transition-colors cursor-pointer ${
                statusFilter === card.filter && card.filter !== 'all'
                  ? 'border-[#2DD8C9] bg-[#2DD8C9]/10'
                  : 'border-white/10 bg-[#0A1E2B]/85 hover:border-[#2DD8C9]/50'
              }`}
            >
              <div className="text-[11px] text-slate-400 font-medium">{card.label}</div>
              <div className={`text-xl font-bold mt-0.5 ${card.accent ? 'text-[#2DD8C9]' : 'text-white'}`}>{card.value ?? 0}</div>
            </button>
          ))}
        </div>

        <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-3 flex flex-wrap items-center gap-2 text-xs">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search clients"
              placeholder="Search company, contact, email, country, lead ID..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-white placeholder-slate-400 focus:outline-none focus:border-[#2DD8C9]"
            />
          </div>
          <select aria-label="Filter by status" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white focus:outline-none focus:border-[#2DD8C9]">
            <option value="all">All Statuses</option>
            {STATUS_OPTIONS.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <select aria-label="Filter by owner" value={ownerFilter} onChange={(e) => { setOwnerFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white focus:outline-none focus:border-[#2DD8C9]">
            <option value="all">All Owners</option>
            <option value="me">Assigned to Me</option>
            <option value="unassigned">Unassigned</option>
            {owners.map((u) => <option key={u.id} value={String(u.id)}>{u.username}</option>)}
          </select>
          <select aria-label="Sort clients" value={sortBy} onChange={(e) => { setSortBy(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white focus:outline-none focus:border-[#2DD8C9]">
            <option value="-created_at">Newest First</option>
            <option value="company_name">Company (A–Z)</option>
            <option value="contact_name">Contact (A–Z)</option>
            <option value="status">Status</option>
          </select>
        </div>

        <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
          {listState.loading ? (
            <div className="p-6"><CRMLoadingState label="Loading clients..." /></div>
          ) : listState.error ? (
            <div className="p-6"><CRMErrorState message={listState.error} onRetry={loadClients} /></div>
          ) : listState.results.length === 0 ? (
            <div className="p-10 text-center space-y-2">
              <Building2 className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" aria-hidden="true" />
              <h3 className="text-sm font-semibold text-white">No clients yet</h3>
              <p className="text-xs text-slate-400">
                Convert a Won lead from CRM Leads or create a client manually.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs text-slate-200">
                <thead className="bg-[#031019]/70 text-[11px] font-semibold text-slate-400 uppercase tracking-wider border-b border-white/10">
                  <tr>
                    <th className="py-3 px-4">Client / Company</th>
                    <th className="py-3 px-4">Contact</th>
                    <th className="py-3 px-4">Services</th>
                    <th className="py-3 px-4">Status &amp; Owner</th>
                    <th className="py-3 px-4">Origin</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {listState.results.map((c) => {
                    const waUrl = c.whatsapp_url || buildSafeWhatsAppUrl(c.phone, c.contact_name);
                    return (
                      <tr key={c.id} onClick={() => openClientDetail(c.id)} className="hover:bg-white/[0.04] cursor-pointer transition-colors">
                        <td className="py-3 px-4">
                          <div className="font-semibold text-white">{decodeDisplayText(c.company_name || c.contact_name)}</div>
                          <div className="text-[11px] text-slate-400 flex items-center gap-1 mt-0.5">
                            <Globe className="w-3 h-3" aria-hidden="true" />
                            <span>{decodeDisplayText(c.country || '—')}</span>
                          </div>
                        </td>
                        <td className="py-3 px-4">
                          <div className="text-white">{decodeDisplayText(c.contact_name)}</div>
                          <div className="text-[11px] text-slate-400 font-mono">{decodeDisplayText(c.email)}</div>
                        </td>
                        <td className="py-3 px-4">
                          {Array.isArray(c.services) && c.services.length > 0 ? (
                            <div className="flex flex-wrap gap-1">
                              {c.services.slice(0, 2).map((s, i) => (
                                <span key={i} className="px-1.5 py-0.5 rounded bg-white/5 border border-white/10 text-[10px] text-slate-200">{decodeDisplayText(s)}</span>
                              ))}
                              {c.services.length > 2 ? <span className="text-[10px] text-slate-400">+{c.services.length - 2}</span> : null}
                            </div>
                          ) : (
                            <span className="text-slate-500">—</span>
                          )}
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span className={`inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold border ${STATUS_BADGE[c.status] || STATUS_BADGE.Active}`}>{c.status}</span>
                          <div className="text-[11px] text-slate-400 flex items-center gap-1 mt-1">
                            <User className="w-3 h-3" aria-hidden="true" />
                            <span>{c.owner_username || 'Unassigned'}</span>
                          </div>
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                          {c.source_lead_id ? (
                            <button
                              type="button"
                              onClick={() => {
                                window.history.pushState({}, '', `/admin/crm/leads?lead=${encodeURIComponent(c.source_lead_id)}`);
                                onNavigateTab?.('crm:leads');
                              }}
                              className="inline-flex items-center gap-1 text-[11px] text-[#2DD8C9] hover:underline font-mono cursor-pointer"
                            >
                              <span>{c.source_lead_id}</span>
                              <ArrowRight className="w-3 h-3" aria-hidden="true" />
                            </button>
                          ) : (
                            <span className="text-[11px] text-slate-400">Manual</span>
                          )}
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                          <div className="inline-flex items-center gap-1">
                            {waUrl ? (
                              <a href={waUrl} target="_blank" rel="noopener noreferrer" className="p-1.5 rounded-lg text-emerald-300 hover:bg-emerald-500/15" title="Open WhatsApp">
                                <MessageCircle className="w-3.5 h-3.5" aria-hidden="true" />
                              </a>
                            ) : null}
                            <button type="button" onClick={() => openClientDetail(c.id)} className="p-1.5 rounded-lg text-slate-300 hover:text-[#2DD8C9] hover:bg-white/10 cursor-pointer" aria-label={`Open client ${decodeDisplayText(c.company_name || c.contact_name)}`}>
                              <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {!listState.loading && listState.count > 0 ? (
            <div className="px-4 py-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-300">
              <span>Page <strong className="text-white">{listState.page}</strong> of <strong className="text-white">{listState.totalPages}</strong> ({listState.count} clients)</span>
              <div className="flex items-center gap-2">
                <button type="button" disabled={listState.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer">
                  <ChevronLeft className="w-3.5 h-3.5" /><span>Prev</span>
                </button>
                <button type="button" disabled={listState.page >= listState.totalPages} onClick={() => setPage((p) => Math.min(listState.totalPages, p + 1))} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer">
                  <span>Next</span><ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ) : null}
        </div>
      </>
    );
  };

  return (
    <CRMLayout
      title="Clients"
      subtitle="Manage client accounts, conversion history, linked communications, and strictly protected internal private notes."
      breadcrumbs={breadcrumbs}
      roleLabel={crmProfile?.role_label || null}
      actions={actions}
      onNavigateTab={onNavigateTab}
    >
      {renderContent()}

      {/* Client Detail Drawer */}
      {selectedId ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm" onClick={closeDetail}>
          <div role="dialog" aria-modal="true" aria-label="CRM Client detail" className="w-full max-w-2xl h-full bg-[#0A1E2B] border-l border-white/15 shadow-2xl overflow-y-auto p-5 sm:p-6 space-y-5" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-3 border-b border-white/10 pb-4">
              <div className="min-w-0">
                <div className="text-[11px] font-mono text-[#2DD8C9] uppercase tracking-wider">CRM Client · {selectedId}</div>
                <h2 className="text-lg font-bold text-white mt-0.5 truncate">
                  {detailState.data ? decodeDisplayText(detailState.data.company_name || detailState.data.contact_name) : 'Loading...'}
                </h2>
                {detailState.data ? <p className="text-xs text-slate-300 font-mono mt-0.5">{decodeDisplayText(detailState.data.email)}</p> : null}
              </div>
              <button type="button" onClick={closeDetail} aria-label="Close client detail" className="p-2 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 cursor-pointer">
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            <CRMFeedbackBanner type={detailFeedback?.type} message={detailFeedback?.message} onDismiss={() => setDetailFeedback(null)} />

            {detailState.loading ? (
              <CRMLoadingState label="Loading client profile..." />
            ) : detailState.error ? (
              <CRMErrorState message={detailState.error} onRetry={() => openClientDetail(selectedId)} />
            ) : detailState.data && editDraft ? (
              <div className="space-y-5">
                {/* Editable Profile */}
                <form onSubmit={handleSaveDetail} className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-3 text-xs">
                  <div className="flex items-center justify-between">
                    <h3 className="font-semibold uppercase tracking-wider text-slate-400">Client Profile</h3>
                    {(detailState.data.whatsapp_url || buildSafeWhatsAppUrl(detailState.data.phone, detailState.data.contact_name)) ? (
                      <a href={detailState.data.whatsapp_url || buildSafeWhatsAppUrl(detailState.data.phone, detailState.data.contact_name)} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-emerald-300 hover:underline">
                        <MessageCircle className="w-3 h-3" /><span>WhatsApp</span><ExternalLink className="w-3 h-3" />
                      </a>
                    ) : null}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="text-slate-400 block mb-1">Company Name</label>
                      <input type="text" disabled={!canWrite} value={editDraft.company_name} onChange={(e) => setEditDraft({ ...editDraft, company_name: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Contact Name *</label>
                      <input type="text" required disabled={!canWrite} value={editDraft.contact_name} onChange={(e) => setEditDraft({ ...editDraft, contact_name: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Email *</label>
                      <input type="email" required disabled={!canWrite} value={editDraft.email} onChange={(e) => setEditDraft({ ...editDraft, email: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Phone</label>
                      <input type="text" disabled={!canWrite} value={editDraft.phone} onChange={(e) => setEditDraft({ ...editDraft, phone: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Country</label>
                      <input type="text" disabled={!canWrite} value={editDraft.country} onChange={(e) => setEditDraft({ ...editDraft, country: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Website</label>
                      <input type="url" placeholder="https://..." disabled={!canWrite} value={editDraft.website} onChange={(e) => setEditDraft({ ...editDraft, website: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Status</label>
                      <select disabled={!canWrite} value={editDraft.status} onChange={(e) => setEditDraft({ ...editDraft, status: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]">
                        {STATUS_OPTIONS.map((s) => <option key={s} value={s}>{s}</option>)}
                      </select>
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Relationship Owner</label>
                      <select disabled={!canWrite} value={editDraft.owner} onChange={(e) => setEditDraft({ ...editDraft, owner: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]">
                        <option value="">Unassigned</option>
                        {owners.map((u) => <option key={u.id} value={String(u.id)}>{u.username}</option>)}
                      </select>
                    </div>
                  </div>
                  <div>
                    <label className="text-slate-400 block mb-1">Services (comma-separated)</label>
                    <input type="text" disabled={!canWrite} placeholder="e.g. Web Development, AI Agents" value={editDraft.services_text} onChange={(e) => setEditDraft({ ...editDraft, services_text: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 pt-1">
                    <span>Created: {formatInquiryDate(detailState.data.created_at)} · Updated: {formatInquiryDate(detailState.data.updated_at)}</span>
                    {canWrite ? (
                      <button type="submit" disabled={detailBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50">
                        {detailBusy ? 'Saving...' : 'Save Profile'}
                      </button>
                    ) : (
                      <span>Read-only access</span>
                    )}
                  </div>
                </form>

                {/* Conversion History */}
                {detailState.data.conversion_history ? (
                  <section aria-label="Conversion history" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2 text-xs">
                    <h3 className="font-semibold uppercase tracking-wider text-slate-400">Lead-to-Client Conversion History</h3>
                    <div className="flex flex-wrap items-center gap-2 text-slate-200">
                      <button
                        type="button"
                        onClick={() => {
                          const lid = detailState.data.conversion_history.lead_id;
                          closeDetail();
                          window.history.pushState({}, '', `/admin/crm/leads?lead=${encodeURIComponent(lid)}`);
                          onNavigateTab?.('crm:leads');
                        }}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded bg-[#2DD8C9]/15 border border-[#2DD8C9]/35 text-[#2DD8C9] font-mono cursor-pointer"
                      >
                        <span>Lead: {detailState.data.conversion_history.lead_id}</span>
                        <ArrowRight className="w-3 h-3" />
                      </button>
                      {detailState.data.conversion_history.inquiry_id ? (
                        <button
                          type="button"
                          onClick={() => {
                            const iid = detailState.data.conversion_history.inquiry_id;
                            closeDetail();
                            window.history.pushState({}, '', `/admin/messages?inquiry=${encodeURIComponent(iid)}`);
                            onNavigateTab?.('inquiries');
                          }}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded bg-white/10 border border-white/15 text-white font-mono cursor-pointer"
                        >
                          <span>Inquiry: {detailState.data.conversion_history.inquiry_id}</span>
                          <ArrowRight className="w-3 h-3" />
                        </button>
                      ) : null}
                    </div>
                    <p className="text-[11px] text-slate-400 font-mono">
                      Converted by {detailState.data.conversion_history.lead_converted_by || '—'} · {formatInquiryDate(detailState.data.conversion_history.lead_converted_at)}
                    </p>
                  </section>
                ) : null}

                {/* Real Email History (no fake entries) */}
                <section aria-label="Client email history" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2 text-xs">
                  <div className="flex items-center gap-2">
                    <Mail className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
                    <h3 className="font-semibold uppercase tracking-wider text-slate-400">
                      Email History ({(detailState.data.email_history || []).length})
                    </h3>
                  </div>
                  {(detailState.data.email_history || []).length === 0 ? (
                    <p className="text-slate-400">No linked inquiry replies recorded yet.</p>
                  ) : (
                    <ul className="space-y-2">
                      {detailState.data.email_history.map((rep) => (
                        <li key={rep.id} className="rounded-lg border border-white/10 bg-[#0A1E2B]/80 p-3 space-y-0.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-white">{rep.subject}</span>
                            <span className="text-[10px] font-mono text-slate-400">{rep.status}</span>
                          </div>
                          <p className="text-slate-200 whitespace-pre-wrap">{rep.body}</p>
                          <div className="text-[10px] text-slate-400 font-mono">By {rep.sent_by} · {formatInquiryDate(rep.created_at)}</div>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                {/* Honest Future Module Links (zero fake records) */}
                <section aria-label="Linked CRM modules" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2 text-xs">
                  <div className="flex items-center gap-2">
                    <Link2 className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
                    <h3 className="font-semibold uppercase tracking-wider text-slate-400">Linked Modules</h3>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <div className="rounded-lg border border-white/10 bg-[#0A1E2B]/60 p-2.5 sm:col-span-2 space-y-1.5">
                      <div className="font-semibold text-white">Deals ({detailState.data.linked_modules?.deals?.items?.length || 0})</div>
                      {(detailState.data.linked_modules?.deals?.items || []).length === 0 ? (
                        <div className="text-[10px] text-slate-400">No linked deals yet.</div>
                      ) : (
                        <ul className="space-y-1">
                          {detailState.data.linked_modules.deals.items.map((d) => (
                            <li key={d.id} className="flex items-center justify-between gap-2 text-[11px]">
                              <span className="text-slate-200 truncate">{decodeDisplayText(d.title)} · {d.currency} {Number(d.estimated_value).toLocaleString()} ({d.stage})</span>
                              <button type="button" onClick={() => { closeDetail(); window.history.pushState({}, '', `/admin/crm/pipeline?deal=${encodeURIComponent(d.id)}`); onNavigateTab?.('crm:pipeline'); }} className="text-[#2DD8C9] hover:underline shrink-0 cursor-pointer">Open</button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    <div className="rounded-lg border border-white/10 bg-[#0A1E2B]/60 p-2.5 sm:col-span-2 space-y-1.5">
                      <div className="font-semibold text-white">Projects ({detailState.data.linked_modules?.projects?.items?.length || 0})</div>
                      {(detailState.data.linked_modules?.projects?.items || []).length === 0 ? (
                        <div className="text-[10px] text-slate-400">No linked projects yet.</div>
                      ) : (
                        <ul className="space-y-1">
                          {detailState.data.linked_modules.projects.items.map((p) => (
                            <li key={p.id} className="flex items-center justify-between gap-2 text-[11px]">
                              <span className="text-slate-200 truncate">{decodeDisplayText(p.name)} · {p.status} ({p.progress}%)</span>
                              <button type="button" onClick={() => { closeDetail(); onNavigateTab?.('crm:projects'); }} className="text-[#2DD8C9] hover:underline shrink-0 cursor-pointer">Open</button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    {detailState.data.linked_modules?.invoices?.ready && !detailState.data.linked_modules?.invoices?.restricted ? (
                      <div className="rounded-lg border border-white/10 bg-[#0A1E2B]/60 p-2.5 sm:col-span-2 space-y-1.5">
                        <div className="font-semibold text-white">Invoices ({detailState.data.linked_modules.invoices.items?.length || 0})</div>
                        {(detailState.data.linked_modules.invoices.items || []).length === 0 ? (
                          <div className="text-[10px] text-slate-400">No linked invoices yet.</div>
                        ) : (
                          <ul className="space-y-1">
                            {detailState.data.linked_modules.invoices.items.map((inv) => (
                              <li key={inv.id} className="flex items-center justify-between gap-2 text-[11px]">
                                <span className="text-slate-200 truncate font-mono">{inv.invoice_number} · {inv.currency} {Number(inv.balance).toLocaleString()} due ({inv.status})</span>
                                <button type="button" onClick={() => { closeDetail(); onNavigateTab?.('crm:invoices'); }} className="text-[#2DD8C9] hover:underline shrink-0 cursor-pointer">Open</button>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    ) : null}
                    <div className="rounded-lg border border-dashed border-white/15 p-2.5">
                      <div className="font-semibold text-slate-200">Consultations</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">Module not built yet — no placeholder records.</div>
                    </div>
                  </div>
                </section>

                {/* Strictly Protected Private Internal Notes */}
                <CRMPrivateNotesPanel targetType="client" targetId={detailState.data.id} />
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Manual New Client Modal */}
      {isCreateOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setIsCreateOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Create new client" className="w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 shadow-2xl space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="text-base font-bold text-white">Create CRM Client</h2>
              <button type="button" onClick={() => setIsCreateOpen(false)} aria-label="Close new client dialog" className="p-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>

            {createError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-100">{createError}</div> : null}

            {duplicateConflict ? (
              <div role="alert" className="rounded-xl border border-amber-400/40 bg-amber-950/40 p-3.5 text-xs space-y-2.5">
                <div className="flex items-start gap-2 text-amber-100">
                  <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
                  <div>
                    <p className="font-semibold text-white">{duplicateConflict.match_type === 'exact' ? 'Duplicate Client Blocked' : 'Possible Duplicate Client'}</p>
                    <p className="text-amber-200/90 mt-0.5">{duplicateConflict.detail}</p>
                  </div>
                </div>
                <ul className="space-y-1.5">
                  {(duplicateConflict.matches || []).map((m) => (
                    <li key={m.id} className="flex items-center justify-between gap-2 rounded-lg bg-[#031019]/70 border border-white/10 px-2.5 py-1.5">
                      <span className="truncate text-white">{decodeDisplayText(m.company_name || m.contact_name)} ({m.status})</span>
                      <button type="button" onClick={() => { setIsCreateOpen(false); setDuplicateConflict(null); openClientDetail(m.id); }} className="text-[#2DD8C9] hover:underline shrink-0 cursor-pointer">Open Existing</button>
                    </li>
                  ))}
                </ul>
                {duplicateConflict.requires_confirmation ? (
                  <div className="flex justify-end gap-2">
                    <button type="button" onClick={() => setDuplicateConflict(null)} className="px-3 py-1.5 rounded-lg bg-white/10 text-white cursor-pointer">Cancel</button>
                    <button type="button" disabled={createBusy} onClick={() => submitCreateClient(true)} className="px-3 py-1.5 rounded-lg bg-amber-400 text-[#0A1E2B] font-semibold cursor-pointer">Create Separate Client Anyway</button>
                  </div>
                ) : null}
              </div>
            ) : null}

            <form onSubmit={(e) => { e.preventDefault(); submitCreateClient(false); }} className="space-y-3 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="cli-company" className="text-slate-400 block mb-1">Company Name</label>
                  <input id="cli-company" type="text" value={createForm.company_name} onChange={(e) => setCreateForm({ ...createForm, company_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="cli-contact" className="text-slate-400 block mb-1">Contact Name *</label>
                  <input id="cli-contact" type="text" required value={createForm.contact_name} onChange={(e) => setCreateForm({ ...createForm, contact_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="cli-email" className="text-slate-400 block mb-1">Email *</label>
                  <input id="cli-email" type="email" required value={createForm.email} onChange={(e) => setCreateForm({ ...createForm, email: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="cli-phone" className="text-slate-400 block mb-1">Phone</label>
                  <input id="cli-phone" type="text" value={createForm.phone} onChange={(e) => setCreateForm({ ...createForm, phone: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="cli-country" className="text-slate-400 block mb-1">Country</label>
                  <input id="cli-country" type="text" value={createForm.country} onChange={(e) => setCreateForm({ ...createForm, country: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="cli-website" className="text-slate-400 block mb-1">Website</label>
                  <input id="cli-website" type="url" placeholder="https://..." value={createForm.website} onChange={(e) => setCreateForm({ ...createForm, website: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="cli-status" className="text-slate-400 block mb-1">Status</label>
                  <select id="cli-status" value={createForm.status} onChange={(e) => setCreateForm({ ...createForm, status: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]">
                    {STATUS_OPTIONS.map((s) => <option key={s} value={s}>{s}</option>)}
                  </select>
                </div>
                <div>
                  <label htmlFor="cli-owner" className="text-slate-400 block mb-1">Relationship Owner</label>
                  <select id="cli-owner" value={createForm.owner} onChange={(e) => setCreateForm({ ...createForm, owner: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]">
                    <option value="">Assign to me</option>
                    {owners.map((u) => <option key={u.id} value={String(u.id)}>{u.username}</option>)}
                  </select>
                </div>
              </div>
              <div>
                <label htmlFor="cli-services" className="text-slate-400 block mb-1">Services (comma-separated)</label>
                <input id="cli-services" type="text" placeholder="e.g. Shopify Development, AI Chatbots" value={createForm.services_text} onChange={(e) => setCreateForm({ ...createForm, services_text: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setIsCreateOpen(false)} className="px-3.5 py-2 rounded-lg text-slate-300 hover:bg-white/10 cursor-pointer">Cancel</button>
                <button type="submit" disabled={createBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50">{createBusy ? 'Creating...' : 'Create Client'}</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </CRMLayout>
  );
}
