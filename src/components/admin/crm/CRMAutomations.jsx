import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Ban,
  FlaskConical,
  History,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  ToggleLeft,
  ToggleRight,
  Trash2,
  X,
  Zap,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { ConfirmationModal } from '../../common/ConfirmationModal';
import { CRMLayout } from './CRMLayout';
import {
  CRMErrorState,
  CRMFeedbackBanner,
  CRMLoadingState,
  CRMUnauthorizedState,
} from './CRMStates';
import { formatInquiryDate } from '../../../utils/inquiryUtils';

const RUN_BADGE = {
  queued: 'bg-sky-400/15 text-sky-200 border-sky-400/35',
  running: 'bg-cyan-400/15 text-cyan-200 border-cyan-400/35',
  completed: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  skipped: 'bg-white/5 text-slate-300 border-white/15',
  failed: 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  cancelled: 'bg-slate-600/20 text-slate-400 border-slate-500/30',
  dead_letter: 'bg-rose-500/20 text-rose-200 border-rose-500/40',
};

const EMPTY_FORM = {
  name: '',
  description: '',
  trigger_event: 'inquiry_created',
  delay_minutes: '0',
  respect_business_hours: false,
  business_hours_start: '9',
  business_hours_end: '18',
  max_retries: '3',
  condition_field: 'email',
  condition_operator: 'not_empty',
  condition_value: 'true',
  include_condition: true,
  action_type: 'notify_admin',
};

const SAMPLE_PAYLOADS = {
  inquiry_created: { name: 'Test Client', email: 'test@acme.com', service: 'AI Agents', country: 'Pakistan', source: 'Website Form' },
  proposal_sent: { title: 'Apex AI Proposal', status: 'Sent', email: 'billing@apex.com', currency: 'USD', total: 2500 },
  consultation_booked: { name: 'Sara', email: 'sara@apex.com', event_type: 'Discovery Call' },
  deal_won: { title: 'Apex Build', stage: 'Won', currency: 'USD', estimated_value: 5000, has_client: true },
  invoice_due_overdue: { invoice_number: 'INV-2026-0001', status: 'Overdue', currency: 'USD', balance: 1200, days_overdue: 5 },
  task_approaching_deadline: { title: 'Send SOW', priority: 'High', status: 'Pending', has_assignee: true },
};

export default function CRMAutomations({ onNavigateTab, crmProfile, showToast }) {
  const [activeSubTab, setActiveSubTab] = useState('workflows');
  const [state, setState] = useState({
    loading: true,
    error: null,
    httpStatus: null,
    workflows: [],
    metadata: null,
    summary: { total_workflows: 0, enabled_workflows: 0, queued: 0, completed: 0, skipped: 0, failed: 0, cancelled: 0, dead_letter: 0 },
  });

  const [runsState, setRunsState] = useState({ loading: false, error: null, results: [], count: 0, page: 1, totalPages: 1 });
  const [runStatusFilter, setRunStatusFilter] = useState('all');
  const [runsPage, setRunsPage] = useState(1);
  const [feedback, setFeedback] = useState(null);
  const [busy, setBusy] = useState(false);

  const [editorOpen, setEditorOpen] = useState(false);
  const [editingWf, setEditingWf] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [formError, setFormError] = useState('');

  const [dryRunTarget, setDryRunTarget] = useState(null);
  const [dryRunJson, setDryRunJson] = useState('{}');
  const [dryRunResult, setDryRunResult] = useState(null);
  const [dryRunError, setDryRunError] = useState('');

  const [confirmDelete, setConfirmDelete] = useState(null);
  const seqRef = useRef(0);

  const loadAutomations = useCallback(async () => {
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, httpStatus: null }));
    const res = await apiClient.getCRMAutomations();
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setState((prev) => ({
        ...prev,
        loading: false,
        httpStatus: res.status || (res.networkError ? 0 : 500),
        error: res.networkError ? 'Cannot reach server.' : res.error || 'Failed to load automations.',
      }));
      return;
    }
    setState({
      loading: false,
      error: null,
      httpStatus: 200,
      workflows: res.data.results || [],
      metadata: res.data.metadata || null,
      summary: res.data.summary || prevSummaryFallback,
    });
  }, []);

  const loadRuns = useCallback(async () => {
    setRunsState((prev) => ({ ...prev, loading: true, error: null }));
    const res = await apiClient.getCRMAutomationRuns({
      status: runStatusFilter !== 'all' ? runStatusFilter : undefined,
      page: runsPage,
      page_size: 25,
    });
    if (!res.ok) {
      setRunsState((prev) => ({ ...prev, loading: false, error: res.error || 'Failed to load execution logs.' }));
      return;
    }
    setRunsState({
      loading: false,
      error: null,
      results: res.data.results || [],
      count: res.data.count ?? 0,
      page: res.data.page ?? runsPage,
      totalPages: res.data.total_pages ?? 1,
    });
  }, [runStatusFilter, runsPage]);

  useEffect(() => {
    loadAutomations();
    return () => { seqRef.current += 1; };
  }, [loadAutomations]);

  useEffect(() => {
    if (activeSubTab === 'logs' && state.httpStatus === 200) loadRuns();
  }, [activeSubTab, state.httpStatus, loadRuns]);

  const handleSeed = async () => {
    setBusy(true);
    const res = await apiClient.seedCRMAutomations();
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not seed default workflows.' });
      return;
    }
    setFeedback({ type: 'success', message: `Seeded ${res.data.created} new approved workflow(s) (${res.data.total} total).` });
    loadAutomations();
  };

  const handleRunDue = async () => {
    setBusy(true);
    const res = await apiClient.runDueCRMAutomations();
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Failed to run due automations.' });
      return;
    }
    const s = res.data;
    setFeedback({
      type: 'success',
      message: `Processed ${s.processed} run(s): ${s.completed} completed, ${s.skipped} skipped, ${s.cancelled} cancelled, ${s.failed} failed, ${s.dead_letter} dead-letter.`,
    });
    loadAutomations();
    if (activeSubTab === 'logs') loadRuns();
  };

  const handleToggle = async (wf) => {
    const res = await apiClient.updateCRMAutomation(wf.id, { is_enabled: !wf.is_enabled });
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not toggle workflow.' });
      return;
    }
    showToast?.(`${wf.name} ${res.data.is_enabled ? 'enabled' : 'disabled'}.`, 'success');
    loadAutomations();
  };

  const openEditor = (wf = null) => {
    setFormError('');
    setEditingWf(wf);
    if (!wf) {
      setForm(EMPTY_FORM);
    } else {
      const c0 = wf.conditions?.[0];
      const a0 = wf.actions?.[0];
      setForm({
        name: wf.name,
        description: wf.description || '',
        trigger_event: wf.trigger_event,
        delay_minutes: String(wf.delay_minutes ?? 0),
        respect_business_hours: Boolean(wf.respect_business_hours),
        business_hours_start: String(wf.business_hours_start ?? 9),
        business_hours_end: String(wf.business_hours_end ?? 18),
        max_retries: String(wf.max_retries ?? 3),
        include_condition: Boolean(c0),
        condition_field: c0?.field || 'email',
        condition_operator: c0?.operator || 'not_empty',
        condition_value: c0?.value === undefined ? '' : String(c0.value),
        action_type: a0?.type || 'notify_admin',
      });
    }
    setEditorOpen(true);
  };

  const handleSaveWorkflow = async (e) => {
    e.preventDefault();
    setFormError('');
    const isMultiCondition = (editingWf?.conditions?.length || 0) > 1;
    const isMultiAction = (editingWf?.actions?.length || 0) > 1;
    const conditions = isMultiCondition
      ? editingWf.conditions
      : (form.include_condition
          ? [{ field: form.condition_field, operator: form.condition_operator, value: form.condition_value }]
          : []);
    const actions = isMultiAction
      ? editingWf.actions
      : [{ type: form.action_type, config: editingWf?.actions?.[0]?.config || {} }];
    const payload = {
      name: form.name.trim(),
      description: form.description.trim(),
      trigger_event: form.trigger_event,
      delay_minutes: Number(form.delay_minutes || 0),
      respect_business_hours: form.respect_business_hours,
      business_hours_start: Number(form.business_hours_start || 9),
      business_hours_end: Number(form.business_hours_end || 18),
      business_days: editingWf?.business_days || [0, 1, 2, 3, 4],
      max_retries: Number(form.max_retries ?? 3),
      conditions,
      actions,
    };
    setBusy(true);
    const res = editingWf
      ? await apiClient.updateCRMAutomation(editingWf.id, payload)
      : await apiClient.createCRMAutomation(payload);
    setBusy(false);
    if (!res.ok) {
      setFormError(res.error || 'Could not save workflow.');
      return;
    }
    setEditorOpen(false);
    setFeedback({ type: 'success', message: `Workflow '${res.data.name}' saved.` });
    loadAutomations();
  };

  const openDryRun = (wf) => {
    setDryRunTarget(wf);
    setDryRunResult(null);
    setDryRunError('');
    setDryRunJson(JSON.stringify(SAMPLE_PAYLOADS[wf.trigger_event] || {}, null, 2));
  };

  const handleDryRun = async () => {
    if (!dryRunTarget) return;
    setDryRunError('');
    let parsed;
    try {
      parsed = JSON.parse(dryRunJson || '{}');
    } catch {
      setDryRunError('Test payload must be valid JSON.');
      return;
    }
    const res = await apiClient.dryRunCRMAutomation(dryRunTarget.id, parsed);
    if (!res.ok) {
      setDryRunError(res.error || 'Dry-run failed.');
      return;
    }
    setDryRunResult(res.data);
  };

  const handleRetryRun = async (run) => {
    const res = await apiClient.retryCRMAutomationRun(run.id, true);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Retry failed.' });
      return;
    }
    setFeedback({ type: 'success', message: `Run ${run.id} retried (status: ${res.data.status}).` });
    loadRuns();
    loadAutomations();
  };

  const handleCancelRun = async (run) => {
    const res = await apiClient.cancelCRMAutomationRun(run.id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not cancel run.' });
      return;
    }
    setFeedback({ type: 'success', message: `Run ${run.id} cancelled.` });
    loadRuns();
    loadAutomations();
  };

  const handleDeleteCustom = async () => {
    if (!confirmDelete) return;
    const wf = confirmDelete;
    setConfirmDelete(null);
    const res = await apiClient.deleteCRMAutomation(wf.id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not delete workflow.' });
      return;
    }
    setFeedback({ type: 'success', message: `Workflow '${wf.name}' deleted.` });
    loadAutomations();
  };

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: 'Automation Center' },
  ];

  const triggersList = state.metadata?.triggers || [];
  const fieldsList = state.metadata?.condition_fields || ['email', 'status', 'stage', 'balance'];
  const opsList = state.metadata?.condition_operators || ['equals', 'not_empty', 'contains', 'gte'];
  const actionsList = state.metadata?.actions || [];

  return (
    <CRMLayout
      title="Automation Center"
      subtitle="Safe, declarative database-driven workflows — zero arbitrary code or script execution."
      breadcrumbs={breadcrumbs}
      roleLabel={crmProfile?.role_label || null}
      actions={
        (state.httpStatus === 401 || state.httpStatus === 403) ? null : (
          <>
            <button type="button" disabled={busy} onClick={handleSeed} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white text-xs font-medium cursor-pointer"><Sparkles className="w-3.5 h-3.5 text-[#2DD8C9]" /><span>Seed 6 Approved</span></button>
            <button type="button" disabled={busy} onClick={handleRunDue} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-emerald-400/35 bg-emerald-950/30 text-emerald-200 text-xs font-medium cursor-pointer"><Play className="w-3.5 h-3.5" /><span>Run Due Jobs</span></button>
            <button type="button" onClick={() => openEditor(null)} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer"><Plus className="w-3.5 h-3.5" /><span>New Workflow</span></button>
          </>
        )
      }
      onNavigateTab={onNavigateTab}
    >
      {state.httpStatus === 401 || state.httpStatus === 403 ? (
        <CRMUnauthorizedState
          statusCode={state.httpStatus}
          message="The Automation Center is strictly restricted to CRM Admin accounts."
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
      ) : (
        <>
          <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />

          <div className="rounded-xl border border-[#2DD8C9]/25 bg-[#0A1E2B]/80 px-4 py-2.5 flex items-start gap-2.5 text-xs text-slate-200">
            <ShieldCheck className="w-4 h-4 text-[#2DD8C9] shrink-0 mt-0.5" />
            <span>
              <strong className="text-white">Safe Declarative Engine:</strong> No arbitrary code or scripts executed. Uses allowlisted triggers, condition operators, and actions with idempotency keys, exponential backoff retries, loop protection, and zero-side-effect dry-run simulation.
            </span>
          </div>

          {state.metadata?.scheduler && !state.metadata.scheduler.background_worker_installed ? (
            <div role="status" className="rounded-xl border border-amber-400/35 bg-amber-950/30 px-4 py-3 flex items-start gap-2.5 text-xs text-amber-100">
              <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold text-white">No background worker installed (Vercel serverless)</p>
                <p className="opacity-90 mt-0.5">{state.metadata.scheduler.recommended_option} Manual command: <code className="text-[#2DD8C9]">{state.metadata.scheduler.management_command}</code> (Timezone: <strong>{state.metadata.timezone}</strong>).</p>
              </div>
            </div>
          ) : null}

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-xs">
            {[
              { label: 'Workflows', value: state.summary.total_workflows },
              { label: 'Enabled', value: state.summary.enabled_workflows },
              { label: 'Queued', value: state.summary.queued },
              { label: 'Completed', value: state.summary.completed },
              { label: 'Cancelled', value: state.summary.cancelled },
              { label: 'Dead Letter', value: state.summary.dead_letter, danger: state.summary.dead_letter > 0 },
            ].map((k) => (
              <div key={k.label} className={`rounded-xl border p-3 ${k.danger ? 'border-rose-500/40 bg-rose-950/25' : 'border-white/10 bg-[#0A1E2B]/85'}`}>
                <div className="text-[11px] text-slate-400">{k.label}</div>
                <div className={`text-xl font-bold mt-0.5 ${k.danger ? 'text-rose-200' : 'text-white'}`}>{k.value}</div>
              </div>
            ))}
          </div>

          <div className="flex items-center gap-2 border-b border-white/10 pb-2 text-xs">
            <button type="button" onClick={() => setActiveSubTab('workflows')} className={`px-3 py-1.5 rounded-lg font-semibold cursor-pointer ${activeSubTab === 'workflows' ? 'bg-[#2DD8C9] text-[#0A1E2B]' : 'text-slate-300 hover:bg-white/5'}`}>
              <span className="inline-flex items-center gap-1.5"><Zap className="w-3.5 h-3.5" />Workflows</span>
            </button>
            <button type="button" onClick={() => setActiveSubTab('logs')} className={`px-3 py-1.5 rounded-lg font-semibold cursor-pointer ${activeSubTab === 'logs' ? 'bg-[#2DD8C9] text-[#0A1E2B]' : 'text-slate-300 hover:bg-white/5'}`}>
              <span className="inline-flex items-center gap-1.5"><History className="w-3.5 h-3.5" />Execution Logs</span>
            </button>
            <button type="button" onClick={() => (activeSubTab === 'workflows' ? loadAutomations() : loadRuns())} className="ml-auto inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 text-white cursor-pointer">
              <RefreshCw className={`w-3.5 h-3.5 ${(state.loading || runsState.loading) ? 'animate-spin' : ''}`} /><span>Refresh</span>
            </button>
          </div>

          {activeSubTab === 'workflows' ? (
            state.loading ? <CRMLoadingState label="Loading workflows..." /> : state.error ? <CRMErrorState message={state.error} onRetry={loadAutomations} /> : state.workflows.length === 0 ? (
              <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-10 text-center space-y-2 text-xs">
                <Zap className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
                <h3 className="text-sm font-semibold text-white">No workflows configured yet</h3>
                <p className="text-slate-400">Click <strong>Seed 6 Approved</strong> to install the standard BrixelLabs workflows safely.</p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                {state.workflows.map((wf) => (
                  <div key={wf.id} className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-4 space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <h3 className="text-sm font-bold text-white">{wf.name}</h3>
                          {wf.is_system ? <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-400/30 text-[10px] text-cyan-200 font-semibold">Approved</span> : null}
                          {wf.requires_integration ? <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-400/30 text-[10px] text-amber-200 font-semibold">Needs {wf.requires_integration}</span> : null}
                        </div>
                        <p className="text-slate-400 mt-1">{wf.description}</p>
                      </div>
                      <button type="button" onClick={() => handleToggle(wf)} aria-label={`Toggle ${wf.name}`} className="shrink-0 cursor-pointer text-[#2DD8C9]">
                        {wf.is_enabled ? <ToggleRight className="w-7 h-7" /> : <ToggleLeft className="w-7 h-7 text-slate-500" />}
                      </button>
                    </div>
                    <div className="flex flex-wrap gap-2 text-[10px] font-mono text-slate-300">
                      <span className="px-2 py-0.5 rounded bg-white/5 border border-white/10">Trigger: {wf.trigger_event}</span>
                      <span className="px-2 py-0.5 rounded bg-white/5 border border-white/10">Delay: {wf.delay_minutes}m</span>
                      {wf.respect_business_hours ? <span className="px-2 py-0.5 rounded bg-white/5 border border-white/10">BH: {wf.business_hours_start}:00–{wf.business_hours_end}:00</span> : null}
                      <span className="px-2 py-0.5 rounded bg-white/5 border border-white/10">Retries: {wf.max_retries}</span>
                      <span className="px-2 py-0.5 rounded bg-white/5 border border-white/10">Runs: {wf.run_count}</span>
                      {wf.dead_letter_count > 0 ? <span className="px-2 py-0.5 rounded bg-rose-500/20 border border-rose-500/40 text-rose-200">Dead-letter: {wf.dead_letter_count}</span> : null}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-white/[0.06]">
                      <button type="button" onClick={() => openDryRun(wf)} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[#2DD8C9]/35 bg-[#2DD8C9]/10 text-[#2DD8C9] font-medium cursor-pointer"><FlaskConical className="w-3.5 h-3.5" /><span>Dry Run</span></button>
                      <button type="button" onClick={() => openEditor(wf)} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 text-white cursor-pointer">Edit</button>
                      {!wf.is_system ? <button type="button" onClick={() => setConfirmDelete(wf)} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rose-500/35 text-rose-200 cursor-pointer"><Trash2 className="w-3 h-3" /><span>Delete</span></button> : null}
                    </div>
                  </div>
                ))}
              </div>
            )
          ) : (
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <label htmlFor="run-status-filter" className="text-slate-400">Status:</label>
                <select id="run-status-filter" value={runStatusFilter} onChange={(e) => { setRunStatusFilter(e.target.value); setRunsPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-3 py-1.5 text-white">
                  <option value="all">All</option>
                  {['queued', 'completed', 'skipped', 'failed', 'cancelled', 'dead_letter'].map((st) => <option key={st} value={st}>{st}</option>)}
                </select>
              </div>
              <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
                {runsState.loading ? <div className="p-6"><CRMLoadingState label="Loading execution history..." /></div> : runsState.error ? <div className="p-6"><CRMErrorState message={runsState.error} onRetry={loadRuns} /></div> : runsState.results.length === 0 ? (
                  <div className="p-8 text-center text-slate-400">No execution runs logged yet.</div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs text-slate-200">
                      <thead className="bg-[#031019]/70 text-[11px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                        <tr>
                          <th className="py-3 px-4">Workflow / Entity</th>
                          <th className="py-3 px-4">Status</th>
                          <th className="py-3 px-4">Attempts</th>
                          <th className="py-3 px-4">Scheduled</th>
                          <th className="py-3 px-4">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/[0.06]">
                        {runsState.results.map((r) => (
                          <tr key={r.id}>
                            <td className="py-3 px-4">
                              <div className="font-semibold text-white">{r.workflow_name}</div>
                              <div className="text-[10px] font-mono text-slate-400">{r.entity_type}:{r.entity_id} · {r.idempotency_key}</div>
                              {r.error_message ? <div className="text-[10px] text-rose-300 mt-0.5">{r.error_message}</div> : null}
                              {r.cancel_reason ? <div className="text-[10px] text-slate-400 mt-0.5">{r.cancel_reason}</div> : null}
                            </td>
                            <td className="py-3 px-4"><span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${RUN_BADGE[r.status] || RUN_BADGE.skipped}`}>{r.status}</span></td>
                            <td className="py-3 px-4 font-mono">{r.attempt_count}/{r.max_retries}</td>
                            <td className="py-3 px-4 font-mono text-[11px]">{formatInquiryDate(r.scheduled_for)}</td>
                            <td className="py-3 px-4 space-x-1.5 whitespace-nowrap">
                              {['failed', 'dead_letter', 'cancelled'].includes(r.status) ? (
                                <button type="button" onClick={() => handleRetryRun(r)} className="inline-flex items-center gap-1 px-2 py-1 rounded border border-[#2DD8C9]/35 text-[#2DD8C9] cursor-pointer"><RotateCcw className="w-3 h-3" />Retry</button>
                              ) : null}
                              {['queued', 'failed'].includes(r.status) ? (
                                <button type="button" onClick={() => handleCancelRun(r)} className="inline-flex items-center gap-1 px-2 py-1 rounded border border-rose-500/35 text-rose-200 cursor-pointer"><Ban className="w-3 h-3" />Cancel</button>
                              ) : null}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {!runsState.loading && runsState.count > 0 ? (
                  <div className="px-4 py-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-300">
                    <span>Page <strong className="text-white">{runsState.page}</strong> of <strong className="text-white">{runsState.totalPages}</strong> ({runsState.count} runs)</span>
                    <div className="flex items-center gap-2">
                      <button type="button" disabled={runsState.page <= 1} onClick={() => setRunsPage((p) => Math.max(1, p - 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer">Prev</button>
                      <button type="button" disabled={runsState.page >= runsState.totalPages} onClick={() => setRunsPage((p) => Math.min(runsState.totalPages, p + 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer">Next</button>
                    </div>
                  </div>
                ) : null}
              </div>
            </div>
          )}
        </>
      )}

      {/* Create / Edit Workflow Modal */}
      {editorOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setEditorOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label={editingWf ? 'Edit workflow' : 'New workflow'} className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-2">
              <h2 className="text-base font-bold text-white">{editingWf ? 'Edit Workflow' : 'Create Workflow'}</h2>
              <button type="button" aria-label="Close workflow editor" onClick={() => setEditorOpen(false)} className="p-1 text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            {formError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-rose-100">{formError}</div> : null}
            <form onSubmit={handleSaveWorkflow} className="space-y-3">
              <div><label className="text-slate-400 block mb-1">Name *</label><input type="text" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label className="text-slate-400 block mb-1">Description</label><textarea rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-none" /></div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-slate-400 block mb-1">Trigger Event</label>
                  <select value={form.trigger_event} onChange={(e) => setForm({ ...form, trigger_event: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                    {triggersList.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
                  </select>
                </div>
                <div>
                  <label className="text-slate-400 block mb-1">Primary Action</label>
                  {(editingWf?.actions?.length || 0) > 1 ? (
                    <div className="rounded-lg bg-[#031019] border border-white/10 px-3 py-2 text-[11px] text-slate-300">
                      Multi-step ({editingWf.actions.length}): {editingWf.actions.map((a) => a.type).join(' → ')}
                    </div>
                  ) : (
                    <select value={form.action_type} onChange={(e) => setForm({ ...form, action_type: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                      {actionsList.map((a) => <option key={a.key} value={a.key}>{a.label}</option>)}
                    </select>
                  )}
                </div>
                <div><label className="text-slate-400 block mb-1">Delay (minutes)</label><input type="number" min="0" max="43200" value={form.delay_minutes} onChange={(e) => setForm({ ...form, delay_minutes: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Max Retries</label><input type="number" min="0" max="10" value={form.max_retries} onChange={(e) => setForm({ ...form, max_retries: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              </div>
              <label className="inline-flex items-center gap-2 text-slate-200 cursor-pointer">
                <input type="checkbox" checked={form.respect_business_hours} onChange={(e) => setForm({ ...form, respect_business_hours: e.target.checked })} />
                <span>Respect business hours ({state.metadata?.timezone || 'Asia/Karachi'})</span>
              </label>
              {form.respect_business_hours ? (
                <div className="grid grid-cols-2 gap-3">
                  <div><label className="text-slate-400 block mb-1">Start Hour (0-23)</label><input type="number" min="0" max="23" value={form.business_hours_start} onChange={(e) => setForm({ ...form, business_hours_start: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                  <div><label className="text-slate-400 block mb-1">End Hour (1-24)</label><input type="number" min="1" max="24" value={form.business_hours_end} onChange={(e) => setForm({ ...form, business_hours_end: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                </div>
              ) : null}
              <div className="rounded-lg border border-white/10 bg-[#031019]/70 p-3 space-y-2">
                <label className="inline-flex items-center gap-2 text-slate-200 cursor-pointer">
                  <input type="checkbox" checked={form.include_condition} onChange={(e) => setForm({ ...form, include_condition: e.target.checked })} />
                  <span>Filter with declarative condition</span>
                </label>
                {form.include_condition ? (
                  <div className="grid grid-cols-3 gap-2">
                    <select value={form.condition_field} onChange={(e) => setForm({ ...form, condition_field: e.target.value })} className="rounded bg-[#0A1E2B] border border-white/15 px-2 py-1.5 text-white">{fieldsList.map((f) => <option key={f} value={f}>{f}</option>)}</select>
                    <select value={form.condition_operator} onChange={(e) => setForm({ ...form, condition_operator: e.target.value })} className="rounded bg-[#0A1E2B] border border-white/15 px-2 py-1.5 text-white">{opsList.map((o) => <option key={o} value={o}>{o}</option>)}</select>
                    <input type="text" placeholder="Value" value={form.condition_value} onChange={(e) => setForm({ ...form, condition_value: e.target.value })} className="rounded bg-[#0A1E2B] border border-white/15 px-2 py-1.5 text-white" />
                  </div>
                ) : null}
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setEditorOpen(false)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Save Workflow</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}

      {/* Dry-Run Simulation Modal */}
      {dryRunTarget ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setDryRunTarget(null)}>
          <div role="dialog" aria-modal="true" aria-label="Dry run simulation" className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-2xl border border-[#2DD8C9]/35 bg-[#0A1E2B] p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-2">
              <h2 className="text-base font-bold text-white">Dry-Run: {dryRunTarget.name}</h2>
              <button type="button" aria-label="Close dry run dialog" onClick={() => setDryRunTarget(null)} className="p-1 text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            <p className="text-slate-300">Simulates conditions, scheduling, and planned actions with <strong className="text-[#2DD8C9]">zero side effects</strong> (no emails sent, no DB records altered).</p>
            {dryRunError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-rose-100">{dryRunError}</div> : null}
            <textarea rows={6} value={dryRunJson} onChange={(e) => setDryRunJson(e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 p-3 font-mono text-white" />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setDryRunTarget(null)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Close</button>
              <button type="button" onClick={handleDryRun} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer"><FlaskConical className="w-3.5 h-3.5" /><span>Simulate Dry Run</span></button>
            </div>
            {dryRunResult ? (
              <div className="rounded-xl border border-white/10 bg-[#031019]/80 p-4 space-y-2">
                <div className="flex flex-wrap gap-2 font-mono">
                  <span className={`px-2 py-0.5 rounded border ${dryRunResult.conditions_matched ? 'bg-emerald-500/20 border-emerald-400/35 text-emerald-200' : 'bg-amber-500/20 border-amber-400/35 text-amber-200'}`}>Conditions: {dryRunResult.conditions_matched ? 'MATCH' : 'NO MATCH'}</span>
                  <span className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-400/30 text-cyan-200">Side Effects: NONE</span>
                  <span className="px-2 py-0.5 rounded bg-white/5 border border-white/10 text-slate-200">Scheduled: {dryRunResult.scheduled_for}</span>
                </div>
                <ul className="space-y-1">
                  {(dryRunResult.planned_actions || []).map((pa, idx) => (
                    <li key={idx} className="flex items-center justify-between gap-2 rounded bg-[#0A1E2B] border border-white/10 px-2.5 py-1.5">
                      <span className="text-slate-200"><strong>{pa.type}</strong> — {pa.summary}</span>
                      <span className={pa.would_execute ? 'text-emerald-300 font-semibold' : 'text-amber-300 font-semibold'}>{pa.would_execute ? 'WOULD RUN' : 'WOULD SKIP'}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      <ConfirmationModal
        isOpen={Boolean(confirmDelete)}
        onClose={() => setConfirmDelete(null)}
        onConfirm={handleDeleteCustom}
        title="Delete Custom Workflow"
        message={`Delete workflow "${confirmDelete?.name || ''}" and its execution history?`}
        confirmText="Delete"
        cancelText="Cancel"
        isDestructive
      />
    </CRMLayout>
  );
}

const prevSummaryFallback = { total_workflows: 0, enabled_workflows: 0, queued: 0, completed: 0, skipped: 0, failed: 0, cancelled: 0, dead_letter: 0 };
