import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, Bot, CheckCircle2, RefreshCw, ShieldCheck, Sparkles } from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from '../crm/CRMLayout';
import { CRMErrorState, CRMFeedbackBanner, CRMLoadingState, CRMUnauthorizedState } from '../crm/CRMStates';

export default function OutreachAI({ onNavigateTab, crmProfile, showToast }) {
  const [state, setState] = useState({ loading: true, error: null, status: null, data: null });
  const [form, setForm] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [busy, setBusy] = useState(false);

  const [taskType, setTaskType] = useState('prospect_summary');
  const [prospectId, setProspectId] = useState('');
  const [output, setOutput] = useState(null);

  const load = useCallback(async () => {
    setState((p) => ({ ...p, loading: true, error: null, status: null }));
    const res = await apiClient.getOutreachAIConfig();
    if (!res.ok) {
      setState({ loading: false, error: res.error || 'Failed to load AI settings.', status: res.status || 500, data: null });
      return;
    }
    setState({ loading: false, error: null, status: 200, data: res.data });
    setForm(res.data.config);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleSave = async (e) => {
    e.preventDefault();
    if (!form) return;
    setBusy(true);
    const res = await apiClient.saveOutreachAIConfig(form);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not save AI settings.' });
      return;
    }
    setFeedback({ type: 'success', message: 'AI guardrails saved (API keys remain strictly in environment variables).' });
    showToast?.('AI settings updated.', 'success');
    load();
  };

  const handleRunHelper = async () => {
    setBusy(true);
    setOutput(null);
    const res = await apiClient.runOutreachAITask({
      task_type: taskType,
      prospect_id: prospectId.trim() || undefined,
      use_external_provider: false,
    });
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'AI task failed.' });
      return;
    }
    setOutput(res.data);
  };

  const renderContent = () => {
    if (state.loading && !state.data) return <CRMLoadingState label="Loading AI Integration settings..." />;
    if (state.status === 401 || state.status === 403) {
      return <CRMUnauthorizedState statusCode={state.status} message={state.error || 'CRM Admin access required.'} onGoBack={() => onNavigateTab?.('outreach:overview')} />;
    }
    if (state.error) return <CRMErrorState title="Unable to load AI settings" message={state.error} onRetry={load} />;
    if (!form) return null;

    const env = state.data.environment || {};
    const providers = state.data.supported_providers || [];
    const usage = state.data.daily_usage || { used: 0, limit: 50 };
    const anyKey = env.gemini_key_set || env.openai_key_set || env.anthropic_key_set || env.ollama_url_set;

    return (
      <div className="space-y-4 text-xs">
        {/* Honest Status Banner */}
        <section className="rounded-2xl border border-amber-400/35 bg-amber-500/10 p-4 flex items-start gap-2.5 text-amber-100">
          <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <p className="font-semibold text-white">
              {anyKey ? 'AI Provider Env Key Detected (Approval Required)' : 'No External AI Provider Connected (Setup State)'}
            </p>
            <p className="mt-0.5">
              Zero API keys are stored in the database or hardcoded. All outputs strictly require <strong>human review</strong>, <strong>never auto-send</strong>, and block mailbox uploads unless explicitly opted in.
            </p>
          </div>
        </section>

        {/* Privacy, Cost & Safety Controls */}
        <form onSubmit={handleSave} className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2"><ShieldCheck className="w-4 h-4 text-[#2DD8C9]" /> AI Guardrails &amp; Cost Limits</h3>
            <span className="px-2.5 py-0.5 rounded-full bg-[#2DD8C9]/15 text-[#2DD8C9] border border-[#2DD8C9]/30">Daily Usage: {usage.used} / {usage.limit}</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label className="block text-slate-300 mb-1">Provider</label>
              <select value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white">
                {providers.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </select>
            </div>
            <div><label className="block text-slate-300 mb-1">Daily Call Limit</label><input type="number" min={1} max={1000} value={form.daily_call_limit} onChange={(e) => setForm({ ...form, daily_call_limit: Number(e.target.value) })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
            <div><label className="block text-slate-300 mb-1">Timeout (s, max 30)</label><input type="number" min={2} max={30} value={form.timeout_seconds} onChange={(e) => setForm({ ...form, timeout_seconds: Number(e.target.value) })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
            <div><label className="block text-slate-300 mb-1">Max Retries (0–2)</label><input type="number" min={0} max={2} value={form.max_retries} onChange={(e) => setForm({ ...form, max_retries: Number(e.target.value) })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
          </div>
          <div className="flex flex-wrap gap-5 text-slate-200">
            <label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={Boolean(form.enabled)} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} /> Enable approved AI provider</label>
            <label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={Boolean(form.allow_mailbox_upload)} onChange={(e) => setForm({ ...form, allow_mailbox_upload: e.target.checked })} /> Allow uploading inbound mailbox text to external provider</label>
            <span className="inline-flex items-center gap-1.5 text-emerald-300"><CheckCircle2 className="w-3.5 h-3.5" /> Auto-send permanently OFF</span>
          </div>
          <div className="flex justify-end"><button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Save AI Settings</button></div>
        </form>

        {/* Provider Comparison Matrix */}
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
          <h3 className="text-sm font-semibold text-white">Supported Provider Choices (No Paid Provider Hardcoded)</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {providers.map((p) => (
              <div key={p.id} className="rounded-xl border border-white/10 bg-[#031019] p-3.5 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <strong className="text-white">{p.label}</strong>
                  <span className={`px-2 py-0.5 rounded text-[10px] ${p.external_upload ? 'bg-amber-500/15 text-amber-200' : 'bg-[#2DD8C9]/15 text-[#2DD8C9]'}`}>{p.external_upload ? 'External API' : 'Local / Zero Upload'}</span>
                </div>
                <p className="text-slate-300">{p.notes}</p>
                {p.required_env_vars.length > 0 ? <p className="text-slate-400">Env: <code className="text-slate-200">{p.required_env_vars.join(', ')}</code></p> : null}
              </div>
            ))}
          </div>
        </section>

        {/* Sourced-Only Local Helper Preview */}
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
          <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2"><Sparkles className="w-4 h-4 text-[#2DD8C9]" /> Sourced-Only Local Helper Tester (Zero External Upload)</h3>
          <div className="flex flex-wrap gap-2">
            <select value={taskType} onChange={(e) => setTaskType(e.target.value)} className="rounded bg-[#031019] border border-white/15 px-3 py-2 text-white">
              {(state.data.task_types || []).map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <input type="text" value={prospectId} onChange={(e) => setProspectId(e.target.value)} placeholder="Optional Prospect ID (oprs-...)" className="flex-1 min-w-[180px] rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            <button type="button" disabled={busy} onClick={handleRunHelper} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer"><Bot className="w-3.5 h-3.5" /> Run Local Helper</button>
          </div>
          {output ? (
            <div className="rounded-xl border border-[#2DD8C9]/30 bg-[#031019] p-4 space-y-2">
              <div className="flex flex-wrap gap-2 text-[10px]">
                <span className="px-2 py-0.5 rounded bg-[#2DD8C9]/15 text-[#2DD8C9]">Human Review Required</span>
                <span className="px-2 py-0.5 rounded bg-white/10 text-slate-200">Auto-Sent: NO</span>
                <span className="px-2 py-0.5 rounded bg-white/10 text-slate-200">Source: {output.provider_used}</span>
                {output.injection_suspected ? <span className="px-2 py-0.5 rounded bg-rose-500/20 text-rose-200">Prompt Injection Flagged</span> : null}
              </div>
              <pre className="whitespace-pre-wrap font-sans text-slate-200">{output.output_text}</pre>
              {output.verified_facts?.length > 0 ? <p className="text-slate-400"><strong>Verified Facts:</strong> {output.verified_facts.map((f) => `${f.label}=${f.value} (${f.source})`).join(' · ')}</p> : null}
              {output.hallucination_warnings?.length > 0 ? <p className="text-rose-300">{output.hallucination_warnings.join(' | ')}</p> : null}
            </div>
          ) : null}
        </section>
      </div>
    );
  };

  return (
    <CRMLayout
      title="AI Integration"
      subtitle="Provider-agnostic AI configuration, privacy & cost guardrails, prompt-injection defense, and human-reviewed helpers."
      breadcrumbs={[
        { label: 'Admin', tabId: 'overview' },
        { label: 'Outreach', tabId: 'outreach:overview' },
        { label: 'AI Integration' },
      ]}
      roleLabel={crmProfile?.role_label}
      actions={
        <button type="button" onClick={load} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer"><RefreshCw className="w-3.5 h-3.5" /> Refresh</button>
      }
      onNavigateTab={onNavigateTab}
    >
      {feedback ? <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} /> : null}
      {renderContent()}
    </CRMLayout>
  );
}

