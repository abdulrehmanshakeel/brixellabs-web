import React, { useCallback, useEffect, useState } from 'react';
import {
  Bell,
  CheckCheck,
  ExternalLink,
  RefreshCw,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from './CRMLayout';
import { CRMErrorState, CRMFeedbackBanner, CRMLoadingState } from './CRMStates';
import { formatInquiryDate } from '../../../utils/inquiryUtils';

const SEVERITY_BADGE = {
  info: 'bg-sky-400/15 text-sky-200 border-sky-400/35',
  success: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  warning: 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  error: 'bg-rose-500/20 text-rose-200 border-rose-500/40',
};

export default function CRMNotifications({ onNavigateTab, crmProfile, onUnreadChange }) {
  const [state, setState] = useState({
    loading: true,
    error: null,
    results: [],
    unreadCount: 0,
    timezone: 'Asia/Karachi',
    eventStatus: {},
  });
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [feedback, setFeedback] = useState(null);

  const loadNotifications = useCallback(async () => {
    setState((prev) => ({ ...prev, loading: true, error: null }));
    const res = await apiClient.getCRMNotifications({ unread: unreadOnly ? 'true' : undefined, page_size: 30 });
    if (!res.ok) {
      setState((prev) => ({ ...prev, loading: false, error: res.error || 'Could not load notifications.' }));
      return;
    }
    const unread = res.data.unread_count ?? 0;
    setState({
      loading: false,
      error: null,
      results: res.data.results || [],
      unreadCount: unread,
      timezone: res.data.timezone || 'Asia/Karachi',
      eventStatus: res.data.event_status || {},
    });
    onUnreadChange?.(unread);
  }, [unreadOnly, onUnreadChange]);

  useEffect(() => {
    loadNotifications();
  }, [loadNotifications]);

  const handleMarkRead = async (notif) => {
    const res = await apiClient.markCRMNotificationRead(notif.id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not mark notification as read.' });
      return;
    }
    setState((prev) => ({
      ...prev,
      unreadCount: res.data.unread_count,
      results: prev.results.map((n) => (n.id === notif.id ? { ...n, is_read: true } : n)),
    }));
    onUnreadChange?.(res.data.unread_count);
  };

  const handleMarkAllRead = async () => {
    const res = await apiClient.markAllCRMNotificationsRead();
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not mark all notifications as read.' });
      return;
    }
    setFeedback({ type: 'success', message: `Marked ${res.data.marked_read} notification(s) as read.` });
    loadNotifications();
  };

  const openLink = async (notif) => {
    if (!notif.is_read) await handleMarkRead(notif);
    if (notif.link_path && notif.link_path.startsWith('/admin') && !notif.link_path.startsWith('//')) {
      window.location.href = notif.link_path;
    }
  };

  return (
    <CRMLayout
      title="Notifications"
      subtitle={`In-app alerts scoped strictly to your account (${state.timezone}).`}
      breadcrumbs={[{ label: 'Admin', tabId: 'overview' }, { label: 'CRM', tabId: 'crm:overview' }, { label: 'Notifications' }]}
      roleLabel={crmProfile?.role_label || null}
      actions={
        <>
          <button type="button" onClick={loadNotifications} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs cursor-pointer"><RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} /><span>Refresh</span></button>
          <button type="button" disabled={state.unreadCount === 0} onClick={handleMarkAllRead} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer disabled:opacity-40"><CheckCheck className="w-3.5 h-3.5" /><span>Mark All Read ({state.unreadCount})</span></button>
        </>
      }
      onNavigateTab={onNavigateTab}
    >
      <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />

      <div className="flex flex-wrap items-center gap-2 text-xs">
        <button type="button" onClick={() => setUnreadOnly(false)} className={`px-3 py-1.5 rounded-lg font-semibold cursor-pointer ${!unreadOnly ? 'bg-[#2DD8C9] text-[#0A1E2B]' : 'bg-white/5 border border-white/15 text-slate-200'}`}>All</button>
        <button type="button" onClick={() => setUnreadOnly(true)} className={`px-3 py-1.5 rounded-lg font-semibold cursor-pointer ${unreadOnly ? 'bg-[#2DD8C9] text-[#0A1E2B]' : 'bg-white/5 border border-white/15 text-slate-200'}`}>Unread ({state.unreadCount})</button>
      </div>

      <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
        {state.loading ? (
          <div className="p-6"><CRMLoadingState label="Loading notifications..." /></div>
        ) : state.error ? (
          <div className="p-6"><CRMErrorState message={state.error} onRetry={loadNotifications} /></div>
        ) : state.results.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <Bell className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
            <h3 className="text-sm font-semibold text-white">{unreadOnly ? 'All caught up' : 'No notifications yet'}</h3>
            <p className="text-xs text-slate-400">Real in-app alerts appear here when events occur — no fake placeholder events are created.</p>
          </div>
        ) : (
          <ul className="divide-y divide-white/[0.06] text-xs">
            {state.results.map((n) => (
              <li key={n.id} className={`p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${!n.is_read ? 'bg-[#2DD8C9]/[0.05]' : ''}`}>
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {!n.is_read ? <span className="w-2 h-2 rounded-full bg-[#2DD8C9] shrink-0" aria-label="Unread" /> : null}
                    <span className="font-semibold text-white">{n.title}</span>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${SEVERITY_BADGE[n.severity] || SEVERITY_BADGE.info}`}>{n.event_label}</span>
                  </div>
                  {n.message ? <p className="text-slate-300">{n.message}</p> : null}
                  <div className="text-[10px] font-mono text-slate-400">{formatInquiryDate(n.created_at)}</div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  {n.link_path ? (
                    <button type="button" onClick={() => openLink(n)} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[#2DD8C9]/40 text-[#2DD8C9] hover:bg-[#2DD8C9]/10 cursor-pointer"><span>Open</span><ExternalLink className="w-3 h-3" /></button>
                  ) : null}
                  {!n.is_read ? (
                    <button type="button" onClick={() => handleMarkRead(n)} className="px-2.5 py-1.5 rounded-lg border border-white/15 text-slate-200 hover:border-[#2DD8C9] cursor-pointer">Mark Read</button>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      {Object.keys(state.eventStatus).length > 0 ? (
        <section aria-label="Notification event coverage" className="rounded-xl border border-white/10 bg-[#031019]/70 p-4 space-y-2 text-xs">
          <h3 className="font-semibold uppercase tracking-wider text-slate-400">Event Sources (Honest Status)</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {Object.entries(state.eventStatus).map(([key, info]) => (
              <div key={key} className="rounded-lg border border-white/10 bg-[#0A1E2B]/60 px-3 py-2 flex items-start justify-between gap-2">
                <div>
                  <div className="font-mono text-[11px] text-white">{key}</div>
                  <div className="text-[10px] text-slate-400">{info.note}</div>
                </div>
                <span className={`px-1.5 py-0.5 rounded text-[10px] font-semibold shrink-0 ${info.live ? 'bg-emerald-500/20 text-emerald-200' : 'bg-white/10 text-slate-300'}`}>{info.live ? 'Live' : 'Pending'}</span>
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </CRMLayout>
  );
}
