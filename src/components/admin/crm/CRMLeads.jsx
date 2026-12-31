import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  ExternalLink,
  Eye,
  Globe,
  History,
  Link2,
  MessageCircle,
  Plus,
  RefreshCw,
  Search,
  User,
  UserPlus,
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

export const LEAD_STAGES = [
  'New',
  'Contacted',
  'Interested',
  'Qualified',
  'Proposal Sent',
  'Won',
  'Lost',
];

const PRIORITY_OPTIONS = ['Low', 'Medium', 'High', 'Urgent'];

const STAGE_BADGE = {
  New: 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35',
  Contacted: 'bg-sky-400/15 text-sky-200 border-sky-400/35',
  Interested: 'bg-indigo-400/15 text-indigo-200 border-indigo-400/35',
  Qualified: 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  'Proposal Sent': 'bg-purple-400/15 text-purple-200 border-purple-400/35',
  Won: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  Lost: 'bg-rose-500/15 text-rose-200 border-rose-500/35',
};

const EMPTY_FORM = {
  name: '',
  email: '',
  phone: '',
  company: '',
  country: '',
  service: '',
  budget: '',
  estimated_budget: '',
  source: 'Manual Entry',
  stage: 'New',
  priority: 'Medium',
  owner: '',
  next_follow_up_date: '',
  notes: '',
};

function formatCurrency(value) {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return '$0';
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 0,
  }).format(num);
}

function getLocalTodayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function isOverdueDate(dateStr, stage) {
  if (!dateStr || stage === 'Won' || stage === 'Lost') return false;
  return dateStr < getLocalTodayIso();
}

export default function CRMLeads({ onNavigateTab, crmProfile, showToast }) {
  const canWrite = Boolean(crmProfile ? crmProfile.can_write : false);

  const [listState, setListState] = useState({
    loading: true,
    error: null,
    status: null,
    results: [],
    count: 0,
    page: 1,
    pageSize: 12,
    totalPages: 1,
    pipeline: {
      stages: LEAD_STAGES.map((s) => ({ stage: s, count: 0, budget_total: '0.00' })),
      total_leads: 0,
      total_estimated_budget: '0.00',
      overdue_follow_ups: 0,
    },
  });

  const [owners, setOwners] = useState([]);
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [stageFilter, setStageFilter] = useState('all');
  const [priorityFilter, setPriorityFilter] = useState('all');
  const [ownerFilter, setOwnerFilter] = useState('all');
  const [followUpFilter, setFollowUpFilter] = useState('all');
  const [sortBy, setSortBy] = useState('-created_at');
  const [page, setPage] = useState(1);

  const [selectedId, setSelectedId] = useState(null);
  const [detailState, setDetailState] = useState({ loading: false, error: null, data: null });
  const [editDraft, setEditDraft] = useState(null);
  const [lostReasonDraft, setLostReasonDraft] = useState('');
  const [detailBusy, setDetailBusy] = useState(false);
  const [detailFeedback, setDetailFeedback] = useState(null);

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(EMPTY_FORM);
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
      const res = await apiClient.getCRMLeadOwners();
      if (!active) return;
      if (res.ok && Array.isArray(res.data)) {
        setOwners(res.data);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const loadLeads = useCallback(async () => {
    const seq = ++listSeqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, status: null }));

    const params = {
      q: debouncedSearch || undefined,
      stage: stageFilter !== 'all' ? stageFilter : undefined,
      priority: priorityFilter !== 'all' ? priorityFilter : undefined,
      owner: ownerFilter !== 'all' ? ownerFilter : undefined,
      follow_up: followUpFilter !== 'all' ? followUpFilter : undefined,
      sort: sortBy,
      page,
      page_size: 12,
    };

    const res = await apiClient.getCRMLeads(params);
    if (seq !== listSeqRef.current) return;

    if (!res.ok) {
      setListState((prev) => ({
        ...prev,
        loading: false,
        error: res.networkError
          ? 'Cannot reach the Django API server. Start the backend and retry.'
          : res.error || 'Failed to load CRM leads.',
        status: res.status || (res.networkError ? 0 : 500),
      }));
      return;
    }

    setListState((prev) => {
      const payload = Array.isArray(res.data)
        ? {
            count: res.data.length,
            page: 1,
            page_size: res.data.length || 12,
            total_pages: 1,
            results: res.data,
            pipeline_summary: prev.pipeline,
          }
        : res.data;

      return {
        loading: false,
        error: null,
        status: 200,
        results: payload.results || [],
        count: payload.count ?? 0,
        page: payload.page ?? page,
        pageSize: payload.page_size ?? 12,
        totalPages: payload.total_pages ?? 1,
        pipeline: payload.pipeline_summary || prev.pipeline,
      };
    });
  }, [debouncedSearch, stageFilter, priorityFilter, ownerFilter, followUpFilter, sortBy, page]);

  useEffect(() => {
    loadLeads();
    return () => {
      listSeqRef.current += 1;
    };
  }, [loadLeads]);

  const hydrateDraft = (lead) => {
    setEditDraft({
      name: decodeDisplayText(lead.name || ''),
      email: decodeDisplayText(lead.email || ''),
      phone: decodeDisplayText(lead.phone || ''),
      company: decodeDisplayText(lead.company || ''),
      country: decodeDisplayText(lead.country || ''),
      service: decodeDisplayText(lead.service || ''),
      budget: decodeDisplayText(lead.budget || ''),
      estimated_budget: lead.estimated_budget !== null && lead.estimated_budget !== undefined ? String(lead.estimated_budget) : '',
      source: decodeDisplayText(lead.source || ''),
      priority: lead.priority || 'Medium',
      owner: lead.owner ? String(lead.owner) : '',
      next_follow_up_date: lead.next_follow_up_date || '',
      linked_deal_ref: decodeDisplayText(lead.linked_deal_ref || ''),
      linked_proposal_ref: decodeDisplayText(lead.linked_proposal_ref || ''),
      notes: decodeDisplayText(lead.notes || ''),
    });
    setLostReasonDraft(decodeDisplayText(lead.lost_reason || ''));
  };

  const openLeadDetail = useCallback(async (id) => {
    if (!id) return;
    setSelectedId(id);
    setEditDraft(null);
    setDetailFeedback(null);
    const seq = ++detailSeqRef.current;
    setDetailState({ loading: true, error: null, data: null });

    const res = await apiClient.getCRMLead(id);
    if (seq !== detailSeqRef.current) return;

    if (!res.ok) {
      setDetailState({
        loading: false,
        error: res.error || 'Could not load lead details.',
        data: null,
      });
      return;
    }

    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const deepId = params.get('lead');
    if (deepId) openLeadDetail(deepId);
  }, [openLeadDetail]);

  const closeDetail = () => {
    detailSeqRef.current += 1;
    setSelectedId(null);
    setDetailState({ loading: false, error: null, data: null });
    setEditDraft(null);
    setDetailFeedback(null);
    const url = new URL(window.location.href);
    if (url.searchParams.has('lead')) {
      url.searchParams.delete('lead');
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

  const resetFilters = () => {
    setSearchInput('');
    setDebouncedSearch('');
    setStageFilter('all');
    setPriorityFilter('all');
    setOwnerFilter('all');
    setFollowUpFilter('all');
    setSortBy('-created_at');
    setPage(1);
  };

  const handleStageChange = async (leadId, newStage, reason = '') => {
    if (!canWrite) return;
    setDetailBusy(true);
    setDetailFeedback(null);
    const res = await apiClient.changeCRMLeadStage(leadId, newStage, reason);
    setDetailBusy(false);

    if (!res.ok) {
      const msg = res.error || 'Could not update lead stage.';
      setDetailFeedback({ type: 'error', message: msg });
      showToast?.(msg, 'error');
      return;
    }

    if (selectedId === leadId) {
      setDetailState({ loading: false, error: null, data: res.data });
      hydrateDraft(res.data);
      setDetailFeedback({ type: 'success', message: `Stage updated to ${newStage}. Recorded in history.` });
    }
    showToast?.(`Lead stage updated to ${newStage}.`, 'success');
    loadLeads();
  };

  const handleSaveDetail = async (e) => {
    e.preventDefault();
    if (!canWrite || !detailState.data || !editDraft || detailBusy) return;

    const cleanName = editDraft.name.trim();
    const cleanEmail = editDraft.email.trim();
    if (cleanName.length < 2) {
      setDetailFeedback({ type: 'error', message: 'Lead name must be at least 2 characters.' });
      return;
    }
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setDetailFeedback({ type: 'error', message: 'Please enter a valid email address.' });
      return;
    }
    let parsedBudget = null;
    if (editDraft.estimated_budget.trim() !== '') {
      const num = Number(editDraft.estimated_budget);
      if (!Number.isFinite(num) || num < 0) {
        setDetailFeedback({ type: 'error', message: 'Estimated budget must be a non-negative number.' });
        return;
      }
      parsedBudget = num.toFixed(2);
    }

    setDetailBusy(true);
    setDetailFeedback(null);
    const res = await apiClient.updateCRMLead(detailState.data.id, {
      name: cleanName,
      email: cleanEmail,
      phone: editDraft.phone.trim(),
      company: editDraft.company.trim(),
      country: editDraft.country.trim(),
      service: editDraft.service.trim(),
      budget: editDraft.budget.trim() || 'Undisclosed',
      estimated_budget: parsedBudget,
      source: editDraft.source.trim() || 'Manual Entry',
      priority: editDraft.priority,
      owner: editDraft.owner ? Number(editDraft.owner) : null,
      next_follow_up_date: editDraft.next_follow_up_date || null,
      linked_deal_ref: editDraft.linked_deal_ref.trim(),
      linked_proposal_ref: editDraft.linked_proposal_ref.trim(),
      notes: editDraft.notes,
    });
    setDetailBusy(false);

    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Failed to save lead changes.' });
      return;
    }

    setDetailState({ loading: false, error: null, data: res.data });
    hydrateDraft(res.data);
    setDetailFeedback({ type: 'success', message: 'Lead saved and activity logged.' });
    showToast?.('Lead updated.', 'success');
    loadLeads();
  };

  const submitCreateLead = async (confirmSeparate = false) => {
    setCreateError('');
    if (!confirmSeparate) setDuplicateConflict(null);
    const cleanName = createForm.name.trim();
    const cleanEmail = createForm.email.trim();
    if (cleanName.length < 2) {
      setCreateError('Full name is required (at least 2 characters).');
      return;
    }
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setCreateError('Please enter a valid email address.');
      return;
    }
    let parsedBudget = null;
    if (createForm.estimated_budget.trim() !== '') {
      const num = Number(createForm.estimated_budget);
      if (!Number.isFinite(num) || num < 0) {
        setCreateError('Estimated budget must be a non-negative number.');
        return;
      }
      parsedBudget = num.toFixed(2);
    }

    setCreateBusy(true);
    const res = await apiClient.createCRMLead({
      name: cleanName,
      email: cleanEmail,
      phone: createForm.phone.trim(),
      company: createForm.company.trim(),
      country: createForm.country.trim(),
      service: createForm.service.trim(),
      budget: createForm.budget.trim() || 'Undisclosed',
      estimated_budget: parsedBudget,
      source: createForm.source.trim() || 'Manual Entry',
      stage: createForm.stage,
      priority: createForm.priority,
      owner: createForm.owner ? Number(createForm.owner) : null,
      next_follow_up_date: createForm.next_follow_up_date || null,
      notes: createForm.notes,
      confirm_create_separate: confirmSeparate,
    });
    setCreateBusy(false);

    if (res.status === 409) {
      setDuplicateConflict(res.data || { detail: res.error, matches: [], match_type: 'exact' });
      return;
    }

    if (!res.ok) {
      setCreateError(res.error || 'Could not create lead.');
      return;
    }

    setDuplicateConflict(null);
    setCreateForm(EMPTY_FORM);
    setIsCreateOpen(false);
    setFeedback({ type: 'success', message: `Lead "${decodeDisplayText(res.data.name)}" created.` });
    showToast?.('Lead created.', 'success');
    loadLeads();
  };

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: 'Leads' },
  ];

  const actions = (
    <>
      <button
        type="button"
        onClick={loadLeads}
        className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] text-xs font-medium cursor-pointer"
      >
        <RefreshCw className={`w-3.5 h-3.5 ${listState.loading ? 'animate-spin' : ''}`} aria-hidden="true" />
        <span>Refresh</span>
      </button>
      {canWrite ? (
        <button
          type="button"
          onClick={() => {
            setCreateError('');
            setDuplicateConflict(null);
            setCreateForm(EMPTY_FORM);
            setIsCreateOpen(true);
          }}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] text-xs font-semibold cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" aria-hidden="true" />
          <span>New Lead</span>
        </button>
      ) : null}
    </>
  );

  const renderContent = () => {
    if (listState.status === 401 || listState.status === 403) {
      return (
        <CRMUnauthorizedState
          statusCode={listState.status}
          message={
            listState.status === 401
              ? 'Please sign in with a Django staff account to access CRM Leads.'
              : 'Your role does not have permission to access CRM Leads.'
          }
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
      );
    }

    const { pipeline } = listState;

    return (
      <>
        <CRMFeedbackBanner
          type={feedback?.type}
          message={feedback?.message}
          onDismiss={() => setFeedback(null)}
        />

        {/* Pipeline Summary Strip */}
        <section aria-label="Lead pipeline summary" className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
            <div>
              Total Pipeline: <span className="font-bold text-white">{pipeline.total_leads}</span> leads ·{' '}
              <span className="font-bold text-[#2DD8C9]">{formatCurrency(pipeline.total_estimated_budget)}</span> estimated
            </div>
            <button
              type="button"
              onClick={() => {
                setStageFilter('all');
                setFollowUpFilter('overdue');
                setPage(1);
              }}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/15 border border-amber-400/35 text-amber-200 hover:bg-amber-500/25 cursor-pointer"
            >
              <Clock className="w-3 h-3" aria-hidden="true" />
              <span>{pipeline.overdue_follow_ups ?? 0} Overdue Follow-Ups</span>
            </button>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
            {(pipeline.stages || []).map((row) => {
              const active = stageFilter === row.stage;
              return (
                <button
                  key={row.stage}
                  type="button"
                  onClick={() => {
                    setStageFilter(active ? 'all' : row.stage);
                    setFollowUpFilter('all');
                    setPage(1);
                  }}
                  className={`text-left rounded-xl border p-3 transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] ${
                    active
                      ? 'border-[#2DD8C9] bg-[#2DD8C9]/10'
                      : 'border-white/10 bg-[#0A1E2B]/85 hover:border-[#2DD8C9]/50'
                  }`}
                >
                  <div className="text-[11px] font-medium text-slate-300 truncate">{row.stage}</div>
                  <div className="text-lg font-bold text-white mt-0.5">{row.count}</div>
                  <div className="text-[10px] text-[#2DD8C9] font-mono">{formatCurrency(row.budget_total)}</div>
                </button>
              );
            })}
          </div>
        </section>

        {/* Search, Filters & Sort */}
        <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-3 space-y-3">
          <div className="relative max-w-md">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search leads"
              placeholder="Search name, email, company, service, inquiry ID..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-xs text-white placeholder-slate-400 focus:outline-none focus:border-[#2DD8C9]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              aria-label="Filter by stage"
              value={stageFilter}
              onChange={(e) => { setStageFilter(e.target.value); setPage(1); }}
              className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
            >
              <option value="all">All Stages</option>
              {LEAD_STAGES.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>

            <select
              aria-label="Filter by priority"
              value={priorityFilter}
              onChange={(e) => { setPriorityFilter(e.target.value); setPage(1); }}
              className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
            >
              <option value="all">All Priorities</option>
              {PRIORITY_OPTIONS.map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>

            <select
              aria-label="Filter by owner"
              value={ownerFilter}
              onChange={(e) => { setOwnerFilter(e.target.value); setPage(1); }}
              className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
            >
              <option value="all">All Owners</option>
              <option value="me">Assigned to Me</option>
              <option value="unassigned">Unassigned</option>
              {owners.map((u) => (
                <option key={u.id} value={String(u.id)}>{u.username}</option>
              ))}
            </select>

            <select
              aria-label="Filter by follow-up"
              value={followUpFilter}
              onChange={(e) => { setFollowUpFilter(e.target.value); setPage(1); }}
              className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
            >
              <option value="all">Any Follow-Up</option>
              <option value="overdue">Overdue</option>
              <option value="today">Due Today</option>
              <option value="upcoming">Upcoming</option>
              <option value="none">No Date Set</option>
            </select>

            <select
              aria-label="Sort leads"
              value={sortBy}
              onChange={(e) => { setSortBy(e.target.value); setPage(1); }}
              className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
            >
              <option value="-created_at">Newest First</option>
              <option value="created_at">Oldest First</option>
              <option value="name">Name (A–Z)</option>
              <option value="-estimated_budget">Highest Budget</option>
              <option value="next_follow_up_date">Follow-Up Date</option>
              <option value="stage">Stage</option>
            </select>

            <button
              type="button"
              onClick={resetFilters}
              className="px-2.5 py-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 cursor-pointer"
            >
              Reset
            </button>
          </div>
        </div>

        {/* Leads Table */}
        <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
          {listState.loading ? (
            <div className="p-6"><CRMLoadingState label="Loading CRM leads..." /></div>
          ) : listState.error ? (
            <div className="p-6"><CRMErrorState message={listState.error} onRetry={loadLeads} /></div>
          ) : listState.results.length === 0 ? (
            <div className="p-10 text-center space-y-2">
              <UserPlus className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" aria-hidden="true" />
              <h3 className="text-sm font-semibold text-white">No CRM leads found</h3>
              <p className="text-xs text-slate-400">
                Create a lead manually or convert a website inquiry from Messages &amp; Inquiries.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs text-slate-200">
                <thead className="bg-[#031019]/70 text-[11px] font-semibold text-slate-400 uppercase tracking-wider border-b border-white/10">
                  <tr>
                    <th className="py-3 px-4">Lead</th>
                    <th className="py-3 px-4">Service &amp; Budget</th>
                    <th className="py-3 px-4">Stage</th>
                    <th className="py-3 px-4">Owner &amp; Follow-Up</th>
                    <th className="py-3 px-4">Source / Inquiry</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {listState.results.map((lead) => {
                    const overdue = isOverdueDate(lead.next_follow_up_date, lead.stage);
                    const waUrl = lead.whatsapp_url || buildSafeWhatsAppUrl(lead.phone, lead.name);
                    return (
                      <tr
                        key={lead.id}
                        onClick={() => openLeadDetail(lead.id)}
                        className="hover:bg-white/[0.04] cursor-pointer transition-colors"
                      >
                        <td className="py-3 px-4 min-w-[200px]">
                          <div className="font-semibold text-white truncate">{decodeDisplayText(lead.name)}</div>
                          <div className="text-[11px] text-slate-400 font-mono truncate">{decodeDisplayText(lead.email)}</div>
                          {lead.company ? (
                            <div className="text-[11px] text-slate-400 flex items-center gap-1 mt-0.5 truncate">
                              <Building2 className="w-3 h-3 shrink-0" aria-hidden="true" />
                              <span>{decodeDisplayText(lead.company)}</span>
                            </div>
                          ) : null}
                        </td>

                        <td className="py-3 px-4 min-w-[160px]">
                          <div className="text-white font-medium">{decodeDisplayText(lead.service || '—')}</div>
                          <div className="text-[11px] text-[#2DD8C9] font-mono mt-0.5">
                            {lead.estimated_budget !== null && lead.estimated_budget !== undefined
                              ? formatCurrency(lead.estimated_budget)
                              : decodeDisplayText(lead.budget || 'Undisclosed')}
                          </div>
                        </td>

                        <td className="py-3 px-4 whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                          {canWrite ? (
                            <select
                              aria-label={`Change stage for ${decodeDisplayText(lead.name)}`}
                              value={lead.stage}
                              onChange={(e) => handleStageChange(lead.id, e.target.value)}
                              className={`rounded-full px-2.5 py-1 text-[10px] font-semibold border bg-[#031019] cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] ${STAGE_BADGE[lead.stage] || STAGE_BADGE.New}`}
                            >
                              {LEAD_STAGES.map((s) => (
                                <option key={s} value={s} className="bg-[#0A1E2B] text-white">{s}</option>
                              ))}
                            </select>
                          ) : (
                            <span className={`inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold border ${STAGE_BADGE[lead.stage] || STAGE_BADGE.New}`}>
                              {lead.stage}
                            </span>
                          )}
                        </td>

                        <td className="py-3 px-4 whitespace-nowrap">
                          <div className="text-slate-200 flex items-center gap-1">
                            <User className="w-3 h-3 text-slate-400" aria-hidden="true" />
                            <span>{lead.owner_username || 'Unassigned'}</span>
                          </div>
                          {lead.next_follow_up_date ? (
                            <div className={`text-[11px] font-mono flex items-center gap-1 mt-0.5 ${overdue ? 'text-amber-300 font-semibold' : 'text-slate-400'}`}>
                              <Calendar className="w-3 h-3" aria-hidden="true" />
                              <span>{lead.next_follow_up_date}{overdue ? ' (Overdue)' : ''}</span>
                            </div>
                          ) : (
                            <div className="text-[11px] text-slate-500 mt-0.5">No follow-up</div>
                          )}
                        </td>

                        <td className="py-3 px-4 whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                          <div className="text-[11px] text-slate-300">{decodeDisplayText(lead.source || '—')}</div>
                          {lead.source_inquiry_id ? (
                            <button
                              type="button"
                              onClick={() => {
                                window.history.pushState({}, '', `/admin/messages?inquiry=${encodeURIComponent(lead.source_inquiry_id)}`);
                                onNavigateTab?.('inquiries');
                              }}
                              className="inline-flex items-center gap-1 text-[11px] text-[#2DD8C9] hover:underline font-mono mt-0.5 cursor-pointer"
                            >
                              <span>{lead.source_inquiry_id}</span>
                              <ArrowRight className="w-3 h-3" aria-hidden="true" />
                            </button>
                          ) : null}
                        </td>

                        <td className="py-3 px-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                          <div className="inline-flex items-center gap-1">
                            {waUrl ? (
                              <a
                                href={waUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="p-1.5 rounded-lg text-emerald-300 hover:bg-emerald-500/15"
                                title="Open WhatsApp chat"
                              >
                                <MessageCircle className="w-3.5 h-3.5" aria-hidden="true" />
                              </a>
                            ) : null}
                            <button
                              type="button"
                              onClick={() => openLeadDetail(lead.id)}
                              className="p-1.5 rounded-lg text-slate-300 hover:text-[#2DD8C9] hover:bg-white/10 cursor-pointer"
                              aria-label={`Open lead ${decodeDisplayText(lead.name)}`}
                            >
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
            <div className="px-4 py-3 border-t border-white/10 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-slate-300">
              <div>
                Page <span className="font-semibold text-white">{listState.page}</span> of{' '}
                <span className="font-semibold text-white">{listState.totalPages}</span> ({listState.count} leads)
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={listState.page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 hover:border-[#2DD8C9] disabled:opacity-40 cursor-pointer"
                >
                  <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Prev</span>
                </button>
                <button
                  type="button"
                  disabled={listState.page >= listState.totalPages}
                  onClick={() => setPage((p) => Math.min(listState.totalPages, p + 1))}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 hover:border-[#2DD8C9] disabled:opacity-40 cursor-pointer"
                >
                  <span>Next</span>
                  <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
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
      title="Leads"
      subtitle="Manage inbound converted inquiries and manual CRM leads through all 7 pipeline stages with full audit history."
      breadcrumbs={breadcrumbs}
      roleLabel={crmProfile?.role_label || null}
      actions={actions}
      onNavigateTab={onNavigateTab}
    >
      {renderContent()}

      {/* Lead Detail Drawer */}
      {selectedId ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm" onClick={closeDetail}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label="CRM Lead detail"
            className="w-full max-w-2xl h-full bg-[#0A1E2B] border-l border-white/15 shadow-2xl overflow-y-auto p-5 sm:p-6 space-y-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-white/10 pb-4">
              <div className="min-w-0">
                <div className="text-[11px] font-mono text-[#2DD8C9] uppercase tracking-wider">
                  CRM Lead · {selectedId}
                </div>
                <h2 className="text-lg font-bold text-white mt-0.5 truncate">
                  {detailState.data ? decodeDisplayText(detailState.data.name) : 'Loading...'}
                </h2>
                {detailState.data ? (
                  <div className="flex flex-wrap items-center gap-2 mt-1 text-xs text-slate-300">
                    <span className="font-mono">{decodeDisplayText(detailState.data.email)}</span>
                    {detailState.data.source_inquiry_id ? (
                      <button
                        type="button"
                        onClick={() => {
                          const targetId = detailState.data.source_inquiry_id;
                          closeDetail();
                          window.history.pushState({}, '', `/admin/messages?inquiry=${encodeURIComponent(targetId)}`);
                          onNavigateTab?.('inquiries');
                        }}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#2DD8C9]/15 border border-[#2DD8C9]/35 text-[#2DD8C9] text-[11px] font-mono cursor-pointer"
                      >
                        <span>Original Inquiry: {detailState.data.source_inquiry_id}</span>
                        <ArrowRight className="w-3 h-3" aria-hidden="true" />
                      </button>
                    ) : null}
                  </div>
                ) : null}
              </div>
              <button
                type="button"
                onClick={closeDetail}
                aria-label="Close lead detail"
                className="p-2 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 cursor-pointer"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            <CRMFeedbackBanner
              type={detailFeedback?.type}
              message={detailFeedback?.message}
              onDismiss={() => setDetailFeedback(null)}
            />

            {detailState.loading ? (
              <CRMLoadingState label="Loading lead details..." />
            ) : detailState.error ? (
              <CRMErrorState message={detailState.error} onRetry={() => openLeadDetail(selectedId)} />
            ) : detailState.data && editDraft ? (
              <div className="space-y-5">
                {/* 7-Stage Progression Interface */}
                <section aria-label="Lead stage progression" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Pipeline Stage</h3>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${STAGE_BADGE[detailState.data.stage] || STAGE_BADGE.New}`}>
                      Current: {detailState.data.stage}
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {LEAD_STAGES.map((st) => {
                      const active = detailState.data.stage === st;
                      return (
                        <button
                          key={st}
                          type="button"
                          disabled={!canWrite || detailBusy}
                          onClick={() => handleStageChange(detailState.data.id, st, st === 'Lost' ? lostReasonDraft : '')}
                          className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border transition-colors cursor-pointer disabled:opacity-60 ${
                            active
                              ? 'bg-[#2DD8C9] text-[#0A1E2B] border-[#2DD8C9]'
                              : 'bg-white/5 text-slate-200 border-white/10 hover:border-[#2DD8C9]/60'
                          }`}
                        >
                          {st}
                        </button>
                      );
                    })}
                  </div>
                  {detailState.data.stage === 'Won' ? (
                    <div className="pt-2 border-t border-white/10 flex flex-wrap items-center justify-between gap-2">
                      {detailState.data.converted_client_id ? (
                        <button
                          type="button"
                          onClick={() => {
                            const cid = detailState.data.converted_client_id;
                            closeDetail();
                            window.history.pushState({}, '', `/admin/crm/clients?client=${encodeURIComponent(cid)}`);
                            onNavigateTab?.('crm:clients');
                          }}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 border border-emerald-400/40 text-emerald-200 hover:bg-emerald-500/30 text-xs font-semibold cursor-pointer"
                        >
                          <span>View Client ({detailState.data.converted_client_id})</span>
                          <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                      ) : canWrite ? (
                        <button
                          type="button"
                          disabled={detailBusy}
                          onClick={async () => {
                            setDetailBusy(true);
                            setDetailFeedback(null);
                            const res = await apiClient.convertLeadToClient(detailState.data.id);
                            setDetailBusy(false);
                            if (!res.ok) {
                              setDetailFeedback({ type: 'error', message: res.error || 'Could not convert lead to client.' });
                              return;
                            }
                            if (res.data?.lead) {
                              setDetailState({ loading: false, error: null, data: res.data.lead });
                              hydrateDraft(res.data.lead);
                            }
                            const msg = res.data?.duplicate
                              ? 'Already converted — linked to the existing client.'
                              : `Converted to Client (${res.data?.client?.id || ''}).`;
                            setDetailFeedback({ type: res.data?.duplicate ? 'info' : 'success', message: msg });
                            showToast?.(msg, res.data?.duplicate ? 'info' : 'success');
                            loadLeads();
                          }}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 text-[#031422] hover:bg-emerald-400 text-xs font-semibold cursor-pointer disabled:opacity-50"
                        >
                          <span>Convert Won Lead to Client</span>
                          <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                  {detailState.data.stage === 'Lost' ? (
                    <div className="flex items-center gap-2 pt-1">
                      <input
                        type="text"
                        disabled={!canWrite}
                        placeholder="Optional lost reason..."
                        value={lostReasonDraft}
                        onChange={(e) => setLostReasonDraft(e.target.value)}
                        className="flex-1 rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-1.5 text-xs text-white focus:outline-none focus:border-[#2DD8C9]"
                      />
                      {canWrite ? (
                        <button
                          type="button"
                          disabled={detailBusy}
                          onClick={() => handleStageChange(detailState.data.id, 'Lost', lostReasonDraft)}
                          className="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-xs text-white cursor-pointer"
                        >
                          Save Reason
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                </section>

                {/* Editable Lead Details Form */}
                <form onSubmit={handleSaveDetail} className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-3 text-xs">
                  <div className="flex items-center justify-between">
                    <h3 className="font-semibold uppercase tracking-wider text-slate-400">Lead Details</h3>
                    {(detailState.data.whatsapp_url || buildSafeWhatsAppUrl(detailState.data.phone, detailState.data.name)) ? (
                      <a
                        href={detailState.data.whatsapp_url || buildSafeWhatsAppUrl(detailState.data.phone, detailState.data.name)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-emerald-300 hover:underline"
                      >
                        <MessageCircle className="w-3 h-3" aria-hidden="true" />
                        <span>WhatsApp</span>
                        <ExternalLink className="w-3 h-3" aria-hidden="true" />
                      </a>
                    ) : null}
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="text-slate-400 block mb-1">Full Name *</label>
                      <input type="text" required disabled={!canWrite} value={editDraft.name} onChange={(e) => setEditDraft({ ...editDraft, name: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Email *</label>
                      <input type="email" required disabled={!canWrite} value={editDraft.email} onChange={(e) => setEditDraft({ ...editDraft, email: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Company</label>
                      <input type="text" disabled={!canWrite} value={editDraft.company} onChange={(e) => setEditDraft({ ...editDraft, company: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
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
                      <label className="text-slate-400 block mb-1">Service Interest</label>
                      <input type="text" disabled={!canWrite} value={editDraft.service} onChange={(e) => setEditDraft({ ...editDraft, service: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Estimated Budget (USD)</label>
                      <input type="number" min="0" step="0.01" disabled={!canWrite} value={editDraft.estimated_budget} onChange={(e) => setEditDraft({ ...editDraft, estimated_budget: e.target.value })} placeholder="e.g. 5000" className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Budget Label</label>
                      <input type="text" disabled={!canWrite} value={editDraft.budget} onChange={(e) => setEditDraft({ ...editDraft, budget: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Owner</label>
                      <select disabled={!canWrite} value={editDraft.owner} onChange={(e) => setEditDraft({ ...editDraft, owner: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]">
                        <option value="">Unassigned</option>
                        {owners.map((u) => (
                          <option key={u.id} value={String(u.id)}>{u.username}</option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Next Follow-Up Date</label>
                      <input type="date" disabled={!canWrite} value={editDraft.next_follow_up_date} onChange={(e) => setEditDraft({ ...editDraft, next_follow_up_date: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Priority</label>
                      <select disabled={!canWrite} value={editDraft.priority} onChange={(e) => setEditDraft({ ...editDraft, priority: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]">
                        {PRIORITY_OPTIONS.map((p) => (
                          <option key={p} value={p}>{p}</option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="text-slate-400 block mb-1">Source</label>
                      <input type="text" disabled={!canWrite} value={editDraft.source} onChange={(e) => setEditDraft({ ...editDraft, source: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                    </div>
                  </div>

                  {/* Future Deal / Proposal Linking Placeholders */}
                  <div className="pt-2 border-t border-white/10 space-y-2">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                      <Link2 className="w-3.5 h-3.5 text-[#2DD8C9]" aria-hidden="true" />
                      <span>Linked References (Future Modules)</span>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-slate-400 block mb-1">Linked Deal Ref</label>
                        <input type="text" disabled={!canWrite} placeholder="e.g. deal-101 (optional)" value={editDraft.linked_deal_ref} onChange={(e) => setEditDraft({ ...editDraft, linked_deal_ref: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                      </div>
                      <div>
                        <label className="text-slate-400 block mb-1">Linked Proposal Ref</label>
                        <input type="text" disabled={!canWrite} placeholder="e.g. prop-202 (optional)" value={editDraft.linked_proposal_ref} onChange={(e) => setEditDraft({ ...editDraft, linked_proposal_ref: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9]" />
                      </div>
                    </div>
                  </div>

                  <div>
                    <label className="text-slate-400 block mb-1">Notes</label>
                    <textarea rows={3} disabled={!canWrite} value={editDraft.notes} onChange={(e) => setEditDraft({ ...editDraft, notes: e.target.value })} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white disabled:opacity-60 focus:outline-none focus:border-[#2DD8C9] resize-none" />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 pt-1">
                    <span>Created: {formatInquiryDate(detailState.data.created_at)} · Updated: {formatInquiryDate(detailState.data.updated_at)}</span>
                    {canWrite ? (
                      <button type="submit" disabled={detailBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] text-xs font-semibold cursor-pointer disabled:opacity-50">
                        {detailBusy ? 'Saving...' : 'Save Changes'}
                      </button>
                    ) : (
                      <span className="text-slate-400">Read-only access</span>
                    )}
                  </div>
                </form>

                {/* Strictly Protected Private Internal Notes */}
                <CRMPrivateNotesPanel targetType="lead" targetId={detailState.data.id} />

                {/* Activity History Timeline */}
                <section aria-label="Lead activity history" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-3 text-xs">
                  <div className="flex items-center gap-2">
                    <History className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
                    <h3 className="font-semibold uppercase tracking-wider text-slate-400">
                      Activity History ({(detailState.data.activities || []).length})
                    </h3>
                  </div>
                  {(detailState.data.activities || []).length === 0 ? (
                    <p className="text-slate-400">No activity recorded yet.</p>
                  ) : (
                    <ul className="space-y-2">
                      {detailState.data.activities.map((act) => (
                        <li key={act.id} className="rounded-lg border border-white/10 bg-[#0A1E2B]/80 p-3 space-y-0.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-white">{act.action}</span>
                            <span className="text-[10px] text-slate-400 font-mono">{act.actor}</span>
                          </div>
                          <p className="text-slate-200">{decodeDisplayText(act.summary)}</p>
                          <div className="text-[10px] text-slate-400 font-mono">{formatInquiryDate(act.created_at)}</div>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Manual New Lead Modal */}
      {isCreateOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setIsCreateOpen(false)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Create new lead"
            className="w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 shadow-2xl space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="text-base font-bold text-white">Create CRM Lead</h2>
              <button type="button" onClick={() => setIsCreateOpen(false)} aria-label="Close new lead dialog" className="p-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 cursor-pointer">
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            {createError ? (
              <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-100">
                {createError}
              </div>
            ) : null}

            {duplicateConflict ? (
              <div role="alert" className="rounded-xl border border-amber-400/40 bg-amber-950/40 p-3.5 text-xs space-y-2.5">
                <div className="flex items-start gap-2 text-amber-100">
                  <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
                  <div>
                    <p className="font-semibold text-white">
                      {duplicateConflict.match_type === 'exact' ? 'Duplicate Lead Blocked' : 'Possible Duplicate Lead Detected'}
                    </p>
                    <p className="text-amber-200/90 mt-0.5">{duplicateConflict.detail}</p>
                  </div>
                </div>
                <ul className="space-y-1.5">
                  {(duplicateConflict.matches || []).map((m) => (
                    <li key={m.id} className="flex items-center justify-between gap-2 rounded-lg bg-[#031019]/70 border border-white/10 px-2.5 py-1.5">
                      <span className="truncate text-white">
                        {decodeDisplayText(m.name)} · {decodeDisplayText(m.company || 'No company')} ({m.stage})
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setIsCreateOpen(false);
                          setDuplicateConflict(null);
                          openLeadDetail(m.id);
                        }}
                        className="text-[#2DD8C9] hover:underline shrink-0 cursor-pointer"
                      >
                        Open Existing
                      </button>
                    </li>
                  ))}
                </ul>
                {duplicateConflict.requires_confirmation ? (
                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => setDuplicateConflict(null)}
                      className="px-3 py-1.5 rounded-lg bg-white/10 text-white cursor-pointer"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={createBusy}
                      onClick={() => submitCreateLead(true)}
                      className="px-3 py-1.5 rounded-lg bg-amber-400 text-[#0A1E2B] font-semibold cursor-pointer"
                    >
                      Create Separate Lead Anyway
                    </button>
                  </div>
                ) : null}
              </div>
            ) : null}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                submitCreateLead(false);
              }}
              className="space-y-3 text-xs"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="lead-name" className="text-slate-400 block mb-1">Full Name *</label>
                  <input id="lead-name" type="text" required value={createForm.name} onChange={(e) => setCreateForm({ ...createForm, name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="lead-email" className="text-slate-400 block mb-1">Email *</label>
                  <input id="lead-email" type="email" required value={createForm.email} onChange={(e) => setCreateForm({ ...createForm, email: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="lead-company" className="text-slate-400 block mb-1">Company</label>
                  <input id="lead-company" type="text" value={createForm.company} onChange={(e) => setCreateForm({ ...createForm, company: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="lead-phone" className="text-slate-400 block mb-1">Phone</label>
                  <input id="lead-phone" type="text" value={createForm.phone} onChange={(e) => setCreateForm({ ...createForm, phone: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="lead-country" className="text-slate-400 block mb-1">Country</label>
                  <input id="lead-country" type="text" value={createForm.country} onChange={(e) => setCreateForm({ ...createForm, country: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="lead-service" className="text-slate-400 block mb-1">Service Interest</label>
                  <input id="lead-service" type="text" value={createForm.service} onChange={(e) => setCreateForm({ ...createForm, service: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="lead-budget" className="text-slate-400 block mb-1">Estimated Budget (USD)</label>
                  <input id="lead-budget" type="number" min="0" step="0.01" value={createForm.estimated_budget} onChange={(e) => setCreateForm({ ...createForm, estimated_budget: e.target.value })} placeholder="e.g. 5000" className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="lead-source" className="text-slate-400 block mb-1">Source</label>
                  <input id="lead-source" type="text" value={createForm.source} onChange={(e) => setCreateForm({ ...createForm, source: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="lead-stage" className="text-slate-400 block mb-1">Stage</label>
                  <select id="lead-stage" value={createForm.stage} onChange={(e) => setCreateForm({ ...createForm, stage: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]">
                    {LEAD_STAGES.map((s) => (
                      <option key={s} value={s}>{s}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="lead-followup" className="text-slate-400 block mb-1">Next Follow-Up Date</label>
                  <input id="lead-followup" type="date" value={createForm.next_follow_up_date} onChange={(e) => setCreateForm({ ...createForm, next_follow_up_date: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]" />
                </div>
                <div>
                  <label htmlFor="lead-priority" className="text-slate-400 block mb-1">Priority</label>
                  <select id="lead-priority" value={createForm.priority} onChange={(e) => setCreateForm({ ...createForm, priority: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]">
                    {PRIORITY_OPTIONS.map((p) => (
                      <option key={p} value={p}>{p}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="lead-owner" className="text-slate-400 block mb-1">Owner</label>
                  <select id="lead-owner" value={createForm.owner} onChange={(e) => setCreateForm({ ...createForm, owner: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]">
                    <option value="">Assign to me</option>
                    {owners.map((u) => (
                      <option key={u.id} value={String(u.id)}>{u.username}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label htmlFor="lead-notes" className="text-slate-400 block mb-1">Notes</label>
                <textarea id="lead-notes" rows={3} value={createForm.notes} onChange={(e) => setCreateForm({ ...createForm, notes: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9] resize-none" />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setIsCreateOpen(false)} className="px-3.5 py-2 rounded-lg text-slate-300 hover:bg-white/10 cursor-pointer">
                  Cancel
                </button>
                <button type="submit" disabled={createBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] font-semibold cursor-pointer disabled:opacity-50">
                  {createBusy ? 'Creating...' : 'Create Lead'}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </CRMLayout>
  );
}
