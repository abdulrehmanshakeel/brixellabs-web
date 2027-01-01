import React, { useCallback, useEffect, useState } from 'react';
import { Linkedin, Mail, MessageCircle, MessageSquare, Phone, Plus, RefreshCw } from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from '../crm/CRMLayout';
import { CRMErrorState, CRMFeedbackBanner, CRMLoadingState, CRMUnauthorizedState } from '../crm/CRMStates';

const CHANNEL_ICON = {
  email: Mail,
  linkedin: Linkedin,
  whatsapp: MessageCircle,
  sms: MessageSquare,
  call: Phone,
};

export default function OutreachTimeline({ onNavigateTab, crmProfile, showToast }) {
  const [filter, setFilter] = useState('all');
  const [state, setState] = useState({ loading: true, error: null, status: null, channels: {}, results: [], canWrite: false });
  const [form, setForm] = useState({ channel: 'linkedin', direction: 'outbound', summary: '', notes: '', external_url: '', template_name: '' });
  const [feedback, setFeedback] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setState((p) => ({ ...p, loading: true, error: null, status: null }));
    const res = await apiClient.getOutreachTimeline({ channel: filter });
    if (!res.ok) {
      setState({ loading: false, error: res.error || 'Failed to load timeline.', status: res.status || 500, channels: {}, results: [], canWrite: false });
      return;
    }
    setState({
      loading: false,
      error: null,
      status: 200,
      channels: res.data.channels || {},
      results: res.data.results || [],
      canWrite: Boolean(res.data.can_write),
    });
  }, [filter]);

  useEffect(() => {
    load();
  }, [load]);

  const handleLog = async (e) => {
    e.preventDefault();
    setBusy(true);
    const res = await apiClient.logOutreachChannelActivity({ ...form, mode: 'manual' });
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not log activity.' });
      return;
    }
    setForm({ ...form, summary: '', notes: '', external_url: '', template_name: '' });
    showToast?.('Activity logged on timeline.', 'success');
    load();
  };

  const renderContent = () => {
    if (state.loading) return <CRMLoadingState label="Loading multichannel timeline..." />;
    if (state.status === 401 || state.status === 403) {
      return <CRMUnauthorizedState statusCode={state.status} message={state.error || 'Access denied.'} onGoBack={() => onNavigateTab?.('outreach:overview')} />;
    }
    if (state.error) return <CRMErrorState title="Unable to load timeline" message={state.error} onRetry={load} />;

    return (
      <div className="space-y-4 text-xs">
        {/* Channel Readiness Cards */}
        <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {Object.values(state.channels).map((ch) => {
            const Icon = CHANNEL_ICON[ch.channel] || Mail;
            return (
              <div key={ch.channel} className="rounded-xl border border-white/10 bg-[#0A1E2B] p-3.5 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-white font-semibold"><Icon className="w-4 h-4 text-[#2DD8C9]" /> {ch.label}</span>
                  <span className={`px-1.5 py-0.5 rounded text-[10px] ${ch.api_configured ? 'bg-emerald-500/15 text-emerald-300' : 'bg-amber-500/15 text-amber-200'}`}>
                    {ch.status === 'manual_only' ? 'Manual Only' : ch.api_configured ? 'Connected' : 'Not Configured'}
                  </span>
                </div>
                <p className="text-[10px] text-slate-400 leading-snug">{ch.policy}</p>
              </div>
            );
          })}
        </section>

        {/* Quick Manual Activity Logger */}
        {state.canWrite ? (
          <form onSubmit={handleLog} className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-4 space-y-3">
            <h3 className="text-sm font-semibold text-white inline-flex items-center gap-1.5"><Plus className="w-4 h-4 text-[#2DD8C9]" /> Log Manual Channel Activity / Reminder</h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <select value={form.channel} onChange={(e) => setForm({ ...form, channel: e.target.value })} className="rounded bg-[#031019] border border-white/15 px-3 py-2 text-white">
                <option value="linkedin">LinkedIn (Manual Only)</option>
                <option value="call">Phone Call (Manual Log)</option>
                <option value="whatsapp">WhatsApp (Manual Log)</option>
                <option value="sms">SMS (Manual Log)</option>
                <option value="email">Email (Manual Note)</option>
              </select>
              <select value={form.direction} onChange={(e) => setForm({ ...form, direction: e.target.value })} className="rounded bg-[#031019] border border-white/15 px-3 py-2 text-white">
                <option value="outbound">Outbound</option>
                <option value="inbound">Inbound</option>
                <option value="internal">Internal Reminder</option>
              </select>
              <input type="text" required value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })} placeholder="Summary (e.g. Sent LinkedIn note)" className="rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <input type="url" value={form.external_url} onChange={(e) => setForm({ ...form, external_url: e.target.value })} placeholder="Optional https:// link (e.g. LinkedIn profile)" className="rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              <input type="text" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder="Notes / call outcome..." className="rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </div>
            <div className="flex justify-end"><button type="submit" disabled={busy} className="px-4 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Log Activity</button></div>
          </form>
        ) : null}

        {/* Channel Filter Tabs */}
        <div className="flex flex-wrap gap-2">
          {['all', 'email', 'linkedin', 'whatsapp', 'sms', 'call'].map((c) => (
            <button key={c} type="button" onClick={() => setFilter(c)} className={`px-3 py-1 rounded-lg border capitalize cursor-pointer ${filter === c ? 'border-[#2DD8C9] bg-[#2DD8C9]/15 text-[#2DD8C9]' : 'border-white/15 text-slate-300'}`}>{c}</button>
          ))}
        </div>

        {/* Unified Chronological Timeline */}
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-4">
          {state.results.length === 0 ? (
            <p className="py-10 text-center text-slate-400">No multichannel activities recorded yet.</p>
          ) : (
            <ul className="divide-y divide-white/[0.06]">
              {state.results.map((item) => {
                const Icon = CHANNEL_ICON[item.channel] || Mail;
                return (
                  <li key={`${item.source_model}-${item.id}`} className="py-3 flex items-start gap-3">
                    <span className="p-2 rounded-lg bg-[#031019] border border-white/10 text-[#2DD8C9]"><Icon className="w-4 h-4" /></span>
                    <div className="flex-1 min-w-0">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="text-white font-semibold">{item.summary}</p>
                        <span className="text-[11px] text-slate-400">{new Date(item.timestamp).toLocaleString()}</span>
                      </div>
                      <p className="text-[11px] text-slate-400 capitalize">{item.channel} · {item.direction} · Status: <span className="text-[#2DD8C9]">{item.status}</span> · Owner: {item.owner}</p>
                      {item.notes ? <p className="text-slate-300 mt-1">{item.notes}</p> : null}
                      {item.external_url ? <a href={item.external_url} target="_blank" rel="noopener noreferrer" className="text-[#2DD8C9] underline text-[11px] mt-0.5 inline-block">{item.external_url}</a> : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>
    );
  };

  return (
    <CRMLayout
      title="Tasks / Follow-ups & Multichannel Timeline"
      subtitle="Unified timeline across Email, LinkedIn (manual), WhatsApp, SMS, and Calls with honest provider status."
      breadcrumbs={[
        { label: 'Admin', tabId: 'overview' },
        { label: 'Outreach', tabId: 'outreach:overview' },
        { label: 'Tasks / Follow-ups' },
      ]}
      roleLabel={crmProfile?.role_label}
      actions={<button type="button" onClick={load} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer"><RefreshCw className="w-3.5 h-3.5" /> Refresh</button>}
      onNavigateTab={onNavigateTab}
    >
      {feedback ? <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} /> : null}
      {renderContent()}
    </CRMLayout>
  );
}
