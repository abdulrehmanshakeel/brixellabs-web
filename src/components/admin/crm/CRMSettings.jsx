import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Bell,
  Building2,
  Calendar,
  Lock,
  Mail,
  Palette,
  RefreshCw,
  Save,
  ShieldCheck,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from './CRMLayout';
import {
  CRMErrorState,
  CRMFeedbackBanner,
  CRMLoadingState,
  CRMUnauthorizedState,
} from './CRMStates';

export default function CRMSettings({ onNavigateTab, crmProfile, showToast }) {
  const [state, setState] = useState({
    loading: true,
    error: null,
    httpStatus: null,
    config: null,
    integrations: null,
    permissionsMatrix: null,
    securityPosture: null,
    updatedAt: null,
  });
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const seqRef = useRef(0);

  const loadSettings = useCallback(async () => {
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, httpStatus: null }));
    const res = await apiClient.getCRMSettings();
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setState((prev) => ({
        ...prev,
        loading: false,
        httpStatus: res.status || (res.networkError ? 0 : 500),
        error: res.networkError ? 'Cannot reach server.' : res.error || 'Failed to load CRM settings.',
      }));
      return;
    }
    setState({
      loading: false,
      error: null,
      httpStatus: 200,
      config: res.data.config,
      integrations: res.data.integrations,
      permissionsMatrix: res.data.permissions_matrix,
      securityPosture: res.data.security_posture,
      updatedAt: res.data.updated_at,
    });
    setForm(res.data.config);
  }, []);

  useEffect(() => {
    loadSettings();
    return () => { seqRef.current += 1; };
  }, [loadSettings]);

  const handleSave = async (e) => {
    e.preventDefault();
    if (!form) return;
    setSaving(true);
    setFeedback(null);
    const res = await apiClient.updateCRMSettings(form);
    setSaving(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not save CRM settings.' });
      return;
    }
    setForm(res.data.config);
    setState((prev) => ({
      ...prev,
      config: res.data.config,
      integrations: res.data.integrations || prev.integrations,
      updatedAt: res.data.updated_at,
    }));
    setFeedback({ type: 'success', message: `CRM settings saved (${(res.data.changed_sections || []).join(', ')}).` });
    showToast?.('CRM settings saved.', 'success');
  };

  const updateSection = (section, field, value) => {
    setForm((prev) => ({
      ...prev,
      [section]: { ...prev[section], [field]: value },
    }));
  };

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: 'CRM Settings' },
  ];

  const intg = state.integrations;

  return (
    <CRMLayout
      title="CRM Settings"
      subtitle="Company details, branding, signatures, Cal.com link, notifications, and masked integration status."
      breadcrumbs={breadcrumbs}
      roleLabel={crmProfile?.role_label || null}
      actions={
        state.httpStatus === 401 || state.httpStatus === 403 ? null : (
          <button type="button" onClick={loadSettings} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white text-xs font-medium cursor-pointer">
            <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        )
      }
      onNavigateTab={onNavigateTab}
    >
      {state.httpStatus === 401 || state.httpStatus === 403 ? (
        <CRMUnauthorizedState
          statusCode={state.httpStatus}
          message="CRM Settings are strictly restricted to CRM Admin accounts."
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
      ) : state.loading ? (
        <div className="p-8 rounded-xl border border-white/10 bg-[#0A1E2B]/80"><CRMLoadingState label="Loading CRM settings..." /></div>
      ) : state.error ? (
        <div className="p-6 rounded-xl border border-white/10 bg-[#0A1E2B]/80"><CRMErrorState message={state.error} onRetry={loadSettings} /></div>
      ) : form ? (
        <div className="space-y-4 text-xs">
          <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />

          <div className="rounded-xl border border-[#2DD8C9]/25 bg-[#0A1E2B]/80 px-4 py-2.5 flex items-start gap-2.5 text-slate-200">
            <Lock className="w-4 h-4 text-[#2DD8C9] shrink-0 mt-0.5" />
            <span>
              <strong className="text-white">Zero Secrets in Database:</strong> API keys, SMTP passwords, webhook secrets, and DB credentials are managed solely through environment variables. Only masked connection statuses are shown below.
            </span>
          </div>

          {/* Masked Connection Status */}
          {intg ? (
            <section aria-label="Integration status" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {[
                { label: 'Email Provider', ok: intg.email_provider.configured, detail: intg.email_provider.configured ? `${intg.email_provider.provider} (${intg.email_provider.sender || 'configured'})` : 'Not configured (env only)' },
                { label: 'Cal.com Webhook/API', ok: intg.calcom_integration.configured, detail: intg.calcom_integration.configured ? 'Configured via env' : 'Missing env keys' },
                { label: 'Turnstile Bot Guard', ok: intg.turnstile_bot_protection.configured, detail: intg.turnstile_bot_protection.configured ? 'Configured via env' : 'Not configured' },
                { label: 'Database Engine', ok: true, detail: intg.database.engine },
              ].map((item) => (
                <div key={item.label} className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-3.5 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-white">{item.label}</span>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${item.ok ? 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35' : 'bg-amber-400/15 text-amber-200 border-amber-400/35'}`}>
                      {item.ok ? 'Ready' : 'Setup Needed'}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-400">{item.detail}</p>
                </div>
              ))}
            </section>
          ) : null}

          <form onSubmit={handleSave} className="space-y-4">
            {/* Company Details */}
            <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
              <div className="flex items-center gap-2 border-b border-white/10 pb-2"><Building2 className="w-4 h-4 text-[#2DD8C9]" /><h2 className="text-sm font-bold text-white">Company Details</h2></div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                <div><label className="text-slate-400 block mb-1">Company Name</label><input type="text" value={form.company.name} onChange={(e) => updateSection('company', 'name', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Tagline</label><input type="text" value={form.company.tagline} onChange={(e) => updateSection('company', 'tagline', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Timezone</label><input type="text" value={form.company.timezone} onChange={(e) => updateSection('company', 'timezone', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Email</label><input type="email" value={form.company.email} onChange={(e) => updateSection('company', 'email', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Phone</label><input type="text" value={form.company.phone} onChange={(e) => updateSection('company', 'phone', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Website</label><input type="url" value={form.company.website} onChange={(e) => updateSection('company', 'website', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              </div>
              <div><label className="text-slate-400 block mb-1">Business Address</label><input type="text" value={form.company.address} onChange={(e) => updateSection('company', 'address', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
            </section>

            {/* Branding */}
            <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
              <div className="flex items-center gap-2 border-b border-white/10 pb-2"><Palette className="w-4 h-4 text-[#2DD8C9]" /><h2 className="text-sm font-bold text-white">Branding</h2></div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div><label className="text-slate-400 block mb-1">Primary Color (#RRGGBB)</label><input type="text" value={form.branding.primary_color} onChange={(e) => updateSection('branding', 'primary_color', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 font-mono text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Accent Color (#RRGGBB)</label><input type="text" value={form.branding.accent_color} onChange={(e) => updateSection('branding', 'accent_color', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 font-mono text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Logo URL</label><input type="text" value={form.branding.logo_url} onChange={(e) => updateSection('branding', 'logo_url', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              </div>
            </section>

            {/* Email Signature & Cal.com */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
                <div className="flex items-center gap-2 border-b border-white/10 pb-2"><Mail className="w-4 h-4 text-[#2DD8C9]" /><h2 className="text-sm font-bold text-white">Email Signature</h2></div>
                <div><label className="text-slate-400 block mb-1">Reply-To Email</label><input type="email" value={form.email_signature.reply_to_email} onChange={(e) => updateSection('email_signature', 'reply_to_email', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Signature Text</label><textarea rows={3} value={form.email_signature.signature_text} onChange={(e) => updateSection('email_signature', 'signature_text', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-none" /></div>
              </section>

              <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
                <div className="flex items-center gap-2 border-b border-white/10 pb-2"><Calendar className="w-4 h-4 text-[#2DD8C9]" /><h2 className="text-sm font-bold text-white">Cal.com Public Link</h2></div>
                <div><label className="text-slate-400 block mb-1">Booking URL (must be cal.com)</label><input type="url" value={form.calcom.booking_url} onChange={(e) => updateSection('calcom', 'booking_url', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Default Event Slug (optional)</label><input type="text" value={form.calcom.default_event_slug} onChange={(e) => updateSection('calcom', 'default_event_slug', e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              </section>
            </div>

            {/* Notification Preferences */}
            <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
              <div className="flex items-center gap-2 border-b border-white/10 pb-2"><Bell className="w-4 h-4 text-[#2DD8C9]" /><h2 className="text-sm font-bold text-white">Notification Preferences</h2></div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                {Object.entries(form.notifications || {}).map(([key, val]) => (
                  <label key={key} className="inline-flex items-center gap-2 rounded-lg bg-[#031019]/70 border border-white/10 px-3 py-2 cursor-pointer">
                    <input type="checkbox" checked={Boolean(val)} onChange={(e) => updateSection('notifications', key, e.target.checked)} className="accent-[#2DD8C9]" />
                    <span className="text-slate-200">{key.replace(/_/g, ' ')}</span>
                  </label>
                ))}
              </div>
            </section>

            <div className="flex justify-end">
              <button type="submit" disabled={saving} className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50">
                <Save className="w-4 h-4" />
                <span>{saving ? 'Saving...' : 'Save CRM Settings'}</span>
              </button>
            </div>
          </form>

          {/* Read-only Role Permissions Matrix & Security Posture */}
          {state.permissionsMatrix ? (
            <section className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
              <div className="flex items-center gap-2 border-b border-white/10 pb-2"><ShieldCheck className="w-4 h-4 text-[#2DD8C9]" /><h2 className="text-sm font-bold text-white">Server-Enforced Role Permissions (Read-Only)</h2></div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {Object.entries(state.permissionsMatrix).map(([roleKey, info]) => (
                  <div key={roleKey} className="rounded-lg border border-white/10 bg-[#031019]/70 p-3 space-y-1">
                    <div className="flex items-center justify-between"><span className="font-bold text-white">{info.label}</span><span className="text-[10px] font-semibold text-[#2DD8C9]">{info.can_write ? 'Can edit' : 'Read only'}</span></div>
                    <p className="text-[11px] text-slate-400 break-words">{(info.sections || []).join(', ')}</p>
                  </div>
                ))}
              </div>
            </section>
          ) : null}
        </div>
      ) : null}
    </CRMLayout>
  );
}

