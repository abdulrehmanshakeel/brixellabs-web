import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Archive,
  ArchiveRestore,
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  Eye,
  Mail,
  MailOpen,
  MessageCircle,
  MessageSquare,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  Trash2,
  UserPlus,
  X,
  AlertTriangle,
  Globe,
  Building2,
  Clock,
  Tag,
} from 'lucide-react';
import { apiClient } from '../../api/client';
import { ConfirmationModal } from '../common/ConfirmationModal';
import { CRMErrorState, CRMFeedbackBanner, CRMLoadingState, CRMUnauthorizedState } from './crm/CRMStates';
import { buildSafeWhatsAppUrl, decodeDisplayText, formatInquiryDate } from '../../utils/inquiryUtils';

const STATUS_OPTIONS = ['New', 'In Review', 'Contacted', 'Closed / Won', 'Archived'];
const PRIORITY_OPTIONS = ['Low', 'Medium', 'High', 'Urgent'];

const STATUS_BADGE = {
  New: 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35',
  'In Review': 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  Contacted: 'bg-sky-400/15 text-sky-200 border-sky-400/35',
  'Closed / Won': 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  Archived: 'bg-white/5 text-slate-300 border-white/15',
};

const PRIORITY_BADGE = {
  Urgent: 'bg-rose-500/15 text-rose-200 border-rose-500/35',
  High: 'bg-amber-500/15 text-amber-200 border-amber-500/35',
  Medium: 'bg-white/5 text-slate-200 border-white/15',
  Low: 'bg-white/5 text-slate-400 border-white/10',
};

export default function AdminInquiries({ crmProfile, onNavigateTab, onSummaryChange, showToast }) {
  const canWrite = Boolean(crmProfile ? crmProfile.can_write : false);
  const isAdmin = Boolean(crmProfile?.role === 'admin');

  const [listState, setListState] = useState({
    loading: true,
    error: null,
    status: null,
    results: [],
    count: 0,
    page: 1,
    pageSize: 10,
    totalPages: 1,
    summary: { total: 0, unread: 0, new: 0, archived: 0, converted: 0, deleted: 0 },
  });

  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [readFilter, setReadFilter] = useState('all');
  const [priorityFilter, setPriorityFilter] = useState('all');
  const [convertedFilter, setConvertedFilter] = useState('all');
  const [deletedView, setDeletedView] = useState('false'); // 'false' | 'true' (admin trash)
  const [sortBy, setSortBy] = useState('-created_at');
  const [page, setPage] = useState(1);
  const [pageSize] = useState(10);

  const [emailStatus, setEmailStatus] = useState({
    loading: true,
    configured: false,
    provider: null,
    sender: '',
    reason: 'Checking email integration status...',
  });

  const [selectedId, setSelectedId] = useState(null);
  const [detailState, setDetailState] = useState({
    loading: false,
    error: null,
    data: null,
  });

  const [notesDraft, setNotesDraft] = useState('');
  const [replySubject, setReplySubject] = useState('');
  const [replyBody, setReplyBody] = useState('');
  const [actionBusy, setActionBusy] = useState(false);
  const [replyBusy, setReplyBusy] = useState(false);
  const [convertBusy, setConvertBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [detailFeedback, setDetailFeedback] = useState(null);
  const [leadToDelete, setLeadToDelete] = useState(null);

  const listSeqRef = useRef(0);
  const detailSeqRef = useRef(0);

  // Debounce search query (skip redundant reset when value already matches)
  useEffect(() => {
    const trimmed = searchInput.trim();
    if (trimmed === debouncedSearch) return undefined;
    const timer = setTimeout(() => {
      setDebouncedSearch(trimmed);
      setPage(1);
    }, 250);
    return () => clearTimeout(timer);
  }, [searchInput, debouncedSearch]);

  // Fetch honest email integration status once
  useEffect(() => {
    let active = true;
    (async () => {
      const res = await apiClient.getInquiryEmailStatus();
      if (!active) return;
      if (res.ok && res.data) {
        setEmailStatus({ loading: false, ...res.data });
      } else {
        setEmailStatus({
          loading: false,
          configured: false,
          provider: null,
          sender: '',
          reason: 'Unable to verify outbound email integration status.',
        });
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const loadList = useCallback(async () => {
    const seq = ++listSeqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, status: null }));

    const params = {
      q: debouncedSearch || undefined,
      status: statusFilter !== 'all' ? statusFilter : undefined,
      read: readFilter !== 'all' ? readFilter : undefined,
      priority: priorityFilter !== 'all' ? priorityFilter : undefined,
      converted: convertedFilter !== 'all' ? convertedFilter : undefined,
      deleted: isAdmin ? deletedView : 'false',
      sort: sortBy,
      page,
      page_size: pageSize,
    };

    const res = await apiClient.getInquiries(params);
    if (seq !== listSeqRef.current) return;

    if (!res.ok) {
      setListState((prev) => ({
        ...prev,
        loading: false,
        error: res.networkError
          ? 'Cannot reach the Django API server. Start the backend and retry.'
          : res.error || 'Failed to load inquiries.',
        status: res.status || (res.networkError ? 0 : 500),
      }));
      return;
    }

    const payload = Array.isArray(res.data)
      ? {
          count: res.data.length,
          page: 1,
          page_size: res.data.length || pageSize,
          total_pages: 1,
          results: res.data,
          summary: {
            total: res.data.length,
            unread: res.data.filter((r) => !r.is_read).length,
            new: res.data.filter((r) => r.status === 'New').length,
            archived: res.data.filter((r) => r.status === 'Archived').length,
            converted: res.data.filter((r) => r.is_converted).length,
            deleted: 0,
          },
        }
      : res.data;

    setListState({
      loading: false,
      error: null,
      status: 200,
      results: payload.results || [],
      count: payload.count ?? 0,
      page: payload.page ?? page,
      pageSize: payload.page_size ?? pageSize,
      totalPages: payload.total_pages ?? 1,
      summary: payload.summary || { total: 0, unread: 0, new: 0, archived: 0, converted: 0, deleted: 0 },
    });

    if (payload.summary) {
      onSummaryChange?.(payload.summary);
    }
  }, [debouncedSearch, statusFilter, readFilter, priorityFilter, convertedFilter, deletedView, isAdmin, sortBy, page, pageSize, onSummaryChange]);

  useEffect(() => {
    loadList();
    return () => {
      listSeqRef.current += 1;
    };
  }, [loadList]);

  const openInquiryDetail = useCallback(async (id) => {
    if (!id) return;
    setSelectedId(id);
    setDetailFeedback(null);
    const seq = ++detailSeqRef.current;
    setDetailState({ loading: true, error: null, data: null });

    const res = await apiClient.getInquiry(id);
    if (seq !== detailSeqRef.current) return;

    if (!res.ok) {
      setDetailState({
        loading: false,
        error: res.error || 'Could not load inquiry details.',
        data: null,
      });
      return;
    }

    setDetailState({ loading: false, error: null, data: res.data });
    setNotesDraft(decodeDisplayText(res.data.notes || ''));
    setReplySubject(`Re: Your ${decodeDisplayText(res.data.service || 'project')} inquiry at BrixelLabs`);
    setReplyBody('');
  }, []);

  // Support deep link /admin/messages?inquiry=<id> (used by CRM Leads traceable link)
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const deepId = params.get('inquiry');
    if (deepId) {
      openInquiryDetail(deepId);
    }
  }, [openInquiryDetail]);

  const closeDetail = () => {
    detailSeqRef.current += 1;
    setSelectedId(null);
    setDetailState({ loading: false, error: null, data: null });
    setDetailFeedback(null);
    const url = new URL(window.location.href);
    if (url.searchParams.has('inquiry')) {
      url.searchParams.delete('inquiry');
      window.history.replaceState({}, '', url.pathname + url.search);
    }
  };

  useEffect(() => {
    if (!selectedId) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape' && !leadToDelete) closeDetail();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [selectedId, leadToDelete]);

  const resetFilters = () => {
    setSearchInput('');
    setDebouncedSearch('');
    setStatusFilter('all');
    setReadFilter('all');
    setPriorityFilter('all');
    setConvertedFilter('all');
    setDeletedView('false');
    setSortBy('-created_at');
    setPage(1);
  };

  const applyUpdatedInquiry = (updated) => {
    setDetailState({ loading: false, error: null, data: updated });
    setNotesDraft(decodeDisplayText(updated.notes || ''));
    loadList();
  };

  const handleToggleRead = async (inq) => {
    if (!canWrite || actionBusy) return;
    setActionBusy(true);
    setDetailFeedback(null);
    const res = inq.is_read
      ? await apiClient.markInquiryUnread(inq.id)
      : await apiClient.markInquiryRead(inq.id);
    setActionBusy(false);

    if (!res.ok) {
      const msg = res.error || 'Failed to update read state.';
      setDetailFeedback({ type: 'error', message: msg });
      showToast?.(msg, 'error');
      return;
    }

    const msg = inq.is_read ? 'Marked as unread.' : 'Marked as read.';
    if (selectedId === inq.id) applyUpdatedInquiry(res.data);
    else loadList();
    showToast?.(msg, 'success');
  };

  const handleToggleArchive = async (inq) => {
    if (!canWrite || actionBusy) return;
    setActionBusy(true);
    setDetailFeedback(null);
    const isArchived = inq.status === 'Archived' || inq.is_archived;
    const res = isArchived
      ? await apiClient.unarchiveInquiry(inq.id)
      : await apiClient.archiveInquiry(inq.id);
    setActionBusy(false);

    if (!res.ok) {
      const msg = res.error || 'Failed to update archive status.';
      setDetailFeedback({ type: 'error', message: msg });
      showToast?.(msg, 'error');
      return;
    }

    const msg = isArchived ? 'Inquiry unarchived.' : 'Inquiry archived.';
    if (selectedId === inq.id) applyUpdatedInquiry(res.data);
    else loadList();
    showToast?.(msg, 'success');
  };

  const handleFieldPatch = async (inqId, patch, successMsg) => {
    if (!canWrite || actionBusy) return;
    setActionBusy(true);
    setDetailFeedback(null);
    const res = await apiClient.updateInquiry(inqId, patch);
    setActionBusy(false);

    if (!res.ok) {
      const msg = res.error || 'Could not save changes.';
      setDetailFeedback({ type: 'error', message: msg });
      showToast?.(msg, 'error');
      return;
    }

    if (selectedId === inqId) {
      const refreshed = await apiClient.getInquiry(inqId);
      if (refreshed.ok) applyUpdatedInquiry(refreshed.data);
      else loadList();
    } else {
      loadList();
    }
    setDetailFeedback({ type: 'success', message: successMsg });
    showToast?.(successMsg, 'success');
  };

  const handleConfirmDelete = async () => {
    if (!leadToDelete || !isAdmin) return;
    setActionBusy(true);
    const res = await apiClient.deleteInquiry(leadToDelete.id);
    setActionBusy(false);
    setLeadToDelete(null);

    if (!res.ok) {
      showToast?.(res.error || 'Could not move inquiry to trash.', 'error');
      return;
    }

    showToast?.('Inquiry moved to trash (recoverable).', 'info');
    if (selectedId === leadToDelete.id) closeDetail();
    loadList();
  };

  const handleRestore = async (inq) => {
    if (!isAdmin || actionBusy) return;
    setActionBusy(true);
    const res = await apiClient.restoreInquiry(inq.id);
    setActionBusy(false);

    if (!res.ok) {
      showToast?.(res.error || 'Failed to restore inquiry.', 'error');
      return;
    }

    showToast?.('Inquiry restored from trash.', 'success');
    if (selectedId === inq.id) applyUpdatedInquiry(res.data);
    else loadList();
  };

  const handleConvertToLead = async (inq) => {
    if (!canWrite || convertBusy || !inq) return;
    setConvertBusy(true);
    setDetailFeedback(null);

    const res = await apiClient.convertInquiryToLead(inq.id);
    setConvertBusy(false);

    if (!res.ok) {
      const msg = res.error || 'Could not convert inquiry to CRM lead.';
      setDetailFeedback({ type: 'error', message: msg });
      showToast?.(msg, 'error');
      return;
    }

    if (res.data?.inquiry) {
      applyUpdatedInquiry(res.data.inquiry);
    } else {
      loadList();
    }

    const msg = res.data?.duplicate
      ? 'Already converted — linked to the existing CRM lead (no duplicate created).'
      : `Converted to CRM Lead (${res.data?.lead?.id || ''}). Original inquiry preserved.`;
    setDetailFeedback({ type: res.data?.duplicate ? 'info' : 'success', message: msg });
    showToast?.(msg, res.data?.duplicate ? 'info' : 'success');
  };

  const handleSendReply = async (e) => {
    e.preventDefault();
    if (!detailState.data || !canWrite || replyBusy) return;
    if (!emailStatus.configured) {
      setDetailFeedback({ type: 'error', message: emailStatus.reason });
      return;
    }
    const cleanSubject = replySubject.trim();
    const cleanBody = replyBody.trim();
    if (cleanSubject.length < 2 || cleanBody.length < 5) {
      setDetailFeedback({
        type: 'error',
        message: 'Please enter a valid subject and message (at least 5 characters).',
      });
      return;
    }

    setReplyBusy(true);
    setDetailFeedback(null);
    const res = await apiClient.replyToInquiry(detailState.data.id, cleanSubject, cleanBody);
    setReplyBusy(false);

    if (!res.ok) {
      const msg = res.error || 'Failed to send reply.';
      setDetailFeedback({ type: 'error', message: msg });
      showToast?.(msg, 'error');
      if (res.status === 503) {
        setEmailStatus((prev) => ({ ...prev, configured: false, reason: msg }));
      }
      return;
    }

    setReplyBody('');
    if (res.data?.inquiry) {
      applyUpdatedInquiry(res.data.inquiry);
    }
    setDetailFeedback({ type: 'success', message: 'Reply delivered via configured email provider.' });
    showToast?.('Reply sent successfully.', 'success');
  };

  const handleExportCSV = async () => {
    const res = await apiClient.exportInquiriesCSV();
    if (res.ok) {
      showToast?.('Inquiries exported to CSV.', 'success');
    } else {
      showToast?.(res.error || 'CSV export failed.', 'error');
    }
  };

  const { summary } = listState;

  if (listState.status === 401 || listState.status === 403) {
    return (
      <CRMUnauthorizedState
        statusCode={listState.status}
        message={
          listState.status === 401
            ? 'Please sign in with a Django staff account to view Messages & Inquiries.'
            : 'Your role does not have permission to access client inquiries.'
        }
        onGoBack={() => onNavigateTab?.('overview')}
      />
    );
  }

  return (
    <div className="space-y-4 max-w-7xl mx-auto">
      <CRMFeedbackBanner
        type={feedback?.type}
        message={feedback?.message}
        onDismiss={() => setFeedback(null)}
      />

      {/* Email Integration Status Banner (honest setup state) */}
      {!emailStatus.loading && !emailStatus.configured ? (
        <div
          role="status"
          className="rounded-xl border border-amber-400/35 bg-amber-950/30 px-4 py-3 flex items-start gap-3 text-xs text-amber-100"
        >
          <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-0.5">
            <p className="font-semibold text-white">Email reply integration not configured</p>
            <p className="text-amber-200/90 leading-relaxed">{emailStatus.reason}</p>
          </div>
        </div>
      ) : null}

      {/* Summary Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        {[
          {
            label: 'Total Active',
            value: summary.total,
            onClick: () => {
              setDeletedView('false');
              setStatusFilter('all');
              setReadFilter('all');
              setPriorityFilter('all');
              setConvertedFilter('all');
              setPage(1);
            },
          },
          {
            label: 'Unread',
            value: summary.unread,
            accent: true,
            onClick: () => {
              setDeletedView('false');
              setStatusFilter('all');
              setReadFilter('unread');
              setPriorityFilter('all');
              setConvertedFilter('all');
              setPage(1);
            },
          },
          {
            label: 'New',
            value: summary.new,
            onClick: () => {
              setDeletedView('false');
              setStatusFilter('New');
              setReadFilter('all');
              setPriorityFilter('all');
              setConvertedFilter('all');
              setPage(1);
            },
          },
          {
            label: 'Archived',
            value: summary.archived,
            onClick: () => {
              setDeletedView('false');
              setStatusFilter('Archived');
              setReadFilter('all');
              setPriorityFilter('all');
              setConvertedFilter('all');
              setPage(1);
            },
          },
          {
            label: 'Converted',
            value: summary.converted,
            onClick: () => {
              setDeletedView('false');
              setStatusFilter('all');
              setReadFilter('all');
              setPriorityFilter('all');
              setConvertedFilter('true');
              setPage(1);
            },
          },
          ...(isAdmin
            ? [{
                label: 'Trash',
                value: summary.deleted,
                onClick: () => {
                  setDeletedView('true');
                  setStatusFilter('all');
                  setReadFilter('all');
                  setPriorityFilter('all');
                  setConvertedFilter('all');
                  setPage(1);
                },
              }]
            : []),
        ].map((card) => (
          <button
            key={card.label}
            type="button"
            onClick={card.onClick}
            className="text-left rounded-xl border border-white/10 bg-[#0A1E2B]/85 hover:border-[#2DD8C9]/50 p-3 transition-colors focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
          >
            <div className="text-[11px] text-slate-400 font-medium">{card.label}</div>
            <div className={`text-xl font-bold mt-0.5 ${card.accent ? 'text-[#2DD8C9]' : 'text-white'}`}>
              {card.value ?? 0}
            </div>
          </button>
        ))}
      </div>

      {/* Search, Filters, Sorting & Actions */}
      <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-3 space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">
          <div className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search inquiries"
              placeholder="Search name, email, company, country, service, phone..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-xs text-white placeholder-slate-400 focus:outline-none focus:border-[#2DD8C9] focus:ring-1 focus:ring-[#2DD8C9]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={loadList}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] text-xs font-medium focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${listState.loading ? 'animate-spin' : ''}`} aria-hidden="true" />
              <span>Refresh</span>
            </button>
            <button
              type="button"
              onClick={handleExportCSV}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] text-xs font-medium focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Export CSV</span>
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
            className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
          >
            <option value="all">All Statuses</option>
            {STATUS_OPTIONS.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>

          <select
            aria-label="Filter by read state"
            value={readFilter}
            onChange={(e) => { setReadFilter(e.target.value); setPage(1); }}
            className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
          >
            <option value="all">Read &amp; Unread</option>
            <option value="unread">Unread Only</option>
            <option value="read">Read Only</option>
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
            aria-label="Filter by conversion status"
            value={convertedFilter}
            onChange={(e) => { setConvertedFilter(e.target.value); setPage(1); }}
            className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
          >
            <option value="all">All Conversion States</option>
            <option value="true">Converted to Lead</option>
            <option value="false">Not Converted</option>
          </select>

          {isAdmin ? (
            <select
              aria-label="View active or deleted inquiries"
              value={deletedView}
              onChange={(e) => { setDeletedView(e.target.value); setPage(1); }}
              className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
            >
              <option value="false">Active Inquiries</option>
              <option value="true">Trash (Soft-Deleted)</option>
            </select>
          ) : null}

          <select
            aria-label="Sort inquiries"
            value={sortBy}
            onChange={(e) => { setSortBy(e.target.value); setPage(1); }}
            className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white focus:outline-none focus:border-[#2DD8C9]"
          >
            <option value="-created_at">Newest First</option>
            <option value="created_at">Oldest First</option>
            <option value="name">Name (A–Z)</option>
            <option value="-name">Name (Z–A)</option>
            <option value="is_read">Unread First</option>
            <option value="status">Status</option>
            <option value="priority">Priority</option>
          </select>

          <button
            type="button"
            onClick={resetFilters}
            className="px-2.5 py-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 transition-colors cursor-pointer"
          >
            Reset
          </button>
        </div>
      </div>

      {/* Main Inquiries Table */}
      <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
        {listState.loading ? (
          <div className="p-6">
            <CRMLoadingState label="Loading messages and inquiries..." />
          </div>
        ) : listState.error ? (
          <div className="p-6">
            <CRMErrorState message={listState.error} onRetry={loadList} />
          </div>
        ) : listState.results.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <MessageSquare className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-white">No inquiries match your filters</h3>
            <p className="text-xs text-slate-400">
              {deletedView === 'true'
                ? 'Trash is currently empty.'
                : 'New submissions from the website contact form will appear here automatically.'}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-200">
              <thead className="bg-[#031019]/70 text-[11px] font-semibold text-slate-400 uppercase tracking-wider border-b border-white/10">
                <tr>
                  <th className="py-3 px-4">Client</th>
                  <th className="py-3 px-4">Service &amp; Budget</th>
                  <th className="py-3 px-4">Country / Phone</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Received</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {listState.results.map((inq) => {
                  const waUrl = inq.whatsapp_url || buildSafeWhatsAppUrl(inq.phone, inq.name);
                  const isUnread = !inq.is_read;
                  return (
                    <tr
                      key={inq.id}
                      onClick={() => openInquiryDetail(inq.id)}
                      className={`hover:bg-white/[0.04] cursor-pointer transition-colors ${
                        isUnread ? 'bg-[#2DD8C9]/[0.03]' : ''
                      }`}
                    >
                      <td className="py-3 px-4 min-w-[200px]">
                        <div className="flex items-start gap-2">
                          <span
                            className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${
                              isUnread ? 'bg-[#2DD8C9]' : 'bg-transparent border border-slate-600'
                            }`}
                            title={isUnread ? 'Unread' : 'Read'}
                          />
                          <div className="min-w-0">
                            <div className={`truncate ${isUnread ? 'font-bold text-white' : 'font-medium text-slate-100'}`}>
                              {decodeDisplayText(inq.name)}
                            </div>
                            <div className="text-[11px] text-slate-400 font-mono truncate">
                              {decodeDisplayText(inq.email)}
                            </div>
                            {inq.company ? (
                              <div className="text-[11px] text-slate-400 truncate flex items-center gap-1 mt-0.5">
                                <Building2 className="w-3 h-3 shrink-0" aria-hidden="true" />
                                <span>{decodeDisplayText(inq.company)}</span>
                              </div>
                            ) : null}
                          </div>
                        </div>
                      </td>

                      <td className="py-3 px-4 min-w-[170px]">
                        <div className="text-white font-medium">{decodeDisplayText(inq.service || 'Consultation')}</div>
                        <div className="text-[11px] text-slate-400 mt-0.5">
                          Budget: <span className="text-slate-200">{decodeDisplayText(inq.budget || 'Undisclosed')}</span>
                        </div>
                        {inq.is_converted ? (
                          <span className="inline-flex items-center gap-1 mt-1 px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-emerald-200 text-[10px] font-medium">
                            <CheckCircle2 className="w-3 h-3" aria-hidden="true" />
                            <span>Lead: {inq.converted_lead_id}</span>
                          </span>
                        ) : null}
                      </td>

                      <td className="py-3 px-4 min-w-[140px]">
                        <div className="text-slate-200 flex items-center gap-1">
                          <Globe className="w-3 h-3 text-slate-400 shrink-0" aria-hidden="true" />
                          <span>{decodeDisplayText(inq.country || '—')}</span>
                        </div>
                        <div className="text-[11px] text-slate-400 font-mono mt-0.5">
                          {decodeDisplayText(inq.phone || '—')}
                        </div>
                      </td>

                      <td className="py-3 px-4 whitespace-nowrap">
                        <span className={`inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold border ${STATUS_BADGE[inq.status] || STATUS_BADGE.New}`}>
                          {inq.status}
                        </span>
                        <div className="mt-1">
                          <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] border ${PRIORITY_BADGE[inq.priority] || PRIORITY_BADGE.Medium}`}>
                            {inq.priority}
                          </span>
                        </div>
                      </td>

                      <td className="py-3 px-4 whitespace-nowrap text-[11px] text-slate-400 font-mono">
                        {formatInquiryDate(inq.created_at)}
                      </td>

                      <td className="py-3 px-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                        <div className="inline-flex items-center justify-end gap-1">
                          {waUrl ? (
                            <a
                              href={waUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="p-1.5 rounded-lg text-emerald-300 hover:bg-emerald-500/15 transition-colors"
                              title="Open WhatsApp chat"
                              aria-label={`Open WhatsApp chat with ${decodeDisplayText(inq.name)}`}
                            >
                              <MessageCircle className="w-3.5 h-3.5" aria-hidden="true" />
                            </a>
                          ) : null}

                          {canWrite && !inq.is_deleted ? (
                            <button
                              type="button"
                              onClick={() => handleToggleRead(inq)}
                              className="p-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 cursor-pointer"
                              title={inq.is_read ? 'Mark unread' : 'Mark read'}
                              aria-label={inq.is_read ? 'Mark inquiry unread' : 'Mark inquiry read'}
                            >
                              {inq.is_read ? <Mail className="w-3.5 h-3.5" /> : <MailOpen className="w-3.5 h-3.5 text-[#2DD8C9]" />}
                            </button>
                          ) : null}

                          <button
                            type="button"
                            onClick={() => openInquiryDetail(inq.id)}
                            className="p-1.5 rounded-lg text-slate-300 hover:text-[#2DD8C9] hover:bg-white/10 cursor-pointer"
                            title="View details"
                            aria-label={`View inquiry from ${decodeDisplayText(inq.name)}`}
                          >
                            <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>

                          {isAdmin && inq.is_deleted ? (
                            <button
                              type="button"
                              onClick={() => handleRestore(inq)}
                              className="p-1.5 rounded-lg text-[#2DD8C9] hover:bg-[#2DD8C9]/15 cursor-pointer"
                              title="Restore inquiry"
                              aria-label="Restore inquiry from trash"
                            >
                              <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          ) : isAdmin ? (
                            <button
                              type="button"
                              onClick={() => setLeadToDelete(inq)}
                              className="p-1.5 rounded-lg text-slate-300 hover:text-rose-300 hover:bg-rose-500/15 cursor-pointer"
                              title="Move to trash"
                              aria-label="Move inquiry to trash"
                            >
                              <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Controls */}
        {!listState.loading && listState.count > 0 ? (
          <div className="px-4 py-3 border-t border-white/10 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-slate-300">
            <div>
              Showing page <span className="font-semibold text-white">{listState.page}</span> of{' '}
              <span className="font-semibold text-white">{listState.totalPages}</span> ({listState.count} total)
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={listState.page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 hover:border-[#2DD8C9] disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
              >
                <ChevronLeft className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Prev</span>
              </button>
              <button
                type="button"
                disabled={listState.page >= listState.totalPages}
                onClick={() => setPage((p) => Math.min(listState.totalPages, p + 1))}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 hover:border-[#2DD8C9] disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
              >
                <span>Next</span>
                <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        ) : null}
      </div>

      {/* Detail Slide-Over Modal */}
      {selectedId ? (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm"
          onClick={closeDetail}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Inquiry detail"
            className="w-full max-w-2xl h-full bg-[#0A1E2B] border-l border-white/15 shadow-2xl overflow-y-auto p-5 sm:p-6 space-y-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-white/10 pb-4">
              <div className="min-w-0">
                <div className="text-[11px] font-mono text-[#2DD8C9] uppercase tracking-wider">
                  Inquiry Detail · {selectedId}
                </div>
                <h2 className="text-lg font-bold text-white mt-0.5 truncate">
                  {detailState.data ? decodeDisplayText(detailState.data.name) : 'Loading...'}
                </h2>
                {detailState.data ? (
                  <p className="text-xs text-slate-300 font-mono mt-0.5">
                    {decodeDisplayText(detailState.data.email)}
                  </p>
                ) : null}
              </div>
              <button
                type="button"
                onClick={closeDetail}
                aria-label="Close inquiry detail"
                className="p-2 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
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
              <CRMLoadingState label="Loading inquiry details..." />
            ) : detailState.error ? (
              <CRMErrorState message={detailState.error} onRetry={() => openInquiryDetail(selectedId)} />
            ) : detailState.data ? (
              (() => {
                const inq = detailState.data;
                const waUrl = inq.whatsapp_url || buildSafeWhatsAppUrl(inq.phone, inq.name);
                const isArchived = inq.status === 'Archived' || inq.is_archived;

                return (
                  <div className="space-y-5">
                    {/* Action Toolbar */}
                    <div className="flex flex-wrap items-center gap-2">
                      {canWrite && !inq.is_deleted ? (
                        <>
                          <button
                            type="button"
                            disabled={actionBusy}
                            onClick={() => handleToggleRead(inq)}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/15 bg-white/5 hover:border-[#2DD8C9] text-xs text-white cursor-pointer disabled:opacity-50"
                          >
                            {inq.is_read ? <Mail className="w-3.5 h-3.5" /> : <MailOpen className="w-3.5 h-3.5 text-[#2DD8C9]" />}
                            <span>{inq.is_read ? 'Mark Unread' : 'Mark Read'}</span>
                          </button>

                          <button
                            type="button"
                            disabled={actionBusy}
                            onClick={() => handleToggleArchive(inq)}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/15 bg-white/5 hover:border-[#2DD8C9] text-xs text-white cursor-pointer disabled:opacity-50"
                          >
                            {isArchived ? <ArchiveRestore className="w-3.5 h-3.5" /> : <Archive className="w-3.5 h-3.5" />}
                            <span>{isArchived ? 'Unarchive' : 'Archive'}</span>
                          </button>

                          {!inq.is_converted ? (
                            <button
                              type="button"
                              disabled={convertBusy}
                              onClick={() => handleConvertToLead(inq)}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] text-xs font-semibold cursor-pointer disabled:opacity-50"
                            >
                              <UserPlus className="w-3.5 h-3.5" aria-hidden="true" />
                              <span>{convertBusy ? 'Converting...' : 'Convert to Lead'}</span>
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => {
                                const leadId = inq.converted_lead_id;
                                closeDetail();
                                if (leadId) {
                                  window.history.pushState({}, '', `/admin/crm/leads?lead=${encodeURIComponent(leadId)}`);
                                }
                                onNavigateTab?.('crm:leads');
                              }}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 border border-emerald-400/40 text-emerald-200 hover:bg-emerald-500/30 text-xs font-semibold cursor-pointer"
                            >
                              <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                              <span>View CRM Lead ({inq.converted_lead_id})</span>
                              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          )}
                        </>
                      ) : null}

                      {waUrl ? (
                        <a
                          href={waUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 border border-emerald-400/35 text-emerald-200 hover:bg-emerald-500/25 text-xs font-medium"
                        >
                          <MessageCircle className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>WhatsApp</span>
                          <ExternalLink className="w-3 h-3" aria-hidden="true" />
                        </a>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-white/5 border border-white/10 text-[11px] text-slate-400">
                          <MessageCircle className="w-3 h-3" aria-hidden="true" />
                          <span>No valid WhatsApp number</span>
                        </span>
                      )}

                      {isAdmin && inq.is_deleted ? (
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={() => handleRestore(inq)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer"
                        >
                          <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>Restore Inquiry</span>
                        </button>
                      ) : isAdmin ? (
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={() => setLeadToDelete(inq)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-rose-500/35 bg-rose-500/10 text-rose-200 hover:bg-rose-500/20 text-xs font-medium cursor-pointer"
                        >
                          <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>Move to Trash</span>
                        </button>
                      ) : null}
                    </div>

                    {/* Metadata Grid */}
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-xl border border-white/10 bg-[#031019]/60 p-4 text-xs">
                      <div>
                        <span className="text-slate-400 block">Company</span>
                        <span className="text-white font-medium">{decodeDisplayText(inq.company || '—')}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Country</span>
                        <span className="text-white font-medium">{decodeDisplayText(inq.country || '—')}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Phone</span>
                        <span className="text-white font-mono">{decodeDisplayText(inq.phone || '—')}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Required Service</span>
                        <span className="text-[#2DD8C9] font-medium">{decodeDisplayText(inq.service || '—')}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Budget</span>
                        <span className="text-white font-medium">{decodeDisplayText(inq.budget || 'Undisclosed')}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Timeline</span>
                        <span className="text-white font-medium">{decodeDisplayText(inq.timeline || '—')}</span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Source</span>
                        <span className="text-slate-200 inline-flex items-center gap-1">
                          <Tag className="w-3 h-3 text-[#2DD8C9]" aria-hidden="true" />
                          <span>{decodeDisplayText(inq.source || '—')}</span>
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Received Date</span>
                        <span className="text-slate-200 font-mono inline-flex items-center gap-1">
                          <Clock className="w-3 h-3 text-slate-400" aria-hidden="true" />
                          <span>{formatInquiryDate(inq.created_at)}</span>
                        </span>
                      </div>
                    </div>

                    {/* Project Description (original content preserved) */}
                    <div className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-1.5">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        Original Project Description
                      </h3>
                      <p className="text-sm text-white whitespace-pre-wrap leading-relaxed">
                        {decodeDisplayText(inq.project_brief || 'No project description provided.')}
                      </p>
                    </div>

                    {/* Triage Controls (Status, Priority, Notes) */}
                    <div className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-3 text-xs">
                      <h3 className="font-semibold uppercase tracking-wider text-slate-400">
                        Triage &amp; Internal Notes
                      </h3>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <div>
                          <label htmlFor="inq-status-select" className="text-slate-400 block mb-1">Status</label>
                          <select
                            id="inq-status-select"
                            disabled={!canWrite || actionBusy || inq.is_deleted}
                            value={inq.status}
                            onChange={(e) => handleFieldPatch(inq.id, { status: e.target.value }, `Status updated to ${e.target.value}.`)}
                            className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9] disabled:opacity-60"
                          >
                            {STATUS_OPTIONS.map((s) => (
                              <option key={s} value={s}>{s}</option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label htmlFor="inq-priority-select" className="text-slate-400 block mb-1">Priority</label>
                          <select
                            id="inq-priority-select"
                            disabled={!canWrite || actionBusy || inq.is_deleted}
                            value={inq.priority}
                            onChange={(e) => handleFieldPatch(inq.id, { priority: e.target.value }, `Priority updated to ${e.target.value}.`)}
                            className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9] disabled:opacity-60"
                          >
                            {PRIORITY_OPTIONS.map((p) => (
                              <option key={p} value={p}>{p}</option>
                            ))}
                          </select>
                        </div>
                      </div>

                      <div>
                        <label htmlFor="inq-notes-area" className="text-slate-400 block mb-1">Internal Notes</label>
                        <textarea
                          id="inq-notes-area"
                          rows={3}
                          disabled={!canWrite || actionBusy || inq.is_deleted}
                          value={notesDraft}
                          onChange={(e) => setNotesDraft(e.target.value)}
                          placeholder="Add internal review notes..."
                          className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white placeholder-slate-500 focus:outline-none focus:border-[#2DD8C9] disabled:opacity-60 resize-none"
                        />
                        {canWrite && !inq.is_deleted ? (
                          <div className="mt-2 flex justify-end">
                            <button
                              type="button"
                              disabled={actionBusy}
                              onClick={() => handleFieldPatch(inq.id, { notes: notesDraft }, 'Notes saved.')}
                              className="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-white text-xs font-medium cursor-pointer disabled:opacity-50"
                            >
                              Save Notes
                            </button>
                          </div>
                        ) : null}
                      </div>
                    </div>

                    {/* Reply via Email Section */}
                    <div className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="font-semibold uppercase tracking-wider text-slate-400">
                          Reply via Email
                        </h3>
                        {emailStatus.configured ? (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-500/15 text-emerald-200 border border-emerald-500/30">
                            Connected ({emailStatus.provider})
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-amber-500/15 text-amber-200 border border-amber-500/30">
                            Setup Required
                          </span>
                        )}
                      </div>

                      {!emailStatus.configured ? (
                        <div className="rounded-lg border border-amber-400/30 bg-amber-950/30 p-3 text-amber-100 leading-relaxed">
                          <p className="font-semibold text-white mb-1">Outbound email is not configured</p>
                          <p>{emailStatus.reason}</p>
                        </div>
                      ) : canWrite && !inq.is_deleted ? (
                        <form onSubmit={handleSendReply} className="space-y-2.5">
                          <div>
                            <label htmlFor="inq-reply-subject" className="text-slate-400 block mb-1">Subject</label>
                            <input
                              id="inq-reply-subject"
                              type="text"
                              required
                              value={replySubject}
                              onChange={(e) => setReplySubject(e.target.value)}
                              className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9]"
                            />
                          </div>
                          <div>
                            <label htmlFor="inq-reply-body" className="text-slate-400 block mb-1">Message</label>
                            <textarea
                              id="inq-reply-body"
                              rows={4}
                              required
                              value={replyBody}
                              onChange={(e) => setReplyBody(e.target.value)}
                              placeholder="Write your reply..."
                              className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white placeholder-slate-500 focus:outline-none focus:border-[#2DD8C9] resize-none"
                            />
                          </div>
                          <div className="flex justify-end">
                            <button
                              type="submit"
                              disabled={replyBusy}
                              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] font-semibold cursor-pointer disabled:opacity-50"
                            >
                              <Send className="w-3.5 h-3.5" aria-hidden="true" />
                              <span>{replyBusy ? 'Sending...' : 'Send Reply'}</span>
                            </button>
                          </div>
                        </form>
                      ) : (
                        <p className="text-slate-400">Read-only access: replying is restricted to authorized roles.</p>
                      )}

                      {/* Reply History */}
                      {Array.isArray(inq.replies) && inq.replies.length > 0 ? (
                        <div className="pt-3 border-t border-white/10 space-y-2">
                          <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                            Reply History ({inq.replies.length})
                          </h4>
                          <ul className="space-y-2">
                            {inq.replies.map((rep) => (
                              <li key={rep.id} className="rounded-lg border border-white/10 bg-[#0A1E2B]/80 p-3 space-y-1">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-semibold text-white truncate">{rep.subject}</span>
                                  <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${rep.status === 'sent' ? 'bg-emerald-500/15 text-emerald-200' : 'bg-rose-500/15 text-rose-200'}`}>
                                    {rep.status}
                                  </span>
                                </div>
                                <p className="text-slate-200 whitespace-pre-wrap">{rep.body}</p>
                                <div className="text-[10px] text-slate-400 font-mono">
                                  By {rep.sent_by} via {rep.provider} · {formatInquiryDate(rep.created_at)}
                                </div>
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                    </div>
                  </div>
                );
              })()
            ) : null}
          </div>
        </div>
      ) : null}

      <ConfirmationModal
        isOpen={Boolean(leadToDelete)}
        onClose={() => setLeadToDelete(null)}
        onConfirm={handleConfirmDelete}
        title="Move Inquiry to Trash"
        message={`Move the inquiry from "${decodeDisplayText(leadToDelete?.name || 'this client')}" to trash? History and any converted CRM lead link are preserved, and an admin can restore it anytime.`}
        confirmText="Move to Trash"
        cancelText="Cancel"
        isDestructive={true}
      />
    </div>
  );
}
