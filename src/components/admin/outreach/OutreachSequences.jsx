import React, { useCallback, useEffect, useState } from 'react';
import {
  Bell,
  Clock,
  FlaskConical,
  GitBranch,
  Mail,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Square,
  StopCircle,
  Trash2,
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

const STEP_META = {
  send_email: { label: 'Send Email', icon: Mail, color: 'text-[#2DD8C9] border-[#2DD8C9]/35 bg-[#2DD8C9]/10' },
  wait_delay: { label: 'Wait / Delay', icon: Clock, color: 'text-sky-300 border-sky-400/35 bg-sky-500/10' },
  create_task: { label: 'Create Task', icon: Play, color: 'text-indigo-200 border-indigo-400/35 bg-indigo-500/10' },
  notify_owner: { label: 'Notify Owner', icon: Bell, color: 'text-amber-200 border-amber-400/35 bg-amber-500/10' },
  condition_branch: { label: 'Condition / Branch', icon: GitBranch, color: 'text-purple-200 border-purple-400/35 bg-purple-500/10' },
  end: { label: 'End', icon: StopCircle, color: 'text-slate-300 border-white/20 bg-white/5' },
};

const TZ_OPTIONS = ['Asia/Karachi', 'UTC', 'America/New_York', 'Europe/London', 'Asia/Dubai'];

const DEFAULT_STEPS = [
  { step_order: 1, step_type: 'send_email', label: 'Intro Email', subject_template: 'Quick idea for {{ company_name }}', body_template: 'Hi {{ first_name }}, open to a short chat?', delay_days: 0, delay_hours: 0, config: {} },
  { step_order: 2, step_type: 'wait_delay', label: 'Wait 3 Days', delay_days: 3, delay_hours: 0, config: {} },
  { step_order: 3, step_type: 'condition_branch', label: 'Check Reply', config: { field: 'has_reply', operator: 'is_true', if_true_step_order: 5, if_false_step_order: 4 } },
  { step_order: 4, step_type: 'create_task', label: 'Manual Follow-Up Task', config: { task_title: 'Send LinkedIn follow-up', task_priority: 'Medium' } },
  { step_order: 5, step_type: 'end', label: 'Sequence End', config: {} },
];

export default function OutreachSequences({ onNavigateTab, crmProfile, showToast }) {
  const [state, setState] = useState({ loading: true, error: null, status: null, data: null });
  const [feedback, setFeedback] = useState(null);
  const [showBuilder, setShowBuilder] = useState(false);
  const [busy, setBusy] = useState(false);

  const [form, setForm] = useState({
    name: '',
    description: '',
    timezone: 'Asia/Karachi',
    send_window_start: 9,
    send_window_end: 18,
    daily_limit: 25,
    max_retries: 3,
    is_active: true,
    steps: DEFAULT_STEPS,
  });

  const [detail, setDetail] = useState({ open: false, loading: false, sequence: null, logs: [], enrollments: [], dryRun: null });

  const load = useCallback(async () => {
    setState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    const res = await apiClient.getOutreachSequences();
    if (!res.ok) {
      setState({
        loading: false,
        error: res.networkError ? 'Cannot reach Django API server.' : res.error || 'Failed to load sequences.',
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

  const openSequence = useCallback(async (id) => {
    setDetail({ open: true, loading: true, sequence: null, logs: [], enrollments: [], dryRun: null });
    const res = await apiClient.getOutreachSequenceDetail(id);
    if (!res.ok) {
      setDetail({ open: false, loading: false, sequence: null, logs: [], enrollments: [], dryRun: null });
      setFeedback({ type: 'error', message: res.error || 'Could not load sequence.' });
      return;
    }
    setDetail({
      open: true,
      loading: false,
      sequence: res.data.sequence,
      logs: res.data.execution_logs || [],
      enrollments: res.data.enrollments || [],
      dryRun: null,
    });
  }, []);

  const addStep = (type) => {
    setForm((prev) => {
      const nextOrd = prev.steps.reduce((m, s) => Math.max(m, s.step_order), 0) + 1;
      return {
        ...prev,
        steps: [
          ...prev.steps,
          { step_order: nextOrd, step_type: type, label: STEP_META[type].label, delay_days: type === 'wait_delay' ? 2 : 0, delay_hours: 0, subject_template: '', body_template: '', config: {} },
        ],
      };
    });
  };

  const removeStep = (idx) => {
    setForm((prev) => ({
      ...prev,
      steps: prev.steps.filter((_, i) => i !== idx).map((s, i) => ({ ...s, step_order: i + 1 })),
    }));
  };

  const updateStep = (idx, patch) => {
    setForm((prev) => ({
      ...prev,
      steps: prev.steps.map((s, i) => (i === idx ? { ...s, ...patch } : s)),
    }));
  };

  const handleSaveSequence = async (e) => {
    e.preventDefault();
    setBusy(true);
    const res = await apiClient.createOutreachSequence({
      ...form,
      send_window_start: Number(form.send_window_start),
      send_window_end: Number(form.send_window_end),
      daily_limit: Number(form.daily_limit),
      max_retries: Number(form.max_retries),
    });
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not save sequence.' });
      return;
    }
    setShowBuilder(false);
    showToast?.('Sequence created safely.', 'success');
    load();
    openSequence(res.data.sequence.id);
  };

  const handleDryRun = async (seqId) => {
    setBusy(true);
    const res = await apiClient.dryRunOutreachSequence(seqId);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Dry-run failed (ensure at least 1 prospect exists).' });
      return;
    }
    setDetail((prev) => ({ ...prev, dryRun: res.data }));
  };

  const handleToggleEnabled = async (seq) => {
    setBusy(true);
    const res = await apiClient.updateOutreachSequence(seq.id, { is_active: !seq.is_active });
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not update sequence.' });
      return;
    }
    load();
    openSequence(seq.id);
  };

  const handleEnrollmentAction = async (enrId, action) => {
    setBusy(true);
    const res = await apiClient.controlOutreachEnrollment(enrId, action);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || `${action} failed.` });
      return;
    }
    openSequence(detail.sequence.id);
  };

  const renderContent = () => {
    if (state.loading && !state.data) return <CRMLoadingState label="Loading Outreach Sequences..." />;
    if (state.status === 401 || state.status === 403) {
      return <CRMUnauthorizedState statusCode={state.status} message={state.error || 'Access denied.'} onGoBack={() => onNavigateTab?.('outreach:overview')} />;
    }
    if (state.error) return <CRMErrorState title="Unable to load sequences" message={state.error} onRetry={load} />;

    const seqs = state.data.results || [];
    const canWrite = Boolean(state.data.can_write);

    return (
      <div className="space-y-4">
        {seqs.length === 0 ? (
          <section className="rounded-2xl border border-dashed border-white/15 bg-[#0A1E2B]/70 px-6 py-14 text-center space-y-3">
            <GitBranch className="w-8 h-8 text-[#2DD8C9]/70 mx-auto" aria-hidden="true" />
            <h3 className="text-base font-semibold text-white">No outreach sequences yet</h3>
            <p className="text-xs text-slate-400 max-w-md mx-auto">
              Build loop-safe cadences with Send Email, Wait/Delay, Create Task, Notify Owner, Condition/Branch, and End steps.
            </p>
          </section>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            {seqs.map((s) => (
              <div key={s.id} onClick={() => openSequence(s.id)} className="rounded-2xl border border-white/10 bg-[#0A1E2B] hover:border-[#2DD8C9]/50 p-5 space-y-3 cursor-pointer transition-colors">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-white">{s.name}</h3>
                    <p className="text-[11px] text-slate-400 mt-0.5">v{s.version} · {s.steps.length} steps · {s.enrollments_count} enrolled</p>
                  </div>
                  <span className={`px-2 py-0.5 rounded border text-[10px] ${s.is_active ? 'border-[#2DD8C9]/35 bg-[#2DD8C9]/15 text-[#2DD8C9]' : 'border-white/15 bg-white/5 text-slate-300'}`}>
                    {s.is_active ? 'Enabled' : 'Disabled'}
                  </span>
                </div>
                <p className="text-slate-300">{s.send_window_start}:00–{s.send_window_end}:00 {s.timezone} · Limit {s.daily_limit}/day · Max retries {s.max_retries}</p>
                <div className="flex flex-wrap gap-1.5">
                  {s.steps.slice(0, 5).map((st) => {
                    const meta = STEP_META[st.step_type] || STEP_META.send_email;
                    return <span key={st.id} className={`px-2 py-0.5 rounded border text-[10px] ${meta.color}`}>{st.step_order}. {meta.label}</span>;
                  })}
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Sequence Detail Drawer: Visual Timeline, Dry-Run, Enrollments & Logs */}
        {detail.open ? (
          <div className="fixed inset-0 z-50 bg-black/75 flex justify-end" role="dialog" aria-modal="true" aria-label="Sequence Detail">
            <div className="w-full max-w-2xl bg-[#031019] border-l border-white/15 h-full overflow-y-auto p-5 space-y-4 text-xs">
              <div className="flex items-center justify-between border-b border-white/10 pb-3">
                <div>
                  <h3 className="text-base font-bold text-white">{detail.sequence?.name || 'Sequence'}</h3>
                  <p className="text-slate-400">v{detail.sequence?.version} · {detail.sequence?.timezone} ({detail.sequence?.send_window_start}:00–{detail.sequence?.send_window_end}:00)</p>
                </div>
                <button type="button" onClick={() => setDetail({ open: false, loading: false, sequence: null, logs: [], enrollments: [], dryRun: null })} aria-label="Close" className="text-slate-400 hover:text-white cursor-pointer"><X className="w-4 h-4" /></button>
              </div>
              {detail.loading || !detail.sequence ? (
                <CRMLoadingState label="Loading sequence..." />
              ) : (
                <>
                  <div className="flex flex-wrap gap-2">
                    <button type="button" disabled={busy} onClick={() => handleDryRun(detail.sequence.id)} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-indigo-400/40 bg-indigo-500/15 text-indigo-200 font-semibold cursor-pointer">
                      <FlaskConical className="w-3.5 h-3.5" /> Run Dry-Run Preview
                    </button>
                    {canWrite ? (
                      <button type="button" disabled={busy} onClick={() => handleToggleEnabled(detail.sequence)} className="px-3 py-1.5 rounded-lg border border-white/15 text-white hover:border-[#2DD8C9] cursor-pointer">
                        {detail.sequence.is_active ? 'Disable Sequence' : 'Enable Sequence'}
                      </button>
                    ) : null}
                  </div>

                  {/* Visual Timeline */}
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2.5">
                    <p className="font-semibold text-white">Visual Timeline (Loop-Safe DAG)</p>
                    <ol className="relative border-l border-white/15 ml-3 space-y-3 pl-5">
                      {detail.sequence.steps.map((st) => {
                        const meta = STEP_META[st.step_type] || STEP_META.send_email;
                        const Icon = meta.icon;
                        return (
                          <li key={st.id} className="relative">
                            <span className={`absolute -left-[29px] top-0.5 w-5 h-5 rounded-full border flex items-center justify-center bg-[#031019] ${meta.color}`}>
                              <Icon className="w-3 h-3" />
                            </span>
                            <p className="text-white font-semibold">Step {st.step_order}: {st.label || meta.label}</p>
                            <p className="text-[11px] text-slate-400">
                              {meta.label}
                              {st.step_type === 'wait_delay' ? ` · +${st.delay_days}d ${st.delay_hours}h` : ''}
                              {st.step_type === 'condition_branch' ? ` · True→${st.config?.if_true_step_order || 'next'}, False→${st.config?.if_false_step_order || 'next'}` : ''}
                            </p>
                          </li>
                        );
                      })}
                    </ol>
                  </div>

                  {/* Dry-Run Result */}
                  {detail.dryRun ? (
                    <div className="rounded-xl border border-indigo-400/35 bg-indigo-500/10 p-4 space-y-2">
                      <p className="font-semibold text-white">Dry-Run Trace (Zero Side Effects)</p>
                      <ul className="space-y-1">
                        {detail.dryRun.steps_simulated.map((t, i) => (
                          <li key={i} className="text-slate-200">
                            Step {t.step_order} ({t.step_type}): {t.label}
                            {t.branch_result !== undefined ? ` → ${t.branch_result ? 'TRUE' : 'FALSE'} (next ${t.next_step_order})` : ''}
                            {t.scheduled_utc ? ` @ ${new Date(t.scheduled_utc).toLocaleString()}` : ''}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {/* Enrollments */}
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                    <p className="font-semibold text-white">Enrollments ({detail.enrollments.length})</p>
                    {detail.enrollments.length === 0 ? <p className="text-slate-400">No prospects enrolled yet.</p> : (
                      <ul className="divide-y divide-white/[0.06]">
                        {detail.enrollments.map((e) => (
                          <li key={e.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <p className="text-white font-medium">{e.prospect_name} &lt;{e.prospect_email}&gt;</p>
                              <p className="text-[11px] text-slate-400">{e.status} · Step {e.current_step_order}{e.stopped_reason ? ` · ${e.stopped_reason}` : ''}</p>
                            </div>
                            {canWrite ? (
                              <div className="flex gap-1">
                                {e.status === 'Active' ? <button type="button" onClick={() => handleEnrollmentAction(e.id, 'pause')} className="p-1.5 rounded border border-amber-400/35 text-amber-200 cursor-pointer" title="Pause"><Pause className="w-3 h-3" /></button> : null}
                                {e.status === 'Paused' ? <button type="button" onClick={() => handleEnrollmentAction(e.id, 'resume')} className="p-1.5 rounded border border-[#2DD8C9]/35 text-[#2DD8C9] cursor-pointer" title="Resume"><Play className="w-3 h-3" /></button> : null}
                                <button type="button" onClick={() => handleEnrollmentAction(e.id, 'stop')} className="p-1.5 rounded border border-rose-400/35 text-rose-200 cursor-pointer" title="Stop"><Square className="w-3 h-3" /></button>
                              </div>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {/* Execution Logs */}
                  <div className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                    <p className="font-semibold text-white">Execution Logs ({detail.logs.length})</p>
                    {detail.logs.length === 0 ? <p className="text-slate-400">No executions logged yet.</p> : (
                      <ul className="divide-y divide-white/[0.06] max-h-48 overflow-y-auto">
                        {detail.logs.map((l) => (
                          <li key={l.id} className="py-1.5 text-slate-300">
                            <strong className="text-[#2DD8C9]">{l.outcome}</strong> step {l.step_order} ({l.step_type || '—'}) — {l.detail}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              )}
            </div>
          </div>
        ) : null}

        {/* Sequence Builder Modal */}
        {showBuilder ? (
          <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="New Sequence">
            <form onSubmit={handleSaveSequence} className="w-full max-w-3xl max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4 text-xs">
              <div className="flex items-center justify-between"><h3 className="text-base font-bold text-white">Build Outreach Sequence</h3><button type="button" onClick={() => setShowBuilder(false)} aria-label="Close" className="text-slate-400 hover:text-white cursor-pointer"><X className="w-4 h-4" /></button></div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div><label className="block text-slate-300 mb-1">Sequence Name *</label><input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Timezone</label><select value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white">{TZ_OPTIONS.map((t) => <option key={t} value={t}>{t}</option>)}</select></div>
                <div><label className="block text-slate-300 mb-1">Window Start Hour</label><input type="number" min={0} max={22} value={form.send_window_start} onChange={(e) => setForm({ ...form, send_window_start: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Window End Hour</label><input type="number" min={1} max={23} value={form.send_window_end} onChange={(e) => setForm({ ...form, send_window_end: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Daily Limit</label><input type="number" min={1} max={500} value={form.daily_limit} onChange={(e) => setForm({ ...form, daily_limit: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="block text-slate-300 mb-1">Max Retries</label><input type="number" min={0} max={10} value={form.max_retries} onChange={(e) => setForm({ ...form, max_retries: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              </div>

              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-semibold text-white">Steps ({form.steps.length})</p>
                  <div className="flex flex-wrap gap-1">
                    {Object.entries(STEP_META).map(([k, m]) => (
                      <button key={k} type="button" onClick={() => addStep(k)} className="px-2 py-1 rounded border border-white/15 bg-white/5 text-slate-200 hover:border-[#2DD8C9] cursor-pointer">+ {m.label}</button>
                    ))}
                  </div>
                </div>
                {form.steps.map((st, idx) => (
                  <div key={idx} className="rounded-xl border border-white/10 bg-[#031019] p-3 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-[#2DD8C9]">Step {st.step_order} · {STEP_META[st.step_type]?.label}</span>
                      <button type="button" onClick={() => removeStep(idx)} className="text-rose-300 hover:text-rose-200 cursor-pointer" aria-label="Remove step"><Trash2 className="w-3.5 h-3.5" /></button>
                    </div>
                    <input type="text" value={st.label || ''} onChange={(e) => updateStep(idx, { label: e.target.value })} placeholder="Step label" className="w-full rounded bg-[#0A1E2B] border border-white/15 px-2.5 py-1.5 text-white" />
                    {st.step_type === 'send_email' ? (
                      <>
                        <input type="text" value={st.subject_template || ''} onChange={(e) => updateStep(idx, { subject_template: e.target.value })} placeholder="Subject template" className="w-full rounded bg-[#0A1E2B] border border-white/15 px-2.5 py-1.5 text-white" />
                        <textarea rows={2} value={st.body_template || ''} onChange={(e) => updateStep(idx, { body_template: e.target.value })} placeholder="Body template" className="w-full rounded bg-[#0A1E2B] border border-white/15 px-2.5 py-1.5 text-white" />
                      </>
                    ) : null}
                    {st.step_type === 'wait_delay' ? (
                      <div className="grid grid-cols-2 gap-2">
                        <input type="number" min={0} value={st.delay_days || 0} onChange={(e) => updateStep(idx, { delay_days: Number(e.target.value) })} placeholder="Days" className="rounded bg-[#0A1E2B] border border-white/15 px-2.5 py-1.5 text-white" />
                        <input type="number" min={0} value={st.delay_hours || 0} onChange={(e) => updateStep(idx, { delay_hours: Number(e.target.value) })} placeholder="Hours" className="rounded bg-[#0A1E2B] border border-white/15 px-2.5 py-1.5 text-white" />
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
              <div className="flex justify-end gap-2"><button type="button" onClick={() => setShowBuilder(false)} className="px-4 py-2 rounded-lg border border-white/15 text-slate-300 cursor-pointer">Cancel</button><button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Save Sequence</button></div>
            </form>
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <CRMLayout
      title="Outreach Sequences"
      subtitle="Multi-step loop-safe cadences with branching, timezone windows, dry-run previews, and execution logs."
      breadcrumbs={[
        { label: 'Admin', tabId: 'overview' },
        { label: 'Outreach', tabId: 'outreach:overview' },
        { label: 'Sequences' },
      ]}
      roleLabel={crmProfile?.role_label}
      actions={
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => onNavigateTab?.('outreach:templates')} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer">Templates &amp; A/B</button>
          <button type="button" onClick={() => setShowBuilder(true)} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer"><Plus className="w-3.5 h-3.5" /> New Sequence</button>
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
