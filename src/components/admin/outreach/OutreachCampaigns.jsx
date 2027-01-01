import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  BarChart3,
  CheckCircle2,
  FlaskConical,
  Megaphone,
  Pause,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  Square,
  Users,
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

const STATUS_BADGE = {
  Draft: 'bg-white/10 text-slate-200 border-white/15',
  'Pending Approval': 'bg-amber-500/15 text-amber-200 border-amber-400/35',
  Approved: 'bg-sky-500/15 text-sky-300 border-sky-400/35',
  Active: 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/40',
  Paused: 'bg-amber-500/15 text-amber-300 border-amber-400/35',
  Stopped: 'bg-rose-500/15 text-rose-300 border-rose-400/35',
  Completed: 'bg-emerald-500/15 text-emerald-300 border-emerald-400/35',
  Archived: 'bg-slate-500/20 text-slate-300 border-white/15',
};

const TZ_OPTIONS = ['Asia/Karachi', 'UTC', 'America/New_York', 'Europe/London', 'Asia/Dubai'];

const EMPTY_FORM = {
  name: '',
  objective: '',
  sender_name: 'BrixelLabs Engineering',
  sender_email: '',
  subject_template: 'Quick question about {{ company_name }}',
  body_template: 'Hi {{ first_name }},\n\nNoticed {{ company_name }} is scaling — open to a quick chat about {{ service_fit }}?\n\nBest,\nBrixelLabs',
  daily_send_cap: 25,
  per_account_rate_per_hour: 15,
  send_window_start: 9,
  send_window_end: 18,
  timezone: 'Asia/Karachi',
  track_opens: false,
  track_clicks: false,
  audience_stage: 'New Prospect',
  audience_country: '',
  audience_service_fit: '',
};

export default function OutreachCampaigns({ onNavigateTab, crmProfile, showToast }) {
  const [state, setState] = useState({ loading: true, error: null, status: null, data: null });
  const [feedback, setFeedback] = useState(null);
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [busy, setBusy] = useState(false);

  const [detail, setDetail] = useState({ open: false, tab: 'preview', loading: false, campaign: null, preview: null, report: null, audits: [] });
  const [approvalNote, setApprovalNote] = useState('');
  const [csvResult, setCsvResult] = useState(null);

  const load = useCallback(async () => {
    setState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    const res = await apiClient.getOutreachCampaigns();
    if (!res.ok) {
      setState({
        loading: false,
        error: res.networkError ? 'Cannot reach Django API server.' : res.error || 'Failed to load campaigns.',
        status: res.status || (res.networkError ? 0 : 500),
        data: null,
      });
      return;
    }
    setState({ loading: false, error: null, status: 200, data: res.data });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const openCampaign = useCallback(async (id, initialTab = 'preview') => {
    setDetail({ open: true, tab: initialTab, loading: true, campaign: null, preview: null, report: null, audits: [] });
    setCsvResult(null);
    const [dRes, pRes, rRes] = await Promise.all([
      apiClient.getOutreachCampaignDetail(id),
      apiClient.previewOutreachCampaign(id),
      apiClient.getOutreachCampaignReport(id),
    ]);
    if (!dRes.ok) {
      setDetail((prev) => ({ ...prev, loading: false }));
      setFeedback({ type: 'error', message: dRes.error || 'Could not load campaign.' });
      return;
    }
    setDetail({
      open: true,
      tab: initialTab,
      loading: false,
      campaign: dRes.data.campaign,
      audits: dRes.data.audit_events || [],
      preview: pRes.ok ? pRes.data : null,
      report: rRes.ok ? rRes.data : null,
    });
  }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setBusy(true);
    const res = await apiClient.createOutreachCampaign({
      name: form.name,
      objective: form.objective,
      sender_name: form.sender_name,
      sender_email: form.sender_email,
      subject_template: form.subject_template,
      body_template: form.body_template,
      daily_send_cap: Number(form.daily_send_cap),
      per_account_rate_per_hour: Number(form.per_account_rate_per_hour),
      send_window_start: Number(form.send_window_start),
      send_window_end: Number(form.send_window_end),
      timezone: form.timezone,
      track_opens: Boolean(form.track_opens),
      track_clicks: Boolean(form.track_clicks),
      audience_filters: {
        stage: form.audience_stage,
        country: form.audience_country,
        service_fit: form.audience_service_fit,
      },
    });
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not create campaign.' });
      return;
    }
    setShowCreate(false);
    setForm(EMPTY_FORM);
    showToast?.('Campaign draft created.', 'success');
    load();
    openCampaign(res.data.campaign.id);
  };

  const runAction = async (id, action, payload = {}, label = action) => {
    setBusy(true);
    const res = await apiClient.campaignAction(id, action, payload);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || `${label} failed.` });
      return;
    }
    setFeedback({ type: 'success', message: res.data?.detail || `Campaign ${label} succeeded.` });
    load();
    openCampaign(id, detail.tab);
  };

  const handleCsvUpload = async (file, addFlag) => {
    if (!file || !detail.campaign) return;
    setBusy(true);
    const res = await apiClient.uploadCampaignAudienceCSV(detail.campaign.id, file, addFlag);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'CSV failed.' });
      return;
    }
    setCsvResult(res.data);
    if (addFlag) openCampaign(detail.campaign.id, 'preview');
  };

  const renderContent = () => {
    if (state.loading && !state.data) return <CRMLoadingState label="Loading Outreach Campaigns..." />;
    if (state.status === 401 || state.status === 403) {
      return <CRMUnauthorizedState statusCode={state.status} message={state.error || 'Access denied.'} onGoBack={() => onNavigateTab?.('outreach:overview')} />;
    }
    if (state.error) return <CRMErrorState title="Unable to load campaigns" message={state.error} onRetry={load} />;

    const campaigns = state.data.results || [];
    const globalSending = Boolean(state.data.global_sending_enabled);
    const isAdmin = Boolean(state.data.is_admin);
    const canWrite = Boolean(state.data.can_write);

    return (
      <div className="space-y-4">
        <section className="rounded-2xl border border-amber-400/35 bg-amber-500/10 p-4 text-xs flex flex-wrap items-center justify-between gap-2 text-amber-100">
          <div className="flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
            <span>
              Global Kill Switch: <strong className="text-white">{globalSending ? 'OFF (Sending Allowed)' : 'ON (Safe Default — Live Campaigns Blocked)'}</strong>.
              Production campaigns require explicit CRM Admin approval before launching.
            </span>
          </div>
        </section>

        {campaigns.length === 0 ? (
          <section className="rounded-2xl border border-dashed border-white/15 bg-[#0A1E2B]/70 px-6 py-14 text-center space-y-3">
            <Megaphone className="w-8 h-8 text-[#2DD8C9]/70 mx-auto" aria-hidden="true" />
            <h3 className="text-base font-semibold text-white">No campaigns created yet</h3>
            <p className="text-xs text-slate-400 max-w-md mx-auto">
              Create a Draft campaign to configure audience filters, preview exclusions, test-send safely, and inspect reports.
            </p>
          </section>
        ) : (
          <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] overflow-hidden text-xs">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead className="bg-[#031019] text-slate-400 border-b border-white/10">
                  <tr>
                    <th className="py-3 px-4">Campaign</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Sender</th>
                    <th className="py-3 px-4">Caps & Window</th>
                    <th className="py-3 px-4">Members</th>
                    <th className="py-3 px-4">Kill Switch</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {campaigns.map((c) => (
                    <tr
                      key={c.id}
                      tabIndex={0}
                      role="button"
                      aria-label={`Open campaign ${c.name}`}
                      onClick={() => openCampaign(c.id)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          openCampaign(c.id);
                        }
                      }}
                      className="hover:bg-white/[0.03] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#2DD8C9] cursor-pointer"
                    >
                      <td className="py-3 px-4">
                        <p className="text-white font-semibold">{c.name}</p>
                        <p className="text-[11px] text-slate-400 truncate max-w-[240px]">{c.objective || '—'}</p>
                      </td>
                      <td className="py-3 px-4">
                        <span className={`px-2 py-0.5 rounded border text-[11px] ${STATUS_BADGE[c.status] || STATUS_BADGE.Draft}`}>{c.status}</span>
                      </td>
                      <td className="py-3 px-4 text-slate-300">{c.sender_email || 'Unset'}</td>
                      <td className="py-3 px-4 text-slate-300">{c.daily_send_cap}/day · {c.per_account_rate_per_hour}/hr · {c.send_window_start}:00–{c.send_window_end}:00 {c.timezone}</td>
                      <td className="py-3 px-4 text-white">{c.members_count}</td>
                      <td className="py-3 px-4">{c.kill_switch_active ? <span className="text-rose-300 font-semibold">HALTED</span> : <span className="text-slate-400">Normal</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* Campaign Detail Drawer */}
        {detail.open ? (
          <div className="fixed inset-0 z-50 bg-black/75 flex justify-end" role="dialog" aria-modal="true" aria-label="Campaign Detail">
            <div className="w-full max-w-2xl bg-[#031019] border-l border-white/15 h-full overflow-y-auto p-5 space-y-4 text-xs">
              <div className="flex items-center justify-between border-b border-white/10 pb-3">
                <div>
                  <h3 className="text-base font-bold text-white">{detail.campaign?.name || 'Campaign'}</h3>
                  <p className="text-slate-400">{detail.campaign?.objective || '—'}</p>
                </div>
                <button type="button" onClick={() => setDetail({ open: false, tab: 'preview', loading: false, campaign: null, preview: null, report: null, audits: [] })} aria-label="Close" className="text-slate-400 hover:text-white cursor-pointer">
                  <X className="w-4 h-4" />
                </button>
              </div>
              {detail.loading || !detail.campaign ? (
                <CRMLoadingState label="Loading campaign details..." />
              ) : (
                <>
                  <div className="flex flex-wrap gap-2">
                    {[
                      { k: 'preview', label: 'Audience & Preview', icon: Users },
                      { k: 'report', label: 'Report & Estimates', icon: BarChart3 },
                      { k: 'controls', label: 'Controls & Audit', icon: ShieldAlert },
                    ].map(({ k, label, icon: Icon }) => (
                      <button key={k} type="button" onClick={() => setDetail((p) => ({ ...p, tab: k }))} className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border cursor-pointer ${detail.tab === k ? 'border-[#2DD8C9] bg-[#2DD8C9]/15 text-[#2DD8C9]' : 'border-white/15 text-slate-300'}`}>
                        <Icon className="w-3.5 h-3.5" /> {label}
                      </button>
                    ))}
                  </div>

                  {detail.tab === 'preview' && detail.preview ? (
                    <div className="space-y-4">
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                        <div className="rounded-xl bg-[#0A1E2B] border border-[#2DD8C9]/30 p-3"><p className="text-slate-400">Eligible</p><p className="text-xl font-bold text-[#2DD8C9]">{detail.preview.eligible_count}</p></div>
                        <div className="rounded-xl bg-[#0A1E2B] border border-white/10 p-3"><p className="text-slate-400">Duplicates</p><p className="text-xl font-bold text-white">{detail.preview.excluded_counts.duplicates}</p></div>
                        <div className="rounded-xl bg-[#0A1E2B] border border-white/10 p-3"><p className="text-slate-400">Suppr./Unsub.</p><p className="text-xl font-bold text-rose-300">{detail.preview.excluded_counts.unsubscribed + detail.preview.excluded_counts.suppressed}</p></div>
                        <div className="rounded-xl bg-[#0A1E2B] border border-white/10 p-3"><p className="text-slate-400">Bounced/Invalid</p><p className="text-xl font-bold text-amber-300">{detail.preview.excluded_counts.hard_bounced + detail.preview.excluded_counts.invalid}</p></div>
                      </div>
                      <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                        <p className="font-semibold text-white">Audience CSV Check / Import</p>
                        <input type="file" accept=".csv,text/csv" onChange={(e) => handleCsvUpload(e.target.files?.[0], false)} className="text-slate-200 file:mr-2 file:px-2.5 file:py-1 file:rounded file:border-0 file:bg-[#2DD8C9] file:text-[#0A1E2B] file:font-semibold" />
                        {csvResult ? <p className="text-slate-300">Eligible: <strong className="text-[#2DD8C9]">{csvResult.counts.eligible}</strong> · Dup: {csvResult.counts.duplicates} · Suppr/Unsub: {csvResult.counts.suppressed + csvResult.counts.unsubscribed} · Bounced/Invalid: {csvResult.counts.hard_bounced + csvResult.counts.invalid}</p> : null}
                        {canWrite ? (
                          <button type="button" disabled={busy} onClick={async () => { const r = await apiClient.syncOutreachCampaignMembers(detail.campaign.id); if (r.ok) { setFeedback({ type: 'success', message: `Synced ${r.data.added} eligible member(s).` }); openCampaign(detail.campaign.id, 'preview'); } }} className="px-3 py-1.5 rounded bg-white/10 border border-white/15 text-white hover:border-[#2DD8C9] cursor-pointer">
                            Sync Filtered Eligible Members
                          </button>
                        ) : null}
                      </div>
                      <div className="space-y-2">
                        <p className="font-semibold text-white">Sample Personalized Messages ({detail.preview.sample_previews.length})</p>
                        {detail.preview.sample_previews.length === 0 ? <p className="text-slate-400">No eligible prospects match current filters yet.</p> : detail.preview.sample_previews.map((s) => (
                          <div key={s.prospect_id} className="rounded-xl border border-white/10 bg-[#0A1E2B] p-3 space-y-1">
                            <p className="text-[#2DD8C9] font-medium">{s.full_name} &lt;{s.email}&gt;</p>
                            <p className="text-white font-semibold">{s.subject}</p>
                            <pre className="whitespace-pre-wrap font-sans text-slate-300 text-[11px]">{s.body_text}</pre>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  {detail.tab === 'report' && detail.report ? (
                    <div className="space-y-4">
                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                        {Object.entries({
                          Queued: detail.report.metrics.queued,
                          Sent: detail.report.metrics.sent,
                          'Provider-Confirmed Delivered': detail.report.metrics.provider_confirmed_delivered,
                          Bounced: detail.report.metrics.bounced,
                          Failed: detail.report.metrics.failed,
                          Suppressed: detail.report.metrics.suppressed,
                          Replies: detail.report.metrics.replies,
                          'Positive Replies': detail.report.metrics.positive_replies,
                          Unsubscribes: detail.report.metrics.unsubscribes,
                          Meetings: detail.report.metrics.meetings,
                        }).map(([label, val]) => (
                          <div key={label} className="rounded-xl bg-[#0A1E2B] border border-white/10 p-3">
                            <p className="text-slate-400 text-[11px]">{label}</p>
                            <p className="text-lg font-bold text-white mt-0.5">{val}</p>
                          </div>
                        ))}
                      </div>
                      <div className="rounded-xl border border-amber-400/30 bg-amber-500/10 p-3 space-y-1 text-amber-100">
                        <p className="font-semibold text-white">Optional Tracking Estimates (Clearly Labelled as Estimates)</p>
                        <p>Opens (Estimate): {detail.report.tracking.track_opens ? detail.report.tracking.opens_estimate : 'Disabled'} · Clicks (Estimate): {detail.report.tracking.track_clicks ? detail.report.tracking.clicks_estimate : 'Disabled'}</p>
                        <p className="text-[11px]">{detail.report.tracking.disclaimer}</p>
                      </div>
                    </div>
                  ) : null}

                  {detail.tab === 'controls' ? (
                    <div className="space-y-4">
                      <div className="flex flex-wrap gap-2">
                        {canWrite ? (
                          <button type="button" disabled={busy} onClick={() => runAction(detail.campaign.id, 'test-send', {}, 'test-send')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-indigo-400/40 bg-indigo-500/15 text-indigo-200 cursor-pointer"><FlaskConical className="w-3.5 h-3.5" /> Test Send</button>
                        ) : null}
                        {canWrite && ['Active', 'Approved'].includes(detail.campaign.status) ? (
                          <button type="button" disabled={busy} onClick={() => runAction(detail.campaign.id, 'pause', {}, 'pause')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-amber-400/35 text-amber-200 cursor-pointer"><Pause className="w-3.5 h-3.5" /> Pause</button>
                        ) : null}
                        {canWrite && detail.campaign.status === 'Paused' ? (
                          <button type="button" disabled={busy} onClick={() => runAction(detail.campaign.id, 'resume', {}, 'resume')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-[#2DD8C9]/40 text-[#2DD8C9] cursor-pointer"><Play className="w-3.5 h-3.5" /> Resume</button>
                        ) : null}
                        {canWrite && detail.campaign.status !== 'Archived' ? (
                          <button type="button" disabled={busy} onClick={() => runAction(detail.campaign.id, 'stop', {}, 'stop')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-rose-400/35 text-rose-200 cursor-pointer"><Square className="w-3.5 h-3.5" /> Stop</button>
                        ) : null}
                        {canWrite ? (
                          <button type="button" disabled={busy} onClick={() => runAction(detail.campaign.id, 'archive', {}, 'archive')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-white/15 text-slate-300 cursor-pointer"><Archive className="w-3.5 h-3.5" /> Archive</button>
                        ) : null}
                      </div>

                      {isAdmin ? (
                        <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                          <p className="font-semibold text-white">CRM Admin Approval & Kill Switch</p>
                          <div className="flex gap-2">
                            <input type="text" value={approvalNote} onChange={(e) => setApprovalNote(e.target.value)} placeholder="Explicit production approval note..." className="flex-1 rounded bg-[#031019] border border-white/15 px-3 py-1.5 text-white" />
                            <button type="button" disabled={busy || !approvalNote.trim()} onClick={() => runAction(detail.campaign.id, 'approve', { approval_note: approvalNote.trim() }, 'approve')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-40"><CheckCircle2 className="w-3.5 h-3.5" /> Approve</button>
                          </div>
                          <button type="button" disabled={busy} onClick={() => runAction(detail.campaign.id, 'kill-switch', { active: !detail.campaign.kill_switch_active }, 'kill-switch')} className="px-3 py-1.5 rounded border border-rose-400/45 bg-rose-500/15 text-rose-200 font-semibold cursor-pointer">
                            {detail.campaign.kill_switch_active ? 'Disable Kill Switch' : 'Activate Emergency Kill Switch'}
                          </button>
                        </div>
                      ) : null}

                      <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                        <p className="font-semibold text-white">Campaign Audit Log ({detail.audits.length})</p>
                        <ul className="divide-y divide-white/[0.06]">
                          {detail.audits.map((a) => (
                            <li key={a.id} className="py-1.5 text-slate-300"><strong className="text-white">{a.action}</strong>: {a.summary}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  ) : null}
                </>
              )}
            </div>
          </div>
        ) : null}

        {/* Create Campaign Modal */}
        {showCreate ? (
          <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="New Campaign">
            <form onSubmit={handleCreate} className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-3 text-xs">
              <div className="flex items-center justify-between"><h3 className="text-base font-bold text-white">Create Outreach Campaign (Draft)</h3><button type="button" onClick={() => setShowCreate(false)} aria-label="Close" className="text-slate-400 hover:text-white cursor-pointer"><X className="w-4 h-4" /></button></div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div><label className="block text-slate-300 mb-1">Campaign Name *</label><input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Objective</label><input value={form.objective} onChange={(e) => setForm({ ...form, objective: e.target.value })} placeholder="Book AI audit discovery calls" className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Sender Name</label><input value={form.sender_name} onChange={(e) => setForm({ ...form, sender_name: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Sender Email</label><input type="email" value={form.sender_email} placeholder="hello@mail.brixellabs.com" onChange={(e) => setForm({ ...form, sender_email: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Daily Cap (1–500)</label><input type="number" min={1} max={500} value={form.daily_send_cap} onChange={(e) => setForm({ ...form, daily_send_cap: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Per-Account Rate / Hour</label><input type="number" min={1} max={200} value={form.per_account_rate_per_hour} onChange={(e) => setForm({ ...form, per_account_rate_per_hour: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Window Start Hour (0–22)</label><input type="number" min={0} max={22} value={form.send_window_start} onChange={(e) => setForm({ ...form, send_window_start: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Window End Hour (1–23)</label><input type="number" min={1} max={23} value={form.send_window_end} onChange={(e) => setForm({ ...form, send_window_end: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Timezone</label><select value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white">{TZ_OPTIONS.map((t) => <option key={t} value={t}>{t}</option>)}</select></div>
                <div><label className="block text-slate-300 mb-1">Audience Stage Filter</label><input value={form.audience_stage} onChange={(e) => setForm({ ...form, audience_stage: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div className="sm:col-span-2"><label className="block text-slate-300 mb-1">Subject Template</label><input value={form.subject_template} onChange={(e) => setForm({ ...form, subject_template: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div className="sm:col-span-2"><label className="block text-slate-300 mb-1">Body Template (allowlisted vars only)</label><textarea rows={4} value={form.body_template} onChange={(e) => setForm({ ...form, body_template: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              </div>
              <div className="flex flex-wrap gap-5 text-slate-200 pt-1">
                <label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={form.track_opens} onChange={(e) => setForm({ ...form, track_opens: e.target.checked })} /> Optional open tracking (estimate only)</label>
                <label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={form.track_clicks} onChange={(e) => setForm({ ...form, track_clicks: e.target.checked })} /> Optional click tracking (estimate only)</label>
              </div>
              <div className="flex justify-end gap-2"><button type="button" onClick={() => setShowCreate(false)} className="px-4 py-2 rounded-lg border border-white/15 text-slate-300 cursor-pointer">Cancel</button><button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Create Draft Campaign</button></div>
            </form>
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <CRMLayout
      title="Outreach Campaigns"
      subtitle="Audience eligibility, exclusions, personalized previews, approval gates, kill switch, and verified reports."
      breadcrumbs={[
        { label: 'Admin', tabId: 'overview' },
        { label: 'Outreach', tabId: 'outreach:overview' },
        { label: 'Campaigns' },
      ]}
      roleLabel={crmProfile?.role_label}
      actions={
        <div className="flex gap-2">
          <button type="button" onClick={() => setShowCreate(true)} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer"><Plus className="w-3.5 h-3.5" /> New Campaign</button>
          <button type="button" onClick={load} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer"><RefreshCw className="w-3.5 h-3.5" /> Refresh</button>
        </div>
      }
      onNavigateTab={onNavigateTab}
    >
      {feedback ? <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} /> : null}
      {renderContent()}
    </CRMLayout>
  );
}

