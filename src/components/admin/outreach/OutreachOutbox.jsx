import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Ban,
  CalendarClock,
  CheckCircle2,
  FlaskConical,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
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

const TABS = [
  { key: 'drafts', label: 'Drafts' },
  { key: 'scheduled', label: 'Scheduled' },
  { key: 'sending', label: 'Sending' },
  { key: 'sent', label: 'Sent' },
  { key: 'failed', label: 'Failed' },
  { key: 'delivery_issues', label: 'Delivery Issues' },
];

const TZ_OPTIONS = [
  'Asia/Karachi',
  'UTC',
  'America/New_York',
  'America/Los_Angeles',
  'Europe/London',
  'Europe/Berlin',
  'Asia/Dubai',
];

const STATUS_BADGE = {
  draft: 'bg-white/10 text-slate-200 border-white/15',
  scheduled: 'bg-sky-500/15 text-sky-300 border-sky-400/35',
  queued: 'bg-indigo-500/15 text-indigo-200 border-indigo-400/35',
  sending: 'bg-cyan-500/15 text-cyan-200 border-cyan-400/35',
  accepted: 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35',
  delivered: 'bg-emerald-500/15 text-emerald-300 border-emerald-400/35',
  opened: 'bg-emerald-500/20 text-emerald-200 border-emerald-400/40',
  replied: 'bg-emerald-500/25 text-emerald-100 border-emerald-300/45',
  failed: 'bg-rose-500/15 text-rose-300 border-rose-400/35',
  cancelled: 'bg-slate-500/20 text-slate-300 border-white/15',
  soft_bounced: 'bg-amber-500/15 text-amber-300 border-amber-400/35',
  bounced: 'bg-rose-500/20 text-rose-200 border-rose-400/45',
  complained: 'bg-rose-600/25 text-rose-100 border-rose-400/50',
  suppressed: 'bg-rose-500/20 text-rose-200 border-rose-400/40',
  not_configured: 'bg-amber-500/15 text-amber-200 border-amber-400/35',
};

function fmtTime(iso, tz) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  try {
    return d.toLocaleString(undefined, { timeZone: tz || 'Asia/Karachi', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  } catch {
    return d.toLocaleString();
  }
}

export default function OutreachOutbox({ onNavigateTab, crmProfile, showToast }) {
  const [tab, setTab] = useState('drafts');
  const [q, setQ] = useState('');
  const [searchInput, setSearchInput] = useState('');
  const [page, setPage] = useState(1);
  const [listState, setListState] = useState({ loading: true, error: null, status: null, data: null });
  const [detail, setDetail] = useState({ open: false, loading: false, error: null, data: null });
  const [feedback, setFeedback] = useState(null);
  const [busy, setBusy] = useState(false);

  // Create / edit draft modal
  const [showDraftModal, setShowDraftModal] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [draftForm, setDraftForm] = useState({
    recipient_email: '',
    sender_email: '',
    subject: '',
    body_text: '',
    test_mode: false,
  });

  // Schedule & send confirmation inside drawer
  const [scheduleAt, setScheduleAt] = useState('');
  const [scheduleTz, setScheduleTz] = useState('Asia/Karachi');
  const [confirmRealModal, setConfirmRealModal] = useState(null);
  const [confirmChecked, setConfirmChecked] = useState(false);

  const seqRef = useRef(0);

  const loadList = useCallback(async () => {
    const seq = ++seqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    const res = await apiClient.getOutreachOutbox({ tab, q, page, page_size: 20 });
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setListState({
        loading: false,
        error: res.networkError ? 'Cannot reach Django API server.' : res.error || 'Failed to load Outbox.',
        status: res.status || (res.networkError ? 0 : 500),
        data: null,
      });
      return;
    }
    setListState({ loading: false, error: null, status: 200, data: res.data });
  }, [tab, q, page]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  const openDetail = useCallback(async (id) => {
    setDetail({ open: true, loading: true, error: null, data: null });
    const res = await apiClient.getOutreachOutboxDetail(id);
    if (!res.ok) {
      setDetail({ open: true, loading: false, error: res.error || 'Could not load message.', data: null });
      return;
    }
    const m = res.data.message;
    setDetail({ open: true, loading: false, error: null, data: m });
    setScheduleTz(m.schedule_timezone || 'Asia/Karachi');
    setScheduleAt(m.scheduled_for ? m.scheduled_for.slice(0, 16) : '');
  }, []);

  const openNewDraft = () => {
    setEditingId(null);
    setDraftForm({ recipient_email: '', sender_email: '', subject: '', body_text: '', test_mode: false });
    setShowDraftModal(true);
  };

  const openEditDraft = (m) => {
    setEditingId(m.id);
    setDraftForm({
      recipient_email: m.recipient_email || '',
      sender_email: m.sender_email || '',
      subject: m.subject || '',
      body_text: m.body_text || '',
      test_mode: Boolean(m.test_mode),
    });
    setShowDraftModal(true);
  };

  const handleSaveDraft = async (e) => {
    e.preventDefault();
    setBusy(true);
    const res = editingId
      ? await apiClient.updateOutreachDraft(editingId, draftForm)
      : await apiClient.createOutreachDraft(draftForm);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not save draft.' });
      return;
    }
    setShowDraftModal(false);
    showToast?.(editingId ? 'Draft updated.' : 'Draft saved.', 'success');
    loadList();
    if (res.data?.message?.id) openDetail(res.data.message.id);
  };

  const handleSchedule = async (e) => {
    e.preventDefault();
    if (!detail.data || !scheduleAt) return;
    setBusy(true);
    const res = await apiClient.scheduleOutreachMessage(detail.data.id, {
      scheduled_for: scheduleAt,
      timezone: scheduleTz,
    });
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not schedule message.' });
      return;
    }
    setFeedback({ type: 'success', message: `Scheduled for ${fmtTime(res.data.message.scheduled_for, scheduleTz)} (${scheduleTz}).` });
    loadList();
    openDetail(detail.data.id);
  };

  const handleCancel = async (m) => {
    if (!window.confirm('Cancel this message before send?')) return;
    setBusy(true);
    const res = await apiClient.cancelOutreachMessage(m.id, 'Cancelled from Outbox UI.');
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not cancel message.' });
      return;
    }
    setFeedback({ type: 'info', message: 'Message cancelled before send.' });
    loadList();
    openDetail(m.id);
  };

  const handleTestSend = async (m) => {
    setBusy(true);
    const res = await apiClient.sendOutreachMessage(m.id, { test_mode: true });
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Test send blocked.' });
      return;
    }
    setFeedback({ type: res.data.sent_live ? 'success' : 'info', message: res.data.detail });
    loadList();
    openDetail(m.id);
  };

  const handleConfirmedRealSend = async () => {
    if (!confirmRealModal || !confirmChecked) return;
    setBusy(true);
    const res = await apiClient.sendOutreachMessage(confirmRealModal.id, {
      test_mode: false,
      confirm_real_send: true,
    });
    setBusy(false);
    setConfirmRealModal(null);
    setConfirmChecked(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Send blocked.' });
      return;
    }
    setFeedback({ type: res.data.sent_live ? 'success' : 'info', message: res.data.detail });
    loadList();
    openDetail(res.data.message.id);
  };

  const handleRetry = async (m) => {
    setBusy(true);
    const res = await apiClient.retryOutreachMessage(m.id);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Retry blocked.' });
      return;
    }
    setFeedback({ type: 'info', message: res.data.detail });
    loadList();
    openDetail(m.id);
  };

  const renderBody = () => {
    if (listState.loading && !listState.data) return <CRMLoadingState label="Loading Outreach Outbox..." />;
    if (listState.status === 401 || listState.status === 403) {
      return <CRMUnauthorizedState statusCode={listState.status} message={listState.error || 'Access denied.'} onGoBack={() => onNavigateTab?.('outreach:overview')} />;
    }
    if (listState.error) return <CRMErrorState title="Unable to load Outbox" message={listState.error} onRetry={loadList} />;

    const data = listState.data;
    const rows = data.results || [];
    const counts = data.counts || {};
    const readiness = data.readiness || {};
    const pagination = data.pagination || { page: 1, total_pages: 1, total: 0 };

    return (
      <div className="space-y-4">
        {/* Safe Sending / Test Mode Banner */}
        <section className="rounded-2xl border border-amber-400/35 bg-amber-500/10 p-4 text-xs flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-start gap-2 text-amber-100">
            <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <p className="font-semibold text-white">
                {readiness.live_sending_enabled ? 'Live Sending Kill-Switch ON' : 'Live Outreach Sending Paused (Safe Default)'}
              </p>
              <p className="text-amber-100/90 mt-0.5">
                {readiness.test_inbox_configured
                  ? `Test Mode routes strictly to ${readiness.test_inbox_email}.`
                  : 'Test Mode inbox not set yet (OUTREACH_TEST_INBOX env var). Real sends require explicit confirmation & approved provider.'}
              </p>
            </div>
          </div>
          <span className="text-[11px] text-slate-300">Default TZ: <strong className="text-white">{readiness.default_timezone}</strong></span>
        </section>

        {/* 6 Outbox Tabs + Search */}
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-4 space-y-3 text-xs">
          <div className="flex flex-wrap gap-2">
            {TABS.map((t) => (
              <button
                key={t.key}
                type="button"
                onClick={() => { setTab(t.key); setPage(1); }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border font-medium cursor-pointer ${
                  tab === t.key
                    ? 'border-[#2DD8C9] bg-[#2DD8C9]/15 text-[#2DD8C9]'
                    : 'border-white/10 bg-white/[0.03] text-slate-300 hover:border-white/25'
                }`}
              >
                <span>{t.label}</span>
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-black/30 text-slate-200">{counts[t.key] || 0}</span>
              </button>
            ))}
          </div>

          <form onSubmit={(e) => { e.preventDefault(); setQ(searchInput.trim()); setPage(1); }} className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search recipient, subject, sender, campaign..."
              aria-label="Search outbox"
              className="w-full rounded-lg bg-[#031019] border border-white/15 pl-8 pr-3 py-2 text-white placeholder-slate-500"
            />
          </form>
        </section>

        {/* Outbox Table */}
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] overflow-hidden text-xs">
          {rows.length === 0 ? (
            <div className="py-12 px-6 text-center space-y-2">
              <Send className="w-7 h-7 text-[#2DD8C9]/60 mx-auto" aria-hidden="true" />
              <p className="text-sm font-semibold text-white">No messages in {TABS.find((t) => t.key === tab)?.label}</p>
              <p className="text-slate-400">Drafts, scheduled sends, and delivery outcomes appear here from real database records only.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead className="bg-[#031019] text-slate-400 border-b border-white/10">
                  <tr>
                    <th className="py-3 px-4 font-semibold">Recipient</th>
                    <th className="py-3 px-4 font-semibold">Subject</th>
                    <th className="py-3 px-4 font-semibold">Sender</th>
                    <th className="py-3 px-4 font-semibold">Campaign / Sequence</th>
                    <th className="py-3 px-4 font-semibold">Schedule / Sent Time</th>
                    <th className="py-3 px-4 font-semibold">Provider Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {rows.map((m) => (
                    <tr key={m.id} onClick={() => openDetail(m.id)} className="hover:bg-white/[0.03] cursor-pointer">
                      <td className="py-3 px-4 text-white">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate max-w-[200px]">{m.recipient_email}</span>
                          {m.test_mode ? <span className="text-[10px] px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-200">TEST</span> : null}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-slate-200 max-w-[240px] truncate">{m.subject}</td>
                      <td className="py-3 px-4 text-slate-300 truncate max-w-[160px]">{m.sender_email || '—'}</td>
                      <td className="py-3 px-4 text-slate-300">
                        {m.campaign_name || m.sequence_name ? (
                          <span>{m.campaign_name || '—'}{m.sequence_name ? ` · ${m.sequence_name}` : ''}</span>
                        ) : '—'}
                      </td>
                      <td className="py-3 px-4 text-slate-300 whitespace-nowrap">
                        {m.sent_at
                          ? `Sent ${fmtTime(m.sent_at, m.schedule_timezone)}`
                          : m.scheduled_for
                          ? `Sched ${fmtTime(m.scheduled_for, m.schedule_timezone)} (${m.schedule_timezone})`
                          : `Draft ${fmtTime(m.created_at, m.schedule_timezone)}`}
                      </td>
                      <td className="py-3 px-4">
                        <span className={`px-2 py-0.5 rounded border text-[11px] ${STATUS_BADGE[m.delivery_status] || STATUS_BADGE.draft}`}>
                          {m.delivery_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {pagination.total_pages > 1 ? (
            <div className="flex items-center justify-between px-4 py-3 border-t border-white/10 text-slate-300">
              <span>Page {pagination.page} of {pagination.total_pages} ({pagination.total})</span>
              <div className="flex gap-2">
                <button type="button" disabled={pagination.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="px-2.5 py-1 rounded border border-white/15 disabled:opacity-40 cursor-pointer">Prev</button>
                <button type="button" disabled={pagination.page >= pagination.total_pages} onClick={() => setPage((p) => p + 1)} className="px-2.5 py-1 rounded border border-white/15 disabled:opacity-40 cursor-pointer">Next</button>
              </div>
            </div>
          ) : null}
        </section>

        {/* Message Detail Drawer */}
        {detail.open ? (
          <div className="fixed inset-0 z-50 bg-black/70 flex justify-end" role="dialog" aria-modal="true" aria-label="Outbox message detail">
            <div className="w-full max-w-xl bg-[#031019] border-l border-white/15 h-full overflow-y-auto p-5 space-y-4 text-xs">
              <div className="flex items-center justify-between border-b border-white/10 pb-3">
                <h3 className="text-base font-bold text-white">Outbox Message Detail</h3>
                <button type="button" onClick={() => setDetail({ open: false, loading: false, error: null, data: null })} aria-label="Close" className="text-slate-400 hover:text-white cursor-pointer">
                  <X className="w-4 h-4" />
                </button>
              </div>
              {detail.loading ? (
                <CRMLoadingState label="Loading message..." />
              ) : detail.error ? (
                <CRMErrorState message={detail.error} />
              ) : detail.data ? (
                <>
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className={`px-2 py-0.5 rounded border text-[11px] ${STATUS_BADGE[detail.data.delivery_status] || STATUS_BADGE.draft}`}>
                        {detail.data.delivery_status}
                      </span>
                      <span className="text-slate-400">Provider: <strong className="text-white">{detail.data.provider}</strong></span>
                    </div>
                    <p className="text-sm font-semibold text-white">{detail.data.subject}</p>
                    <p className="text-slate-300">To: <span className="text-white">{detail.data.recipient_email}</span></p>
                    <p className="text-slate-300">From: <span className="text-white">{detail.data.sender_email}</span></p>
                    {detail.data.status_evidence ? <p className="text-amber-200">{detail.data.status_evidence}</p> : null}
                    <pre className="mt-2 whitespace-pre-wrap font-sans bg-[#031019] border border-white/10 rounded-lg p-3 text-slate-200 leading-relaxed">{detail.data.body_text}</pre>
                  </div>

                  {/* Actions */}
                  {data.can_write ? (
                    <div className="flex flex-wrap gap-2">
                      {detail.data.can_edit ? (
                        <button type="button" onClick={() => openEditDraft(detail.data)} className="px-3 py-1.5 rounded-lg border border-white/15 text-white hover:border-[#2DD8C9] cursor-pointer">
                          Edit Draft
                        </button>
                      ) : null}
                      {detail.data.can_cancel ? (
                        <button type="button" disabled={busy} onClick={() => handleCancel(detail.data)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-rose-400/35 text-rose-200 hover:bg-rose-500/10 cursor-pointer">
                          <Ban className="w-3.5 h-3.5" /> Cancel Before Send
                        </button>
                      ) : null}
                      {detail.data.can_edit ? (
                        <>
                          <button type="button" disabled={busy} onClick={() => handleTestSend(detail.data)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-indigo-400/40 bg-indigo-500/15 text-indigo-200 cursor-pointer">
                            <FlaskConical className="w-3.5 h-3.5" /> Send to Test Inbox
                          </button>
                          <button type="button" disabled={busy} onClick={() => { setConfirmChecked(false); setConfirmRealModal(detail.data); }} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">
                            <Send className="w-3.5 h-3.5" /> Approve & Send
                          </button>
                        </>
                      ) : null}
                      {detail.data.can_retry ? (
                        <button type="button" disabled={busy} onClick={() => handleRetry(detail.data)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-500/20 border border-amber-400/40 text-amber-200 font-semibold cursor-pointer">
                          <RotateCcw className="w-3.5 h-3.5" /> Retry Temporary Failure ({detail.data.retry_count}/{detail.data.max_retries})
                        </button>
                      ) : null}
                    </div>
                  ) : null}

                  {/* Schedule / Reschedule */}
                  {data.can_write && detail.data.can_edit ? (
                    <form onSubmit={handleSchedule} className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2.5">
                      <p className="font-semibold text-white inline-flex items-center gap-1.5"><CalendarClock className="w-3.5 h-3.5 text-[#2DD8C9]" /> Schedule / Reschedule</p>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <input type="datetime-local" required value={scheduleAt} onChange={(e) => setScheduleAt(e.target.value)} aria-label="Schedule date and time" className="rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white" />
                        <select value={scheduleTz} onChange={(e) => setScheduleTz(e.target.value)} aria-label="Timezone" className="rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white">
                          {TZ_OPTIONS.map((tz) => <option key={tz} value={tz}>{tz}</option>)}
                        </select>
                      </div>
                      <div className="flex justify-end">
                        <button type="submit" disabled={busy} className="px-3.5 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Save Schedule</button>
                      </div>
                    </form>
                  ) : null}

                  {/* Attempt History */}
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                    <p className="font-semibold text-white">Send & Status History ({detail.data.send_attempts?.length || 0})</p>
                    {(detail.data.send_attempts || []).length === 0 ? (
                      <p className="text-slate-400">No send attempts recorded yet.</p>
                    ) : (
                      <ul className="divide-y divide-white/[0.06]">
                        {detail.data.send_attempts.map((a, i) => (
                          <li key={i} className="py-1.5 text-slate-300">
                            <strong className="text-white">{a.outcome}</strong>
                            {a.mode ? ` (${a.mode})` : ''}
                            {a.routed_to ? ` → ${a.routed_to}` : ''}
                            {a.error ? ` — ${a.error}` : ''}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              ) : null}
            </div>
          </div>
        ) : null}

        {/* Create / Edit Draft Modal */}
        {showDraftModal ? (
          <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label={editingId ? 'Edit Draft' : 'New Draft'}>
            <form onSubmit={handleSaveDraft} className="w-full max-w-lg rounded-2xl border border-white/15 bg-[#0A1E2B] p-5 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-white">{editingId ? 'Edit Outbox Draft' : 'Create Outbox Draft'}</h3>
                <button type="button" onClick={() => setShowDraftModal(false)} aria-label="Close" className="text-slate-400 hover:text-white cursor-pointer"><X className="w-4 h-4" /></button>
              </div>
              <div><label className="block text-slate-300 mb-1">Recipient Email *</label><input type="email" required value={draftForm.recipient_email} onChange={(e) => setDraftForm({ ...draftForm, recipient_email: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="block text-slate-300 mb-1">Subject *</label><input type="text" required value={draftForm.subject} onChange={(e) => setDraftForm({ ...draftForm, subject: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="block text-slate-300 mb-1">Body *</label><textarea rows={5} required value={draftForm.body_text} onChange={(e) => setDraftForm({ ...draftForm, body_text: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <label className="inline-flex items-center gap-2 text-slate-200 cursor-pointer">
                <input type="checkbox" checked={Boolean(draftForm.test_mode)} onChange={(e) => setDraftForm({ ...draftForm, test_mode: e.target.checked })} />
                Mark as Test Mode (routes only to configured test inbox)
              </label>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setShowDraftModal(false)} className="px-3.5 py-2 rounded-lg border border-white/15 text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Save Draft</button>
              </div>
            </form>
          </div>
        ) : null}

        {/* Explicit Real-Send Confirmation Modal */}
        {confirmRealModal ? (
          <div className="fixed inset-0 z-[60] bg-black/80 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Confirm real send">
            <div className="w-full max-w-md rounded-2xl border border-amber-400/40 bg-[#0A1E2B] p-5 space-y-3 text-xs">
              <h3 className="text-sm font-bold text-white inline-flex items-center gap-2"><CheckCircle2 className="w-4 h-4 text-[#2DD8C9]" /> Confirm Approved Single Send</h3>
              <p className="text-slate-300">Recipient: <strong className="text-white">{confirmRealModal.recipient_email}</strong></p>
              <p className="text-slate-300">Subject: <strong className="text-white">{confirmRealModal.subject}</strong></p>
              <label className="flex items-start gap-2 text-amber-100 cursor-pointer pt-1">
                <input type="checkbox" checked={confirmChecked} onChange={(e) => setConfirmChecked(e.target.checked)} className="mt-0.5" />
                <span>I confirm this message is approved for sending. (If live sending is OFF / provider unapproved, it will safely record <code>not_configured</code>.)</span>
              </label>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setConfirmRealModal(null)} className="px-3.5 py-2 rounded-lg border border-white/15 text-slate-300 cursor-pointer">Cancel</button>
                <button type="button" disabled={!confirmChecked || busy} onClick={handleConfirmedRealSend} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-40">Confirm & Send</button>
              </div>
            </div>
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <CRMLayout
      title="Outreach Outbox"
      subtitle="Drafts, scheduled sends, test-mode routing, safe retries, and provider-reported delivery status."
      breadcrumbs={[
        { label: 'Admin', tabId: 'overview' },
        { label: 'Outreach', tabId: 'outreach:overview' },
        { label: 'Outbox' },
      ]}
      roleLabel={crmProfile?.role_label}
      actions={
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={openNewDraft} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer">
            <Plus className="w-3.5 h-3.5" aria-hidden="true" /> New Draft
          </button>
          <button type="button" onClick={loadList} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer">
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Refresh
          </button>
        </div>
      }
      onNavigateTab={onNavigateTab}
    >
      {feedback ? <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} /> : null}
      {renderBody()}
    </CRMLayout>
  );
}
