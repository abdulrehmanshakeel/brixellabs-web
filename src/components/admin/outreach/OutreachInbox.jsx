import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  ArchiveRestore,
  Bot,
  CheckCircle2,
  Forward,
  Inbox,
  Link2,
  Mail,
  MailOpen,
  Paperclip,
  Plus,
  RefreshCw,
  Reply,
  Search,
  Settings,
  ShieldAlert,
  UserCheck,
  X,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from '../crm/CRMLayout';
import {
  CRMErrorState,
  CRMFeedbackBanner,
  CRMLoadingState,
  CRMUnauthorizedState,
} from '../crm/CRMStates';

const CLASSIFICATIONS = [
  'Unclassified',
  'Interested',
  'Not Interested',
  'Question',
  'Out of Office',
  'Unsubscribe',
  'Bounce/Delivery Notice',
  'Other',
];

const CLF_BADGE = {
  Interested: 'bg-emerald-500/15 text-emerald-300 border-emerald-400/35',
  'Not Interested': 'bg-slate-500/20 text-slate-300 border-white/15',
  Question: 'bg-sky-500/15 text-sky-300 border-sky-400/35',
  'Out of Office': 'bg-indigo-500/15 text-indigo-200 border-indigo-400/35',
  Unsubscribe: 'bg-rose-500/15 text-rose-300 border-rose-400/35',
  'Bounce/Delivery Notice': 'bg-amber-500/15 text-amber-300 border-amber-400/35',
  Other: 'bg-white/10 text-slate-200 border-white/15',
  Unclassified: 'bg-white/5 text-slate-400 border-white/10',
};

function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function OutreachInbox({ onNavigateTab, crmProfile, showToast }) {
  const [listState, setListState] = useState({ loading: true, error: null, status: null, data: null });
  const [filters, setFilters] = useState({
    tab: 'all', // all | unread | needs_review | unresolved | archived
    q: '',
    classification: 'all',
    assigned: 'all',
    has_attachments: '',
    sort: 'recent',
    page: 1,
  });
  const [searchInput, setSearchInput] = useState('');
  const [assignees, setAssignees] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [detailState, setDetailState] = useState({ loading: false, error: null, data: null });
  const [feedback, setFeedback] = useState(null);
  const [busy, setBusy] = useState(false);

  // Composer state (reply / forward)
  const [composerMode, setComposerMode] = useState('reply');
  const [composerTo, setComposerTo] = useState('');
  const [composerSubject, setComposerSubject] = useState('');
  const [composerBody, setComposerBody] = useState('');
  const [reviewClf, setReviewClf] = useState('Other');

  // Manual inbound reply modal (safe logging before live provider integration)
  const [showManualModal, setShowManualModal] = useState(false);
  const [manualForm, setManualForm] = useState({
    sender_email: '',
    sender_name: '',
    subject: '',
    body_text: '',
    provider_message_id: '',
  });

  const seqRef = useRef(0);
  const detailSeqRef = useRef(0);

  const buildQuery = useCallback(() => {
    const q = {
      q: filters.q,
      sort: filters.sort,
      page: filters.page,
      page_size: 20,
      archived: filters.tab === 'archived' ? 'true' : 'false',
    };
    if (filters.tab === 'unread') q.unread = 'true';
    if (filters.tab === 'needs_review') q.needs_review = 'true';
    if (filters.tab === 'unresolved') q.resolution = 'unresolved';
    if (filters.classification !== 'all') q.classification = filters.classification;
    if (filters.assigned !== 'all') q.assigned = filters.assigned;
    if (filters.has_attachments === 'true') q.has_attachments = 'true';
    return q;
  }, [filters]);

  const loadList = useCallback(async () => {
    const seq = ++seqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    const res = await apiClient.getOutreachInbox(buildQuery());
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setListState({
        loading: false,
        error: res.networkError ? 'Cannot reach Django API server.' : res.error || 'Unable to load Inbox.',
        status: res.status || (res.networkError ? 0 : 500),
        data: null,
      });
      return;
    }
    setListState({ loading: false, error: null, status: 200, data: res.data });
  }, [buildQuery]);

  const loadThread = useCallback(async (threadId) => {
    if (!threadId) {
      setDetailState({ loading: false, error: null, data: null });
      return;
    }
    const seq = ++detailSeqRef.current;
    setDetailState({ loading: true, error: null, data: null });
    const res = await apiClient.getOutreachInboxThread(threadId);
    if (seq !== detailSeqRef.current) return;
    if (!res.ok) {
      setDetailState({ loading: false, error: res.error || 'Could not load thread.', data: null });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    const t = res.data.thread;
    setReviewClf(t.classification || 'Other');
    setComposerMode('reply');
    setComposerTo(t.sender_email || '');
    setComposerSubject(t.subject?.toLowerCase().startsWith('re:') ? t.subject : `Re: ${t.subject || ''}`);
    setComposerBody('');
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    apiClient.getOutreachInboxAssignees().then((res) => {
      if (res.ok) setAssignees(res.data.results || []);
    });
  }, []);

  useEffect(() => {
    if (selectedId) loadThread(selectedId);
  }, [selectedId, loadThread]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    setFilters((prev) => ({ ...prev, q: searchInput.trim(), page: 1 }));
  };

  const handleCheckSync = async () => {
    setBusy(true);
    setFeedback(null);
    const res = await apiClient.syncOutreachInbox();
    setBusy(false);
    setFeedback({
      type: res.ok ? 'success' : 'info',
      message: res.data?.detail || res.error || 'Inbound mailbox provider is not connected yet.',
    });
  };

  const handleToggleRead = async (thread) => {
    setBusy(true);
    const res = await apiClient.setOutreachThreadRead(thread.id, thread.is_unread);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not update read state.' });
      return;
    }
    loadList();
    if (selectedId === thread.id) loadThread(thread.id);
  };

  const handleToggleArchive = async (thread) => {
    setBusy(true);
    const res = await apiClient.setOutreachThreadArchived(thread.id, !thread.is_archived);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not archive thread.' });
      return;
    }
    showToast?.(thread.is_archived ? 'Thread restored to Inbox.' : 'Thread archived.', 'success');
    loadList();
    if (selectedId === thread.id) setSelectedId(null);
  };

  const handleAssign = async (threadId, rawId) => {
    setBusy(true);
    const val = rawId === '' ? null : Number(rawId);
    const res = await apiClient.assignOutreachThread(threadId, val);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not assign thread.' });
      return;
    }
    showToast?.('Reviewer assignment updated.', 'success');
    loadList();
    loadThread(threadId);
  };

  const handleReviewClassification = async (threadId) => {
    setBusy(true);
    const res = await apiClient.classifyOutreachThread(threadId, reviewClf);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not save classification.' });
      return;
    }
    const extra = res.data.paused_enrollments > 0 ? ` (${res.data.paused_enrollments} sequence(s) updated)` : '';
    setFeedback({ type: 'success', message: `Classification verified as "${reviewClf}"${extra}.` });
    loadList();
    loadThread(threadId);
  };

  const handleResolveCandidate = async (threadId, candidate) => {
    setBusy(true);
    const body = {};
    if (candidate.type === 'prospect') body.prospect_id = candidate.id;
    if (candidate.type === 'lead') body.lead_id = candidate.id;
    if (candidate.type === 'client') body.client_id = candidate.id;
    const res = await apiClient.resolveOutreachThread(threadId, body);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not link record.' });
      return;
    }
    const extra = res.data.paused_enrollments > 0 ? ` Paused ${res.data.paused_enrollments} active sequence(s).` : '';
    setFeedback({ type: 'success', message: `Thread safely linked to ${candidate.label}.${extra}` });
    loadList();
    loadThread(threadId);
  };

  const handleSendComposer = async (e) => {
    e.preventDefault();
    if (!selectedId || !composerBody.trim()) return;
    setBusy(true);
    const payload = {
      recipient_email: composerTo.trim(),
      subject: composerSubject.trim(),
      body_text: composerBody.trim(),
    };
    const res = composerMode === 'forward'
      ? await apiClient.forwardOutreachThread(selectedId, payload)
      : await apiClient.replyOutreachThread(selectedId, payload);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not record message.' });
      return;
    }
    setComposerBody('');
    setFeedback({
      type: res.data.delivery_status === 'suppressed' ? 'error' : 'info',
      message: res.data.detail,
    });
    loadList();
    loadThread(selectedId);
  };

  const handleManualLog = async (e) => {
    e.preventDefault();
    setBusy(true);
    const res = await apiClient.logManualOutreachReply(manualForm);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not log inbound reply.' });
      return;
    }
    setShowManualModal(false);
    setManualForm({ sender_email: '', sender_name: '', subject: '', body_text: '', provider_message_id: '' });
    setFeedback({
      type: 'success',
      message: res.data.duplicate
        ? 'Duplicate message ignored (already in Inbox).'
        : `Reply logged. ${res.data.paused_enrollments} matching sequence(s) paused.`,
    });
    loadList();
    if (res.data.thread?.id) setSelectedId(res.data.thread.id);
  };

  const renderContent = () => {
    if (listState.loading && !listState.data) {
      return <CRMLoadingState label="Loading Outreach Inbox..." />;
    }
    if (listState.status === 401 || listState.status === 403) {
      return (
        <CRMUnauthorizedState
          statusCode={listState.status}
          message={listState.error || 'You do not have permission to view Outreach Inbox.'}
          onGoBack={() => onNavigateTab?.('outreach:overview')}
        />
      );
    }
    if (listState.error) {
      return <CRMErrorState title="Unable to load Inbox" message={listState.error} onRetry={loadList} />;
    }

    const data = listState.data;
    const provider = data.provider_status || {};
    const threads = data.results || [];
    const counts = data.counts || {};
    const pagination = data.pagination || { page: 1, total_pages: 1, total: 0 };

    return (
      <div className="space-y-4">
        {/* Honest Provider Setup Banner */}
        {!provider.configured ? (
          <section className="rounded-2xl border border-amber-400/35 bg-amber-500/10 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
            <div className="flex items-start gap-2.5 text-amber-100">
              <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
              <div>
                <p className="font-semibold text-white">Inbound Email Provider Not Connected (Setup State)</p>
                <p className="text-amber-100/90 mt-0.5">
                  {provider.reason || 'No inbound mailbox sync provider (Gmail OAuth, Microsoft Graph, or IMAP) is connected yet.'} Zero fake inbox messages are shown.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2 shrink-0">
              <button
                type="button"
                onClick={() => onNavigateTab?.('outreach:settings')}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer"
              >
                <Settings className="w-3.5 h-3.5" aria-hidden="true" /> Email Settings
              </button>
              <button
                type="button"
                onClick={() => setShowManualModal(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/20 bg-white/5 text-white hover:border-[#2DD8C9] font-semibold cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Log Reply Manually
              </button>
            </div>
          </section>
        ) : null}

        {/* Quick Tabs + Filters */}
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            {[
              { id: 'all', label: 'All', count: counts.active },
              { id: 'unread', label: 'Unread', count: counts.unread },
              { id: 'needs_review', label: 'Needs Review', count: counts.needs_review },
              { id: 'unresolved', label: 'Ambiguous / Unmatched', count: counts.unresolved },
              { id: 'archived', label: 'Archived', count: counts.archived },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => {
                  setFilters((prev) => ({ ...prev, tab: t.id, page: 1 }));
                  setSelectedId(null);
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border font-medium cursor-pointer transition-colors ${
                  filters.tab === t.id
                    ? 'border-[#2DD8C9] bg-[#2DD8C9]/15 text-[#2DD8C9]'
                    : 'border-white/10 bg-white/[0.03] text-slate-300 hover:border-white/25'
                }`}
              >
                <span>{t.label}</span>
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-black/30 text-slate-200">{t.count || 0}</span>
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <form onSubmit={handleSearchSubmit} className="relative flex-1 min-w-[220px]">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
              <input
                type="search"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search sender, subject, company, prospect..."
                aria-label="Search inbox threads"
                className="w-full rounded-lg bg-[#031019] border border-white/15 pl-8 pr-3 py-2 text-white placeholder-slate-500 focus:outline-none focus:border-[#2DD8C9]"
              />
            </form>
            <select
              aria-label="Filter by classification"
              value={filters.classification}
              onChange={(e) => setFilters((p) => ({ ...p, classification: e.target.value, page: 1 }))}
              className="rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
            >
              <option value="all">All Classifications</option>
              {CLASSIFICATIONS.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <select
              aria-label="Filter by assignee"
              value={filters.assigned}
              onChange={(e) => setFilters((p) => ({ ...p, assigned: e.target.value, page: 1 }))}
              className="rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
            >
              <option value="all">All Assignees</option>
              <option value="unassigned">Unassigned</option>
              <option value="me">Assigned to Me</option>
              {assignees.map((u) => <option key={u.id} value={String(u.id)}>{u.username}</option>)}
            </select>
            <select
              aria-label="Sort threads"
              value={filters.sort}
              onChange={(e) => setFilters((p) => ({ ...p, sort: e.target.value, page: 1 }))}
              className="rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
            >
              <option value="recent">Newest First</option>
              <option value="unread_first">Unread First</option>
              <option value="oldest">Oldest First</option>
            </select>
            <label className="inline-flex items-center gap-1.5 text-slate-300 px-2 cursor-pointer">
              <input
                type="checkbox"
                checked={filters.has_attachments === 'true'}
                onChange={(e) => setFilters((p) => ({ ...p, has_attachments: e.target.checked ? 'true' : '', page: 1 }))}
              />
              <Paperclip className="w-3.5 h-3.5" aria-hidden="true" /> Attachments
            </label>
          </div>
        </section>

        {/* Split-Pane Inbox View */}
        {threads.length === 0 && !selectedId ? (
          <section className="rounded-2xl border border-dashed border-white/15 bg-[#0A1E2B]/70 px-6 py-14 text-center space-y-3">
            <Inbox className="w-9 h-9 text-[#2DD8C9]/70 mx-auto" aria-hidden="true" />
            <h3 className="text-base font-semibold text-white">
              {!provider.configured && filters.tab === 'all' && !filters.q
                ? 'Inbox ready — connect an email provider when approved'
                : 'No matching inbox threads'}
            </h3>
            <p className="text-xs text-slate-400 max-w-lg mx-auto">
              {!provider.configured && filters.tab === 'all' && !filters.q
                ? 'Threads, chronological replies, safe attachment metadata, reviewable AI/rule classifications, and ambiguity resolution will populate here once Gmail OAuth, Microsoft Graph, or IMAP sync is approved. No demo emails are generated.'
                : 'Try clearing your search or switching Inbox tabs.'}
            </p>
            <div className="flex flex-wrap justify-center gap-2 pt-2">
              <button
                type="button"
                onClick={() => onNavigateTab?.('outreach:settings')}
                className="px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer"
              >
                Open Email Provider Settings
              </button>
              <button
                type="button"
                onClick={() => setShowManualModal(true)}
                className="px-3.5 py-2 rounded-lg border border-white/15 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer"
              >
                Log Inbound Reply
              </button>
            </div>
          </section>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
            {/* Left Pane: Thread List */}
            <div className="lg:col-span-5 rounded-2xl border border-white/10 bg-[#0A1E2B] overflow-hidden">
              <ul className="divide-y divide-white/[0.06]">
                {threads.map((t) => {
                  const active = t.id === selectedId;
                  return (
                    <li key={t.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedId(t.id)}
                        className={`w-full text-left p-4 space-y-1.5 transition-colors cursor-pointer ${
                          active ? 'bg-[#2DD8C9]/10 border-l-2 border-[#2DD8C9]' : 'hover:bg-white/[0.03]'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-2 min-w-0">
                            {t.is_unread ? (
                              <span className="w-2 h-2 rounded-full bg-[#2DD8C9] shrink-0" aria-label="Unread" />
                            ) : null}
                            <span className={`text-xs truncate ${t.is_unread ? 'font-bold text-white' : 'font-medium text-slate-200'}`}>
                              {t.sender_name || t.sender_email || 'Unknown sender'}
                            </span>
                          </div>
                          <span className="text-[11px] text-slate-400 shrink-0">{formatDateTime(t.received_time)}</span>
                        </div>
                        <p className={`text-xs truncate ${t.is_unread ? 'text-white font-semibold' : 'text-slate-300'}`}>
                          {t.subject || '(No subject)'}
                        </p>
                        <p className="text-[11px] text-slate-400 line-clamp-2">{t.snippet || '—'}</p>
                        <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[10px]">
                          <span className={`px-2 py-0.5 rounded border ${CLF_BADGE[t.classification] || CLF_BADGE.Other}`}>
                            {t.classification}
                          </span>
                          {t.classification_needs_review ? (
                            <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-400/30">
                              Review
                            </span>
                          ) : null}
                          {t.resolution_status === 'ambiguous' || t.resolution_status === 'unmatched' || t.resolution_status === 'suggested' ? (
                            <span className="px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-200 border border-rose-400/30">
                              {t.resolution_status}
                            </span>
                          ) : t.linked_prospect ? (
                            <span className="px-1.5 py-0.5 rounded bg-[#2DD8C9]/10 text-[#2DD8C9] border border-[#2DD8C9]/25">
                              {t.linked_prospect.company_name || t.linked_prospect.full_name}
                            </span>
                          ) : null}
                          {t.has_attachments ? (
                            <Paperclip className="w-3 h-3 text-slate-400" aria-label="Has attachments" />
                          ) : null}
                          {t.assigned_to ? (
                            <span className="ml-auto text-slate-400">{t.assigned_to.username}</span>
                          ) : null}
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
              {pagination.total_pages > 1 ? (
                <div className="flex items-center justify-between px-4 py-3 border-t border-white/10 text-xs text-slate-300">
                  <span>Page {pagination.page} of {pagination.total_pages} ({pagination.total})</span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={pagination.page <= 1}
                      onClick={() => setFilters((p) => ({ ...p, page: Math.max(1, p.page - 1) }))}
                      className="px-2.5 py-1 rounded border border-white/15 disabled:opacity-40 cursor-pointer"
                    >
                      Prev
                    </button>
                    <button
                      type="button"
                      disabled={pagination.page >= pagination.total_pages}
                      onClick={() => setFilters((p) => ({ ...p, page: p.page + 1 }))}
                      className="px-2.5 py-1 rounded border border-white/15 disabled:opacity-40 cursor-pointer"
                    >
                      Next
                    </button>
                  </div>
                </div>
              ) : null}
            </div>

            {/* Right Pane: Thread Detail */}
            <div className="lg:col-span-7 rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-4">
              {!selectedId ? (
                <div className="py-16 text-center text-xs text-slate-400 space-y-2">
                  <Mail className="w-7 h-7 mx-auto text-slate-500" aria-hidden="true" />
                  <p>Select a thread from the list to view chronological messages, attachments, and reply controls.</p>
                </div>
              ) : detailState.loading ? (
                <CRMLoadingState label="Loading conversation thread..." />
              ) : detailState.error ? (
                <CRMErrorState title="Could not load thread" message={detailState.error} onRetry={() => loadThread(selectedId)} />
              ) : detailState.data ? (
                <ThreadDetailPane
                  detail={detailState.data}
                  assignees={assignees}
                  busy={busy}
                  reviewClf={reviewClf}
                  setReviewClf={setReviewClf}
                  composerMode={composerMode}
                  setComposerMode={setComposerMode}
                  composerTo={composerTo}
                  setComposerTo={setComposerTo}
                  composerSubject={composerSubject}
                  setComposerSubject={setComposerSubject}
                  composerBody={composerBody}
                  setComposerBody={setComposerBody}
                  onToggleRead={() => handleToggleRead(detailState.data.thread)}
                  onToggleArchive={() => handleToggleArchive(detailState.data.thread)}
                  onAssign={(val) => handleAssign(detailState.data.thread.id, val)}
                  onReviewClf={() => handleReviewClassification(detailState.data.thread.id)}
                  onResolve={(c) => handleResolveCandidate(detailState.data.thread.id, c)}
                  onSubmitComposer={handleSendComposer}
                />
              ) : null}
            </div>
          </div>
        )}

        {/* Manual Reply Logging Modal */}
        {showManualModal ? (
          <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="manual-reply-title">
            <form onSubmit={handleManualLog} className="w-full max-w-lg rounded-2xl border border-white/15 bg-[#0A1E2B] p-5 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h3 id="manual-reply-title" className="text-sm font-semibold text-white">Log External Inbound Reply</h3>
                <button type="button" onClick={() => setShowManualModal(false)} aria-label="Close modal" className="text-slate-400 hover:text-white cursor-pointer">
                  <X className="w-4 h-4" />
                </button>
              </div>
              <p className="text-slate-400">
                Records an external reply safely using the same idempotent pipeline (classification, ambiguity detection, sequence pause-on-reply). Does not connect any live email provider.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 mb-1">Sender Email *</label>
                  <input type="email" required value={manualForm.sender_email} onChange={(e) => setManualForm({ ...manualForm, sender_email: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
                </div>
                <div>
                  <label className="block text-slate-300 mb-1">Sender Name</label>
                  <input type="text" value={manualForm.sender_name} onChange={(e) => setManualForm({ ...manualForm, sender_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
                </div>
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Subject *</label>
                <input type="text" required value={manualForm.subject} onChange={(e) => setManualForm({ ...manualForm, subject: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Provider Message ID (optional, for dedupe)</label>
                <input type="text" value={manualForm.provider_message_id} onChange={(e) => setManualForm({ ...manualForm, provider_message_id: e.target.value })} placeholder="msg-..." className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Reply Body *</label>
                <textarea rows={4} required value={manualForm.body_text} onChange={(e) => setManualForm({ ...manualForm, body_text: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <button type="button" onClick={() => setShowManualModal(false)} className="px-3.5 py-2 rounded-lg border border-white/15 text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Log Reply</button>
              </div>
            </form>
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <CRMLayout
      title="Outreach Inbox"
      subtitle="Inbound replies, reviewable classifications, safe contact resolution, and sequence pause controls."
      breadcrumbs={[
        { label: 'Admin', tabId: 'overview' },
        { label: 'Outreach', tabId: 'outreach:overview' },
        { label: 'Inbox' },
      ]}
      roleLabel={crmProfile?.role_label}
      actions={
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={handleCheckSync}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Check Sync Status
          </button>
          <button
            type="button"
            onClick={loadList}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer"
          >
            <Inbox className="w-3.5 h-3.5" aria-hidden="true" /> Refresh
          </button>
        </div>
      }
      onNavigateTab={onNavigateTab}
    >
      {feedback ? <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} /> : null}
      {renderContent()}
    </CRMLayout>
  );
}

function ThreadDetailPane({
  detail,
  assignees,
  busy,
  reviewClf,
  setReviewClf,
  composerMode,
  setComposerMode,
  composerTo,
  setComposerTo,
  composerSubject,
  setComposerSubject,
  composerBody,
  setComposerBody,
  onToggleRead,
  onToggleArchive,
  onAssign,
  onReviewClf,
  onResolve,
  onSubmitComposer,
}) {
  const { thread, messages, enrollments, outbound_sending_allowed: sendingAllowed } = detail;

  return (
    <div className="space-y-4 text-xs">
      {/* Header + Triage Actions */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/10 pb-3">
        <div className="space-y-1 min-w-0">
          <h3 className="text-base font-bold text-white break-words">{thread.subject || '(No subject)'}</h3>
          <p className="text-slate-400">
            From <span className="text-slate-200">{thread.sender_name ? `${thread.sender_name} <${thread.sender_email}>` : thread.sender_email}</span>
            {' · '}
            {formatDateTime(thread.received_time)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" disabled={busy} onClick={onToggleRead} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-white/15 text-slate-200 hover:border-[#2DD8C9] cursor-pointer">
            {thread.is_unread ? <MailOpen className="w-3.5 h-3.5" /> : <Mail className="w-3.5 h-3.5" />}
            {thread.is_unread ? 'Mark Read' : 'Mark Unread'}
          </button>
          <button type="button" disabled={busy} onClick={onToggleArchive} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-white/15 text-slate-200 hover:border-[#2DD8C9] cursor-pointer">
            {thread.is_archived ? <ArchiveRestore className="w-3.5 h-3.5" /> : <Archive className="w-3.5 h-3.5" />}
            {thread.is_archived ? 'Restore' : 'Archive'}
          </button>
          <select
            aria-label="Assign thread for review"
            value={thread.assigned_to?.id || ''}
            onChange={(e) => onAssign(e.target.value)}
            className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white"
          >
            <option value="">Unassigned</option>
            {assignees.map((u) => <option key={u.id} value={String(u.id)}>Review: {u.username}</option>)}
          </select>
        </div>
      </div>

      {/* Safe Resolution Panel when Ambiguous / Suggested / Unmatched */}
      {thread.resolution_status !== 'linked' ? (
        <div className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-3.5 space-y-2">
          <p className="font-semibold text-white inline-flex items-center gap-1.5">
            <Link2 className="w-3.5 h-3.5 text-amber-300" aria-hidden="true" />
            Safe Contact Resolution Required ({thread.resolution_status})
          </p>
          {(thread.suggested_matches || []).length > 0 ? (
            <ul className="space-y-1.5">
              {thread.suggested_matches.map((cand) => (
                <li key={`${cand.type}-${cand.id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[#031019]/70 border border-white/10 px-3 py-2">
                  <div>
                    <span className="uppercase text-[10px] text-[#2DD8C9] mr-2">{cand.type}</span>
                    <span className="text-white font-medium">{cand.label}</span>
                    <span className="text-slate-400 ml-2">{cand.stage}</span>
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onResolve(cand)}
                    className="px-2.5 py-1 rounded bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer"
                  >
                    Link Here
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-amber-100/90">No matching prospect, lead, or client found for this sender. Review carefully before creating or linking a record.</p>
          )}
        </div>
      ) : (
        <div className="flex flex-wrap gap-2 text-[11px]">
          {thread.linked_prospect ? (
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#2DD8C9]/10 border border-[#2DD8C9]/30 text-[#2DD8C9]">
              <UserCheck className="w-3.5 h-3.5" /> Prospect: {thread.linked_prospect.full_name || thread.linked_prospect.email} ({thread.linked_prospect.stage})
            </span>
          ) : null}
          {thread.linked_lead ? (
            <span className="px-2.5 py-1 rounded-lg bg-white/5 border border-white/15 text-slate-200">
              CRM Lead: {thread.linked_lead.name}
            </span>
          ) : null}
          {thread.linked_client ? (
            <span className="px-2.5 py-1 rounded-lg bg-emerald-500/10 border border-emerald-400/25 text-emerald-200">
              Client: {thread.linked_client.company_name}
            </span>
          ) : null}
        </div>
      )}

      {/* Reviewable Classification Bar */}
      <div className="rounded-xl border border-white/10 bg-[#031019]/70 p-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-slate-400 inline-flex items-center gap-1">
            {thread.classification_source === 'ai' ? <Bot className="w-3.5 h-3.5 text-[#2DD8C9]" /> : <CheckCircle2 className="w-3.5 h-3.5 text-[#2DD8C9]" />}
            Classification ({thread.classification_source}):
          </span>
          <span className={`px-2 py-0.5 rounded border ${CLF_BADGE[thread.classification] || CLF_BADGE.Other}`}>
            {thread.classification}
          </span>
          {thread.classification_needs_review ? (
            <span className="text-amber-300 text-[11px]">Needs human review</span>
          ) : thread.classification_reviewed_by ? (
            <span className="text-slate-400 text-[11px]">Verified by {thread.classification_reviewed_by}</span>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label="Verify or change classification"
            value={reviewClf}
            onChange={(e) => setReviewClf(e.target.value)}
            className="rounded-lg bg-[#0A1E2B] border border-white/15 px-2.5 py-1 text-white"
          >
            {CLASSIFICATIONS.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <button type="button" disabled={busy} onClick={onReviewClf} className="px-3 py-1 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">
            Verify
          </button>
        </div>
      </div>

      {/* Sequence Status */}
      {(enrollments || []).length > 0 ? (
        <div className="rounded-xl border border-white/10 bg-white/[0.02] p-3 space-y-1">
          <p className="text-[11px] font-semibold text-slate-300">Linked Sequences</p>
          {enrollments.map((e) => (
            <p key={e.id} className="text-[11px] text-slate-400">
              <strong className="text-slate-200">{e.sequence_name}</strong>: {e.status}
              {e.stopped_reason ? ` — ${e.stopped_reason}` : ''}
            </p>
          ))}
        </div>
      ) : null}

      {/* Chronological Messages */}
      <div className="space-y-3">
        <p className="text-[11px] font-semibold text-slate-300 uppercase tracking-wide">
          Messages ({messages.length} · Chronological)
        </p>
        {messages.map((m) => (
          <article
            key={m.id}
            className={`rounded-xl border p-3.5 space-y-2 ${
              m.direction === 'inbound'
                ? 'border-white/15 bg-[#031019]'
                : 'border-[#2DD8C9]/30 bg-[#2DD8C9]/5'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <span className="font-semibold text-white">
                {m.direction === 'inbound' ? 'Inbound' : `Outbound (${m.message_kind})`} · {m.sender_name || m.sender_email} → {m.recipient_email}
              </span>
              <span className="text-slate-400">{formatDateTime(m.timestamp)}</span>
            </div>
            <pre className="whitespace-pre-wrap font-sans text-xs text-slate-200 break-words leading-relaxed">{m.body_text || '—'}</pre>
            {(m.attachments_metadata || []).length > 0 ? (
              <div className="flex flex-wrap gap-2 pt-1">
                {m.attachments_metadata.map((a, idx) => (
                  <span
                    key={`${m.id}-att-${idx}`}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] ${
                      a.blocked_risky
                        ? 'border-rose-400/40 bg-rose-500/10 text-rose-200'
                        : 'border-white/15 bg-white/5 text-slate-200'
                    }`}
                    title={a.blocked_risky ? a.risk_reason : 'Safe metadata only — binary not auto-executed or downloaded'}
                  >
                    {a.blocked_risky ? <ShieldAlert className="w-3.5 h-3.5 text-rose-300" /> : <Paperclip className="w-3.5 h-3.5" />}
                    <span>{a.filename}</span>
                    <span className="text-slate-400">({formatBytes(a.size_bytes)})</span>
                    {a.blocked_risky ? <span className="font-semibold">Blocked</span> : null}
                  </span>
                ))}
              </div>
            ) : null}
            {m.direction === 'outbound' ? (
              <p className="text-[11px] text-slate-400">
                Status: <strong className={m.delivery_status === 'suppressed' ? 'text-rose-300' : 'text-amber-300'}>{m.delivery_status}</strong>
                {m.status_evidence ? ` — ${m.status_evidence}` : ''}
              </p>
            ) : null}
          </article>
        ))}
      </div>

      {/* Reply / Forward Composer */}
      <form onSubmit={onSubmitComposer} className="rounded-xl border border-white/10 bg-[#031019]/80 p-3.5 space-y-2.5">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setComposerMode('reply');
              setComposerTo(thread.sender_email || '');
              setComposerSubject(thread.subject?.toLowerCase().startsWith('re:') ? thread.subject : `Re: ${thread.subject || ''}`);
            }}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border cursor-pointer ${
              composerMode === 'reply' ? 'border-[#2DD8C9] bg-[#2DD8C9]/15 text-[#2DD8C9]' : 'border-white/15 text-slate-300'
            }`}
          >
            <Reply className="w-3.5 h-3.5" /> Reply
          </button>
          <button
            type="button"
            onClick={() => {
              setComposerMode('forward');
              setComposerTo('');
              setComposerSubject(thread.subject?.toLowerCase().startsWith('fwd:') ? thread.subject : `Fwd: ${thread.subject || ''}`);
            }}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border cursor-pointer ${
              composerMode === 'forward' ? 'border-[#2DD8C9] bg-[#2DD8C9]/15 text-[#2DD8C9]' : 'border-white/15 text-slate-300'
            }`}
          >
            <Forward className="w-3.5 h-3.5" /> Forward
          </button>
          {!sendingAllowed ? (
            <span className="ml-auto text-[11px] text-amber-300">Live sending paused (records draft only)</span>
          ) : null}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <input type="email" required value={composerTo} onChange={(e) => setComposerTo(e.target.value)} placeholder="Recipient email" aria-label="Recipient email" className="rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-1.5 text-white" />
          <input type="text" required value={composerSubject} onChange={(e) => setComposerSubject(e.target.value)} placeholder="Subject" aria-label="Subject" className="rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-1.5 text-white" />
        </div>
        <textarea rows={3} required value={composerBody} onChange={(e) => setComposerBody(e.target.value)} placeholder={`Write ${composerMode}...`} aria-label={`${composerMode} message body`} className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white" />
        <div className="flex justify-end">
          <button type="submit" disabled={busy} className="px-4 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50">
            {composerMode === 'forward' ? 'Record Forward' : 'Record Reply'}
          </button>
        </div>
      </form>
    </div>
  );
}
