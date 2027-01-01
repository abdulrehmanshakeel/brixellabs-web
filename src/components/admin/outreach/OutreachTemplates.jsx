import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, FileText, FlaskConical, Plus, RefreshCw, Scissors, X } from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from '../crm/CRMLayout';
import { CRMErrorState, CRMFeedbackBanner, CRMLoadingState } from '../crm/CRMStates';

export default function OutreachTemplates({ onNavigateTab, crmProfile, showToast }) {
  const [tab, setTab] = useState('templates');
  const [state, setState] = useState({ loading: true, error: null, templates: [], snippets: [], tests: [] });
  const [feedback, setFeedback] = useState(null);
  const [showTplModal, setShowTplModal] = useState(false);
  const [tplForm, setTplForm] = useState({ name: '', purpose: 'First Outreach', language: 'en', category: 'Cold Outreach', subject: '', body: '', is_ai_generated: false });
  const [previewData, setPreviewData] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setState((p) => ({ ...p, loading: true, error: null }));
    const [tRes, sRes, aRes] = await Promise.all([
      apiClient.getOutreachTemplates(),
      apiClient.getOutreachSnippets(),
      apiClient.getOutreachABTests(),
    ]);
    if (!tRes.ok) {
      setState({ loading: false, error: tRes.error || 'Failed to load templates.', templates: [], snippets: [], tests: [] });
      return;
    }
    setState({
      loading: false,
      error: null,
      templates: tRes.data.results || [],
      snippets: sRes.ok ? sRes.data.results || [] : [],
      tests: aRes.ok ? aRes.data.results || [] : [],
    });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreateTemplate = async (e) => {
    e.preventDefault();
    setBusy(true);
    const res = await apiClient.createOutreachTemplate(tplForm);
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not create template.' });
      return;
    }
    setShowTplModal(false);
    setTplForm({ name: '', purpose: 'First Outreach', language: 'en', category: 'Cold Outreach', subject: '', body: '', is_ai_generated: false });
    showToast?.('Template saved.', 'success');
    load();
  };

  const handlePreview = async (id) => {
    const res = await apiClient.previewOutreachTemplate(id, {
      context: { first_name: 'Sample', company_name: 'Acme Studio', service_area: 'AI Agents', verified_fact: '' },
      escape_values: true,
    });
    if (res.ok) setPreviewData(res.data);
  };

  const handleReview = async (id) => {
    const res = await apiClient.reviewOutreachTemplate(id);
    if (res.ok) {
      setFeedback({ type: 'success', message: 'Template marked human-reviewed.' });
      load();
    }
  };

  return (
    <CRMLayout
      title="Templates, Snippets & A/B Tests"
      subtitle="Versioned safe templates, HTML escaping, AI human-review guard, and non-overlapping A/B tests."
      breadcrumbs={[
        { label: 'Admin', tabId: 'overview' },
        { label: 'Outreach', tabId: 'outreach:overview' },
        { label: 'Templates & A/B' },
      ]}
      roleLabel={crmProfile?.role_label}
      actions={
        <div className="flex gap-2">
          <button type="button" onClick={() => setShowTplModal(true)} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer"><Plus className="w-3.5 h-3.5" /> New Template</button>
          <button type="button" onClick={load} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer"><RefreshCw className="w-3.5 h-3.5" /> Refresh</button>
        </div>
      }
      onNavigateTab={onNavigateTab}
    >
      {feedback ? <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} /> : null}
      <div className="flex flex-wrap gap-2 mb-4 text-xs">
        {[
          { k: 'templates', label: `Templates (${state.templates.length})`, icon: FileText },
          { k: 'snippets', label: `Snippets (${state.snippets.length})`, icon: Scissors },
          { k: 'ab', label: `A/B Tests (${state.tests.length})`, icon: FlaskConical },
        ].map(({ k, label, icon: Icon }) => (
          <button key={k} type="button" onClick={() => setTab(k)} className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border cursor-pointer ${tab === k ? 'border-[#2DD8C9] bg-[#2DD8C9]/15 text-[#2DD8C9]' : 'border-white/15 text-slate-300'}`}>
            <Icon className="w-3.5 h-3.5" /> {label}
          </button>
        ))}
      </div>

      {state.loading ? <CRMLoadingState label="Loading library..." /> : state.error ? <CRMErrorState message={state.error} onRetry={load} /> : (
        <div className="space-y-4 text-xs">
          {tab === 'templates' ? (
            state.templates.length === 0 ? (
              <p className="text-slate-400 p-8 text-center rounded-2xl border border-dashed border-white/15 bg-[#0A1E2B]/60">No templates yet. Create one with allowlisted variables like &#123;&#123; first_name &#125;&#125;, &#123;&#123; company_name &#125;&#125;, and &#123;&#123; verified_fact &#125;&#125;.</p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {state.templates.map((t) => (
                  <div key={t.id} className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-white font-semibold">{t.name} <span className="text-slate-400">v{t.version}</span></p>
                        <p className="text-[11px] text-slate-400">{t.category} · {t.purpose} · {t.language.toUpperCase()}</p>
                      </div>
                      {t.is_ai_generated && !t.human_reviewed ? (
                        <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-400/35 text-amber-200 text-[10px]">AI — Needs Review</span>
                      ) : (
                        <span className="px-2 py-0.5 rounded bg-[#2DD8C9]/15 border border-[#2DD8C9]/30 text-[#2DD8C9] text-[10px]">Reviewed</span>
                      )}
                    </div>
                    <p className="text-slate-200 truncate">{t.subject}</p>
                    <div className="flex gap-2">
                      <button type="button" onClick={() => handlePreview(t.id)} className="px-2.5 py-1 rounded border border-white/15 text-slate-200 cursor-pointer">Preview</button>
                      {t.is_ai_generated && !t.human_reviewed ? (
                        <button type="button" onClick={() => handleReview(t.id)} className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer"><CheckCircle2 className="w-3 h-3" /> Approve</button>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            )
          ) : null}

          {tab === 'snippets' ? (
            state.snippets.length === 0 ? <p className="text-slate-400 p-8 text-center rounded-2xl border border-dashed border-white/15">No reusable snippets created yet.</p> : (
              <ul className="space-y-2">{state.snippets.map((s) => (
                <li key={s.id} className="rounded-xl border border-white/10 bg-[#0A1E2B] p-3"><strong className="text-[#2DD8C9]">[[ snippet:{s.key} ]]</strong> — {s.label}<p className="text-slate-300 mt-1">{s.body}</p></li>
              ))}</ul>
            )
          ) : null}

          {tab === 'ab' ? (
            state.tests.length === 0 ? <p className="text-slate-400 p-8 text-center rounded-2xl border border-dashed border-white/15">No A/B tests configured yet.</p> : (
              <div className="space-y-2">{state.tests.map((a) => (
                <div key={a.id} className="rounded-xl border border-white/10 bg-[#0A1E2B] p-4 flex flex-wrap items-center justify-between gap-2">
                  <div><p className="text-white font-semibold">{a.name} ({a.status})</p><p className="text-slate-400 text-[11px]">Split {a.split_percent_a}/{a.split_percent_b} · Sample {a.assignments.total}/{a.sample_size} · Metric: {a.metric}</p></div>
                  <span className="text-[#2DD8C9]">A: {a.assignments.A} · B: {a.assignments.B}</span>
                </div>
              ))}</div>
            )
          ) : null}

          {previewData ? (
            <div className="rounded-xl border border-[#2DD8C9]/35 bg-[#031019] p-4 space-y-2">
              <div className="flex justify-between"><strong className="text-white">Safe Escaped Preview</strong><button type="button" onClick={() => setPreviewData(null)} className="text-slate-400 hover:text-white cursor-pointer"><X className="w-4 h-4" /></button></div>
              <p className="text-[#2DD8C9]">{previewData.subject}</p>
              <pre className="whitespace-pre-wrap font-sans text-slate-200">{previewData.body}</pre>
              {previewData.has_missing ? <p className="text-amber-300">Missing variables/snippets (never invented): {[...previewData.missing_variables, ...previewData.missing_snippets].join(', ')}</p> : null}
              {previewData.requires_human_review ? <p className="text-amber-200">AI-written copy requires human review before use.</p> : null}
            </div>
          ) : null}
        </div>
      )}

      {showTplModal ? (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="New Template">
          <form onSubmit={handleCreateTemplate} className="w-full max-w-lg rounded-2xl border border-white/15 bg-[#0A1E2B] p-5 space-y-3 text-xs">
            <div className="flex justify-between"><h3 className="text-sm font-semibold text-white">Create Outreach Template</h3><button type="button" onClick={() => setShowTplModal(false)} className="text-slate-400 hover:text-white cursor-pointer"><X className="w-4 h-4" /></button></div>
            <input required placeholder="Template name" value={tplForm.name} onChange={(e) => setTplForm({ ...tplForm, name: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            <input required placeholder="Subject ({{ first_name }}, {{ company_name }})" value={tplForm.subject} onChange={(e) => setTplForm({ ...tplForm, subject: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            <textarea required rows={5} placeholder="Body (use {{ verified_fact }} — never invent facts)" value={tplForm.body} onChange={(e) => setTplForm({ ...tplForm, body: e.target.value })} className="w-full rounded bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            <label className="inline-flex items-center gap-2 text-amber-100 cursor-pointer"><input type="checkbox" checked={tplForm.is_ai_generated} onChange={(e) => setTplForm({ ...tplForm, is_ai_generated: e.target.checked })} /> AI-written copy (forces human review)</label>
            <div className="flex justify-end gap-2"><button type="button" onClick={() => setShowTplModal(false)} className="px-3 py-1.5 rounded border border-white/15 text-slate-300 cursor-pointer">Cancel</button><button type="submit" disabled={busy} className="px-4 py-1.5 rounded bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">Save</button></div>
          </form>
        </div>
      ) : null}
    </CRMLayout>
  );
}
