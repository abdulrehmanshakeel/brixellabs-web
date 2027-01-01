import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Globe,
  History,
  Lock,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { apiClient } from '../../../api/client';

const WEEKDAYS = [
  { id: 0, label: 'Mon' },
  { id: 1, label: 'Tue' },
  { id: 2, label: 'Wed' },
  { id: 3, label: 'Thu' },
  { id: 4, label: 'Fri' },
  { id: 5, label: 'Sat' },
  { id: 6, label: 'Sun' },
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

function DnsStatusBadge({ entry }) {
  const st = entry?.status || 'not_checked';
  const verified = Boolean(entry?.verified) && st === 'verified';
  if (verified) {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#2DD8C9]/15 text-[#2DD8C9] border border-[#2DD8C9]/40">
        <CheckCircle2 className="w-3 h-3" /> Verified (Live Check)
      </span>
    );
  }
  if (st === 'missing' || st === 'invalid') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-500/15 text-rose-300 border border-rose-400/35">
        <XCircle className="w-3 h-3" /> {st === 'missing' ? 'Missing' : 'Invalid'}
      </span>
    );
  }
  if (st === 'lookup_failed' || st === 'check_unavailable') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/15 text-amber-200 border border-amber-400/35">
        <AlertTriangle className="w-3 h-3" /> {st === 'lookup_failed' ? 'Lookup Failed' : 'Unavailable'}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-white/10 text-slate-300 border border-white/15">
      Not Checked
    </span>
  );
}

export default function OutreachPolicySections({ showToast }) {
  const [policy, setPolicy] = useState(null);
  const [webhookHealth, setWebhookHealth] = useState(null);
  const [auditEntries, setAuditEntries] = useState([]);
  const [dnsDomain, setDnsDomain] = useState('');
  const [dnsSelector, setDnsSelector] = useState('default');
  const [busy, setBusy] = useState(false);
  const [dnsBusy, setDnsBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const loadPolicy = useCallback(async () => {
    const res = await apiClient.getOutreachSettings();
    if (!res.ok) {
      setError(res.error || 'Could not load Outreach policy settings.');
      return;
    }
    setPolicy(res.data.settings);
    setWebhookHealth(res.data.webhook_health);
    setAuditEntries(res.data.recent_audit || []);
    setDnsDomain((prev) => prev || res.data.settings?.dns_verification?.domain || '');
    setDnsSelector((prev) => res.data.settings?.dns_verification?.dkim_selector || prev || 'default');
  }, []);

  useEffect(() => {
    loadPolicy();
  }, [loadPolicy]);

  if (!policy) {
    return error ? (
      <div className="rounded-2xl border border-rose-400/30 bg-rose-500/10 p-4 text-xs text-rose-200">{error}</div>
    ) : null;
  }

  const updateSection = (section, patch) => {
    setPolicy((prev) => ({ ...prev, [section]: { ...prev[section], ...patch } }));
  };

  const toggleDay = (dayId) => {
    const current = policy.sending_window.sending_days || [];
    const next = current.includes(dayId)
      ? current.filter((d) => d !== dayId)
      : [...current, dayId].sort((a, b) => a - b);
    if (next.length === 0) return;
    updateSection('sending_window', { sending_days: next });
  };

  const toggleExportRole = (role) => {
    if (role === 'admin') return;
    const current = policy.retention_export.export_allowed_roles || ['admin'];
    const next = current.includes(role)
      ? current.filter((r) => r !== role)
      : [...current, role];
    updateSection('retention_export', { export_allowed_roles: next });
  };

  const handleSavePolicy = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    setSuccess('');
    const { dns_verification: _ignored, ...writable } = policy;
    const res = await apiClient.saveOutreachSettings(writable);
    setBusy(false);
    if (!res.ok) {
      setError(res.error || 'Could not save policy settings.');
      return;
    }
    setPolicy(res.data.settings);
    setWebhookHealth(res.data.webhook_health);
    setAuditEntries(res.data.recent_audit || []);
    setSuccess(`Policy saved (${(res.data.changes || []).length} change(s) audited).`);
    showToast?.('Outreach policy & safeguards saved.', 'success');
  };

  const handleCheckDns = async () => {
    if (!dnsDomain.trim()) {
      setError('Enter a sending domain (e.g. mail.brixellabs.com) before checking DNS.');
      return;
    }
    setDnsBusy(true);
    setError('');
    setSuccess('');
    const res = await apiClient.checkOutreachDNSAuth({
      domain: dnsDomain.trim(),
      dkim_selector: dnsSelector.trim() || 'default',
    });
    setDnsBusy(false);
    if (!res.ok) {
      setError(res.error || 'DNS check failed.');
      return;
    }
    setPolicy((prev) => ({ ...prev, dns_verification: res.data.dns_verification }));
    setSuccess('DNS TXT verification check completed (results saved truthfully).');
    loadPolicy();
  };

  const dns = policy.dns_verification || {};

  return (
    <div className="space-y-5 text-xs">
      {error ? (
        <div className="rounded-xl border border-rose-400/35 bg-rose-500/10 px-4 py-2.5 text-rose-200">{error}</div>
      ) : null}
      {success ? (
        <div className="rounded-xl border border-[#2DD8C9]/35 bg-[#2DD8C9]/10 px-4 py-2.5 text-[#2DD8C9]">{success}</div>
      ) : null}

      {/* SPF / DKIM / DMARC Live Verification Checklist */}
      <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
            <Globe className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
            <span>SPF, DKIM &amp; DMARC Verification Checklist</span>
          </h3>
          <span className="text-[11px] text-slate-400">
            Status shows <strong className="text-[#2DD8C9]">Verified</strong> only after a real DNS TXT lookup
          </span>
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            type="text"
            value={dnsDomain}
            onChange={(e) => setDnsDomain(e.target.value)}
            placeholder="mail.brixellabs.com"
            className="flex-1 min-w-[200px] rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
          />
          <input
            type="text"
            value={dnsSelector}
            onChange={(e) => setDnsSelector(e.target.value)}
            placeholder="DKIM selector (e.g. default)"
            className="w-48 rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
          />
          <button
            type="button"
            disabled={dnsBusy}
            onClick={handleCheckDns}
            className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50"
          >
            {dnsBusy ? 'Checking DNS...' : 'Run Live DNS Check'}
          </button>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {['spf', 'dkim', 'dmarc'].map((rec) => {
            const entry = dns[rec] || {};
            return (
              <div key={rec} className="rounded-xl border border-white/10 bg-[#031019]/80 p-3 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="uppercase font-semibold text-white">{rec}</span>
                  <DnsStatusBadge entry={entry} />
                </div>
                {entry.record ? (
                  <p className="font-mono text-[10px] text-slate-300 break-all">{entry.record}</p>
                ) : (
                  <p className="text-[11px] text-slate-400">No record verified yet.</p>
                )}
                {(entry.warnings || []).map((w) => (
                  <p key={w} className="text-[10px] text-amber-200">• {w}</p>
                ))}
                {entry.checked_at ? (
                  <p className="text-[10px] text-slate-500">Checked: {new Date(entry.checked_at).toLocaleString()}</p>
                ) : null}
              </div>
            );
          })}
        </div>
      </section>

      {/* Policy & Safeguards Form */}
      <form onSubmit={handleSavePolicy} className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
            <Clock className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
            <span>Sending Windows, Rate Caps, Safeguards &amp; Retention</span>
          </h3>
          <button
            type="submit"
            disabled={busy}
            className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50"
          >
            {busy ? 'Saving...' : 'Save Policy Settings'}
          </button>
        </div>

        {/* Sending Window */}
        <div className="space-y-2 border-t border-white/10 pt-3">
          <p className="font-semibold text-white">Sending Windows &amp; Time Zone</p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <label className="space-y-1 text-slate-300">
              <span>Time Zone</span>
              <select
                value={policy.sending_window.timezone}
                onChange={(e) => updateSection('sending_window', { timezone: e.target.value })}
                className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
              >
                {TZ_OPTIONS.map((tz) => <option key={tz} value={tz}>{tz}</option>)}
              </select>
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Start Hour (0–23)</span>
              <input type="number" min={0} max={23} value={policy.sending_window.start_hour} onChange={(e) => updateSection('sending_window', { start_hour: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>End Hour (1–24)</span>
              <input type="number" min={1} max={24} value={policy.sending_window.end_hour} onChange={(e) => updateSection('sending_window', { end_hour: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </label>
          </div>
          <div className="flex flex-wrap gap-1.5 pt-1">
            {WEEKDAYS.map((d) => {
              const active = (policy.sending_window.sending_days || []).includes(d.id);
              return (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => toggleDay(d.id)}
                  className={`px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer ${
                    active ? 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/40' : 'bg-white/5 text-slate-400 border-white/10'
                  }`}
                >
                  {d.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Rate Limits */}
        <div className="space-y-2 border-t border-white/10 pt-3">
          <p className="font-semibold text-white">Daily &amp; Per-Minute Rate Caps (Hard Safety Ceilings)</p>
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <label className="space-y-1 text-slate-300">
              <span>Daily Cap (1–500)</span>
              <input type="number" min={1} max={500} value={policy.rate_limits.daily_send_cap} onChange={(e) => updateSection('rate_limits', { daily_send_cap: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Per-Minute Cap (1–30)</span>
              <input type="number" min={1} max={30} value={policy.rate_limits.per_minute_cap} onChange={(e) => updateSection('rate_limits', { per_minute_cap: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Min Gap Sec (10–3600)</span>
              <input type="number" min={10} max={3600} value={policy.rate_limits.min_gap_seconds} onChange={(e) => updateSection('rate_limits', { min_gap_seconds: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Max Retries (0–5)</span>
              <input type="number" min={0} max={5} value={policy.rate_limits.max_retries} onChange={(e) => updateSection('rate_limits', { max_retries: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </label>
          </div>
        </div>

        {/* Campaign Approvals & Stop-on-Reply */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 border-t border-white/10 pt-3">
          <div className="space-y-2">
            <p className="font-semibold text-white">Campaign Approvals</p>
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" checked={policy.campaign_approvals.require_campaign_approval} onChange={(e) => updateSection('campaign_approvals', { require_campaign_approval: e.target.checked })} /> Require Admin approval before launch</label>
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" checked={policy.campaign_approvals.require_test_send_before_launch} onChange={(e) => updateSection('campaign_approvals', { require_test_send_before_launch: e.target.checked })} /> Require test send before live launch</label>
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" checked={policy.campaign_approvals.allow_self_approval} onChange={(e) => updateSection('campaign_approvals', { allow_self_approval: e.target.checked })} /> Allow author self-approval (Admin)</label>
          </div>
          <div className="space-y-2">
            <p className="font-semibold text-white">Stop-on-Reply &amp; Locked Anti-Spam Safeguards</p>
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" checked={policy.stop_defaults.stop_on_reply} onChange={(e) => updateSection('stop_defaults', { stop_on_reply: e.target.checked })} /> Stop sequence on reply (recommended)</label>
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" checked={policy.stop_defaults.stop_on_out_of_office} onChange={(e) => updateSection('stop_defaults', { stop_on_out_of_office: e.target.checked })} /> Pause sequence on Out-of-Office</label>
            <div className="flex flex-wrap gap-1.5 pt-1 text-[10px]">
              {['Auto-suppress Unsubscribe', 'List-Unsubscribe Header', 'Auto-block Hard Bounces', 'Auto-suppress Complaints', 'Audit Export Log'].map((lbl) => (
                <span key={lbl} className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#2DD8C9]/10 text-[#2DD8C9] border border-[#2DD8C9]/30">
                  <Lock className="w-2.5 h-2.5" /> {lbl}
                </span>
              ))}
            </div>
          </div>
        </div>

        {/* Bounce Handling & Optional Tracking */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 border-t border-white/10 pt-3">
          <div className="space-y-2">
            <p className="font-semibold text-white">Bounce &amp; Complaint Handling</p>
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1 text-slate-300">
                <span>Soft Bounce Retries (1–5)</span>
                <input type="number" min={1} max={5} value={policy.bounce_handling.soft_bounce_max_retries} onChange={(e) => updateSection('bounce_handling', { soft_bounce_max_retries: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-1.5 text-white" />
              </label>
              <label className="space-y-1 text-slate-300">
                <span>Auto-Pause Bounce % (1–25)</span>
                <input type="number" min={1} max={25} value={policy.bounce_handling.bounce_pause_threshold_pct} onChange={(e) => updateSection('bounce_handling', { bounce_pause_threshold_pct: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-1.5 text-white" />
              </label>
            </div>
            <label className="space-y-1 text-slate-300 block">
              <span>Unsubscribe Footer Text</span>
              <input type="text" value={policy.suppression.unsubscribe_footer_text} onChange={(e) => updateSection('suppression', { unsubscribe_footer_text: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-1.5 text-white" />
            </label>
          </div>
          <div className="space-y-2">
            <p className="font-semibold text-white">Optional Tracking (OFF by Default)</p>
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" checked={policy.tracking.track_opens} onChange={(e) => updateSection('tracking', { track_opens: e.target.checked })} /> Track opens (estimates only — not proof of reading)</label>
            <label className="flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" checked={policy.tracking.track_clicks} onChange={(e) => updateSection('tracking', { track_clicks: e.target.checked })} /> Track link clicks (estimates only)</label>
            <p className="text-[10px] text-amber-200">{policy.tracking.opens_caveat}</p>
          </div>
        </div>

        {/* Retention & Export Controls */}
        <div className="space-y-2 border-t border-white/10 pt-3">
          <p className="font-semibold text-white">Data Retention &amp; Export Controls</p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <label className="space-y-1 text-slate-300">
              <span>Email Metadata Days (30–1095)</span>
              <input type="number" min={30} max={1095} value={policy.retention_export.retention_days_email_metadata} onChange={(e) => updateSection('retention_export', { retention_days_email_metadata: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Webhook Events Days (14–365)</span>
              <input type="number" min={14} max={365} value={policy.retention_export.retention_days_webhook_events} onChange={(e) => updateSection('retention_export', { retention_days_webhook_events: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </label>
            <label className="space-y-1 text-slate-300">
              <span>Audit Logs Days (365–3650)</span>
              <input type="number" min={365} max={3650} value={policy.retention_export.retention_days_audit_logs} onChange={(e) => updateSection('retention_export', { retention_days_audit_logs: Number(e.target.value) })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-5 pt-1 text-slate-200">
            <label className="inline-flex items-center gap-2"><input type="checkbox" checked disabled /> Admin CSV Export (locked)</label>
            <label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={(policy.retention_export.export_allowed_roles || []).includes('sales')} onChange={() => toggleExportRole('sales')} /> Allow Sales CSV Export</label>
            <label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" checked={policy.retention_export.export_include_pii_emails} onChange={(e) => updateSection('retention_export', { export_include_pii_emails: e.target.checked })} /> Include PII emails in export (default OFF)</label>
          </div>
        </div>
      </form>

      {/* Webhook Health & Settings Audit History */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
          <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
            <Activity className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
            <span>Webhook Health (Live Ledger)</span>
          </h3>
          {webhookHealth ? (
            <>
              <div className="flex flex-wrap gap-2 text-[11px]">
                <span className={`px-2 py-0.5 rounded border ${webhookHealth.calcom_webhook_secret_configured ? 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35' : 'bg-amber-500/10 text-amber-200 border-amber-400/25'}`}>
                  Cal.com secret: {webhookHealth.calcom_webhook_secret_configured ? 'Set (masked)' : 'Not configured'}
                </span>
                <span className={`px-2 py-0.5 rounded border ${webhookHealth.email_webhook_secret_configured ? 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35' : 'bg-amber-500/10 text-amber-200 border-amber-400/25'}`}>
                  Email webhook secret: {webhookHealth.email_webhook_secret_configured ? 'Set (masked)' : 'Not configured'}
                </span>
              </div>
              {webhookHealth.providers.length === 0 ? (
                <p className="text-slate-400">No webhook events received yet.</p>
              ) : (
                <ul className="divide-y divide-white/5">
                  {webhookHealth.providers.map((p) => (
                    <li key={p.provider} className="py-2 flex items-center justify-between gap-2">
                      <span className="font-medium text-white">{p.provider}</span>
                      <span className="font-mono text-[11px] text-slate-300">
                        ok:{p.processed} · dup:{p.ignored_duplicate} · fail:{p.failed} · bad_sig:{p.rejected_signature}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </>
          ) : null}
        </section>

        <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
          <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
            <History className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
            <span>Recent Settings Audit History</span>
          </h3>
          {auditEntries.length === 0 ? (
            <p className="text-slate-400">No Outreach settings changes audited yet.</p>
          ) : (
            <ul className="divide-y divide-white/5 max-h-56 overflow-y-auto">
              {auditEntries.map((ev) => (
                <li key={ev.id} className="py-2 space-y-0.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#2DD8C9]">{ev.action}</span>
                    <span className="text-[10px] text-slate-400">{ev.actor} · {new Date(ev.created_at).toLocaleString()}</span>
                  </div>
                  <p className="text-[11px] text-slate-300">{ev.summary}</p>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

