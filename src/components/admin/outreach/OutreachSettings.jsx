import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Mail,
  RefreshCw,
  ShieldCheck,
  Unplug,
  XCircle,
} from 'lucide-react';
import OutreachAccessPanel from './OutreachAccessPanel';
import OutreachPolicySections from './OutreachPolicySections';
import { apiClient } from '../../../api/client';
import { CRMLayout } from '../crm/CRMLayout';
import {
  CRMErrorState,
  CRMFeedbackBanner,
  CRMLoadingState,
  CRMUnauthorizedState,
} from '../crm/CRMStates';

const AUTH_OPTIONS = [
  { value: 'not_checked', label: 'Not Checked' },
  { value: 'missing', label: 'Missing' },
  { value: 'configured_externally', label: 'Configured in DNS' },
  { value: 'verified_externally', label: 'Verified in Provider' },
];

export default function OutreachSettings({ onNavigateTab, crmProfile, showToast }) {
  const [state, setState] = useState({ loading: true, error: null, status: null, data: null });
  const [form, setForm] = useState(null);
  const [testResult, setTestResult] = useState(null);
  const [suppressions, setSuppressions] = useState([]);
  const [supEmail, setSupEmail] = useState('');
  const [supReason, setSupReason] = useState('manual_dnc');
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const seqRef = useRef(0);

  const load = useCallback(async () => {
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    const res = await apiClient.getOutreachEmailAccounts();
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setState({
        loading: false,
        error: res.networkError ? 'Cannot reach Django API server.' : res.error || 'Failed to load settings.',
        status: res.status || (res.networkError ? 0 : 500),
        data: null,
      });
      return;
    }
    setState({ loading: false, error: null, status: 200, data: res.data });
    setForm(res.data.account);
    const supRes = await apiClient.getOutreachSuppressions();
    if (supRes.ok) setSuppressions(supRes.data.results || []);
  }, []);

  useEffect(() => {
    load();
    return () => { seqRef.current += 1; };
  }, [load]);

  const handleSave = async (e) => {
    e.preventDefault();
    if (!form) return;
    setBusy(true);
    setFeedback(null);
    const res = await apiClient.saveOutreachEmailAccounts({
      account_label: form.account_label,
      provider: form.provider,
      sender_name: form.sender_name,
      sender_email: form.sender_email,
      reply_to_email: form.reply_to_email,
      signature_text: form.signature_text,
      sandbox_mode: form.sandbox_mode,
      outgoing_enabled: form.outgoing_enabled,
      incoming_enabled: form.incoming_enabled,
      domain_auth: form.domain_auth,
    });
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not save settings.' });
      return;
    }
    setFeedback({ type: 'success', message: 'Email account settings saved (credentials remain in environment variables).' });
    showToast?.('Email account settings saved.', 'success');
    load();
  };

  const handleTest = async () => {
    setBusy(true);
    setTestResult(null);
    const res = await apiClient.testOutreachEmailConnection();
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Connection check failed.' });
      return;
    }
    setTestResult(res.data);
  };

  const handleDisconnect = async () => {
    if (!window.confirm('Mark this Outreach email account disconnected? Environment variables will not be altered.')) return;
    setBusy(true);
    const res = await apiClient.disconnectOutreachEmailAccount();
    setBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Disconnect failed.' });
      return;
    }
    setFeedback({ type: 'info', message: res.data.note || 'Account disconnected.' });
    load();
  };

  const handleRefreshToken = async () => {
    setBusy(true);
    const res = await apiClient.refreshOutreachOAuthToken();
    setBusy(false);
    setFeedback({ type: res.ok ? 'success' : 'info', message: res.data?.detail || res.error || 'OAuth refresh checked.' });
  };

  const handleAddSuppression = async (e) => {
    e.preventDefault();
    if (!supEmail.trim()) return;
    const res = await apiClient.addOutreachSuppression({ email: supEmail.trim(), reason: supReason });
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not add suppression.' });
      return;
    }
    setSupEmail('');
    setFeedback({ type: 'success', message: `Added ${res.data.email} to global suppression list.` });
    const supRes = await apiClient.getOutreachSuppressions();
    if (supRes.ok) setSuppressions(supRes.data.results || []);
  };

  const renderBody = () => {
    if (state.loading && !state.data) return <CRMLoadingState label="Loading Email Accounts & Outreach settings..." />;
    if (state.status === 401 || state.status === 403) {
      return <CRMUnauthorizedState statusCode={state.status} message={state.error || 'CRM Admin permission required.'} onGoBack={() => onNavigateTab?.('outreach:overview')} />;
    }
    if (state.error) return <CRMErrorState title="Unable to load Outreach Settings" message={state.error} onRetry={load} />;
    if (!form) return null;

    const env = state.data.environment || {};
    const providers = state.data.supported_providers || [];

    return (
      <>
        {/* Live Detected Environment Status */}
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
              <span>Detected Server Environment (Secrets Masked)</span>
            </h3>
            <span className="px-2.5 py-0.5 rounded-full text-[11px] bg-[#2DD8C9]/15 text-[#2DD8C9] border border-[#2DD8C9]/30">
              {form.effective_status || form.connection_status}
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-xl bg-[#031019] border border-white/10 p-3">
              <p className="text-slate-400">Detected Outgoing</p>
              <p className="text-white font-semibold mt-1">{env.detected_outgoing_provider || 'none'}</p>
              <p className="text-[11px] text-slate-400 truncate">{env.detected_outgoing_host || '—'}</p>
            </div>
            <div className="rounded-xl bg-[#031019] border border-white/10 p-3">
              <p className="text-slate-400">Incoming Inbox Sync</p>
              <p className={`font-semibold mt-1 ${env.incoming_sync_available ? 'text-[#2DD8C9]' : 'text-amber-300'}`}>
                {env.incoming_sync_available ? 'Available' : 'Not configured'}
              </p>
              <p className="text-[11px] text-slate-400">{env.smtp_cannot_sync_inbox ? 'SMTP cannot sync inbox' : 'Requires API / IMAP'}</p>
            </div>
            <div className="rounded-xl bg-[#031019] border border-white/10 p-3">
              <p className="text-slate-400">OAuth Credentials</p>
              <p className="text-white font-semibold mt-1">
                {env.google_oauth_configured ? 'Google' : env.ms_graph_configured ? 'Microsoft' : 'None'}
              </p>
              <p className="text-[11px] text-slate-400">Env-only (never DB)</p>
            </div>
            <div className="rounded-xl bg-[#031019] border border-white/10 p-3">
              <p className="text-slate-400">Kill-Switch</p>
              <p className={`font-semibold mt-1 ${env.outreach_sending_enabled ? 'text-[#2DD8C9]' : 'text-amber-300'}`}>
                {env.outreach_sending_enabled ? 'Enabled' : 'Paused (Safe)'}
              </p>
              <p className="text-[11px] text-slate-400">OUTREACH_SENDING_ENABLED</p>
            </div>
          </div>
          {env.smtp_cannot_sync_inbox ? (
            <div className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-3 flex items-start gap-2 text-amber-100">
              <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
              <span>
                Currently detected: <strong>SMTP ({env.detected_outgoing_host})</strong>. SMTP sends outgoing mail only — it does <strong>not</strong> sync incoming replies or track inbox bounces. Approve a custom domain HTTPS API (Resend / Brevo) or OAuth mailbox (Gmail / Microsoft Graph) before live Outreach.
              </span>
            </div>
          ) : null}
        </section>

        {/* Email Account Profile Form */}
        <form onSubmit={handleSave} className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
              <Mail className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
              <span>Email Account Settings (Non-Secret Metadata Only)</span>
            </h3>
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={busy} onClick={handleTest} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#2DD8C9]/40 bg-[#2DD8C9]/10 text-[#2DD8C9] hover:bg-[#2DD8C9]/20 font-semibold cursor-pointer">
                <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" /> Test Connection
              </button>
              <button type="button" disabled={busy} onClick={handleRefreshToken} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/15 text-white hover:border-[#2DD8C9] font-semibold cursor-pointer">
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Refresh OAuth Token
              </button>
              <button type="button" disabled={busy} onClick={handleDisconnect} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-rose-400/35 text-rose-300 hover:bg-rose-500/10 font-semibold cursor-pointer">
                <Unplug className="w-3.5 h-3.5" aria-hidden="true" /> Disconnect
              </button>
            </div>
          </div>

          {testResult ? (
            <div className={`rounded-xl border p-3.5 space-y-2 ${testResult.passed ? 'border-[#2DD8C9]/40 bg-[#2DD8C9]/10' : 'border-amber-400/40 bg-amber-500/10'}`}>
              <p className="font-semibold text-white">{testResult.summary}</p>
              <ul className="space-y-1">
                {(testResult.checks || []).map((c) => (
                  <li key={c.check} className="flex items-center gap-2 text-slate-200">
                    {c.passed ? <CheckCircle2 className="w-3.5 h-3.5 text-[#2DD8C9]" /> : <XCircle className="w-3.5 h-3.5 text-rose-300" />}
                    <span><strong>{c.check}:</strong> {c.detail}</span>
                  </li>
                ))}
              </ul>
              {(testResult.warnings || []).map((w) => (
                <p key={w} className="text-[11px] text-amber-200">• {w}</p>
              ))}
            </div>
          ) : null}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div><label className="block text-slate-300 mb-1">Account Label</label><input type="text" value={form.account_label || ''} onChange={(e) => setForm({ ...form, account_label: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
            <div>
              <label className="block text-slate-300 mb-1">Approved Provider</label>
              <select value={form.provider || 'none'} onChange={(e) => setForm({ ...form, provider: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                <option value="none">None (Not Approved Yet)</option>
                {providers.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </select>
            </div>
            <div><label className="block text-slate-300 mb-1">Sender Name</label><input type="text" value={form.sender_name || ''} onChange={(e) => setForm({ ...form, sender_name: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
            <div><label className="block text-slate-300 mb-1">Sender Email</label><input type="email" value={form.sender_email || ''} placeholder="hello@mail.brixellabs.com" onChange={(e) => setForm({ ...form, sender_email: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
            <div><label className="block text-slate-300 mb-1">Reply-To Email</label><input type="email" value={form.reply_to_email || ''} onChange={(e) => setForm({ ...form, reply_to_email: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
            <div><label className="block text-slate-300 mb-1">Sending Domain</label><input type="text" value={form.domain_auth?.domain || ''} placeholder="mail.brixellabs.com" onChange={(e) => setForm({ ...form, domain_auth: { ...form.domain_auth, domain: e.target.value } })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
            <div className="sm:col-span-2"><label className="block text-slate-300 mb-1">Email Signature</label><textarea rows={3} value={form.signature_text || ''} onChange={(e) => setForm({ ...form, signature_text: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
            {['spf', 'dkim', 'dmarc'].map((rec) => (
              <div key={rec}>
                <label className="block text-slate-300 mb-1 uppercase">{rec} Status</label>
                <select value={form.domain_auth?.[rec] || 'not_checked'} onChange={(e) => setForm({ ...form, domain_auth: { ...form.domain_auth, [rec]: e.target.value } })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                  {AUTH_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap gap-5 pt-1 text-slate-200">
            <label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={Boolean(form.sandbox_mode)} onChange={(e) => setForm({ ...form, sandbox_mode: e.target.checked })} /> Sandbox mode only</label>
            <label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={Boolean(form.outgoing_enabled)} onChange={(e) => setForm({ ...form, outgoing_enabled: e.target.checked })} /> Outgoing sending enabled</label>
            <label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={Boolean(form.incoming_enabled)} onChange={(e) => setForm({ ...form, incoming_enabled: e.target.checked })} /> Incoming sync enabled</label>
          </div>

          <div className="flex justify-end">
            <button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50">
              {busy ? 'Saving...' : 'Save Email Account Settings'}
            </button>
          </div>
        </form>

        {/* Supported Providers Matrix */}
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3 text-xs">
          <h3 className="text-sm font-semibold text-white">Supported Provider Choices (Approval Required Before Live Connect)</h3>
          <div className="space-y-3">
            {providers.map((p) => (
              <div key={p.id} className="rounded-xl border border-white/10 bg-[#031019]/70 p-4 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-white">{p.label}</span>
                  <div className="flex gap-1.5 text-[10px]">
                    <span className="px-2 py-0.5 rounded bg-[#2DD8C9]/15 text-[#2DD8C9]">Outgoing</span>
                    <span className={`px-2 py-0.5 rounded ${p.incoming_sync ? 'bg-emerald-500/15 text-emerald-300' : 'bg-slate-500/20 text-slate-300'}`}>
                      {p.incoming_sync ? 'Incoming Sync' : 'No Inbox Sync'}
                    </span>
                    {p.delivery_webhooks ? <span className="px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-200">Webhooks</span> : null}
                  </div>
                </div>
                <p className="text-slate-300">{p.plan_limitations}</p>
                <p className="text-slate-400">Env vars: <code className="text-slate-200">{p.required_env_vars.join(', ')}</code></p>
                {p.required_oauth_scopes.length > 0 ? (
                  <p className="text-slate-400">OAuth scopes: <code className="text-slate-200">{p.required_oauth_scopes.join(', ')}</code></p>
                ) : null}
              </div>
            ))}
          </div>
        </section>

        {/* Global Policy, Rate Caps, DNS Checklist, Webhook Health & Retention */}
        <OutreachPolicySections showToast={showToast} />

        {/* Roles, Permission Matrix & Append-Only Audit Trail */}
        <OutreachAccessPanel showToast={showToast} />

        {/* Global Suppression List */}
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3 text-xs">
          <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
            <Ban className="w-4 h-4 text-rose-300" aria-hidden="true" />
            <span>Global Suppression / Do-Not-Contact List ({suppressions.length})</span>
          </h3>
          <form onSubmit={handleAddSuppression} className="flex flex-wrap gap-2">
            <input type="email" required value={supEmail} onChange={(e) => setSupEmail(e.target.value)} placeholder="email@example.com" className="flex-1 min-w-[200px] rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            <select value={supReason} onChange={(e) => setSupReason(e.target.value)} className="rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
              <option value="manual_dnc">Manual DNC</option>
              <option value="unsubscribed">Unsubscribed</option>
              <option value="hard_bounce">Hard Bounce</option>
              <option value="spam_complaint">Spam Complaint</option>
              <option value="gdpr_erasure">GDPR Erasure</option>
            </select>
            <button type="submit" className="px-4 py-2 rounded-lg bg-rose-500/20 border border-rose-400/35 text-rose-200 font-semibold cursor-pointer">Suppress Email</button>
          </form>
          {suppressions.length === 0 ? (
            <p className="text-slate-400">No suppressed emails recorded yet. Public unsubscribes are automatically added here.</p>
          ) : (
            <ul className="divide-y divide-white/[0.06]">
              {suppressions.slice(0, 20).map((s) => (
                <li key={s.id} className="py-2 flex items-center justify-between gap-2">
                  <span className="text-white">{s.email}</span>
                  <span className="text-slate-400">{s.reason} · {s.source}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </>
    );
  };

  return (
    <CRMLayout
      title="Outreach Settings"
      subtitle="Email account configuration, domain authentication, supported providers, and global suppression."
      breadcrumbs={[
        { label: 'Admin', tabId: 'overview' },
        { label: 'Outreach', tabId: 'outreach:overview' },
        { label: 'Outreach Settings' },
      ]}
      roleLabel={crmProfile?.role_label}
      actions={
        <button type="button" onClick={load} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-semibold cursor-pointer">
          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Refresh
        </button>
      }
      onNavigateTab={onNavigateTab}
    >
      {feedback ? <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} /> : null}
      {renderBody()}
    </CRMLayout>
  );
}

