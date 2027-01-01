import React, { useCallback, useEffect, useState } from 'react';
import { Check, History, Shield, Users, X } from 'lucide-react';
import { apiClient } from '../../../api/client';

const CAPABILITY_LABELS = {
  prospects_view: 'View prospects',
  prospects_edit: 'Create / edit prospects',
  prospects_import: 'Import prospects CSV',
  prospects_export: 'Export prospects CSV',
  campaigns_create_edit: 'Create / edit campaigns',
  campaigns_approve_launch: 'Approve / launch campaigns',
  sequences_create_edit: 'Create / edit sequences',
  individual_send: 'Send individual emails',
  mailbox_settings_manage: 'Mailbox & policy settings',
  reports_view: 'View reports',
  reports_export: 'Export reports CSV',
  suppressions_view: 'View suppressions',
  suppressions_manage: 'Manage suppressions',
  integrations_manage: 'Manage integrations (AI / DNS)',
  roles_manage: 'Manage team roles',
  audit_view: 'View audit logs',
};

const ROLE_OPTIONS = [
  { value: 'admin', label: 'CRM Admin' },
  { value: 'sales', label: 'Sales' },
  { value: 'delivery', label: 'Delivery' },
  { value: 'viewer', label: 'Viewer' },
];

export default function OutreachAccessPanel({ showToast }) {
  const [rolesData, setRolesData] = useState(null);
  const [auditData, setAuditData] = useState(null);
  const [actionFilter, setActionFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [busyId, setBusyId] = useState(null);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const loadAll = useCallback(async () => {
    const [rRes, aRes] = await Promise.all([
      apiClient.getOutreachRoles(),
      apiClient.getOutreachAuditLogs({ action: actionFilter, q: search }),
    ]);
    if (rRes.ok) setRolesData(rRes.data);
    if (aRes.ok) setAuditData(aRes.data);
  }, [actionFilter, search]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleRoleChange = async (user, nextRole) => {
    if (!nextRole || nextRole === user.role) return;
    if (!window.confirm(`Change CRM role for '${user.username}' from '${user.role || 'none'}' to '${nextRole}'?`)) {
      return;
    }
    setBusyId(user.id);
    setMsg('');
    setErr('');
    const res = await apiClient.updateOutreachUserRole(user.id, nextRole);
    setBusyId(null);
    if (!res.ok) {
      setErr(res.error || 'Could not change role.');
      return;
    }
    setMsg(`Updated ${res.data.username} to ${res.data.role_label}.`);
    showToast?.(`Role updated for ${res.data.username}.`, 'success');
    loadAll();
  };

  if (!rolesData) return null;

  const matrix = rolesData.capability_matrix || {};
  const capKeys = Object.keys(CAPABILITY_LABELS);

  return (
    <div className="space-y-5 text-xs">
      {err ? <div className="rounded-xl border border-rose-400/35 bg-rose-500/10 px-4 py-2 text-rose-200">{err}</div> : null}
      {msg ? <div className="rounded-xl border border-[#2DD8C9]/35 bg-[#2DD8C9]/10 px-4 py-2 text-[#2DD8C9]">{msg}</div> : null}

      {/* Team Role Assignment (Existing Django Users & Groups) */}
      <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
            <Users className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
            <span>Team Roles (Existing Django Auth Groups)</span>
          </h3>
          <span className="text-[11px] text-slate-400">
            Self-role edits blocked · All changes audited · Server-enforced
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="text-[10px] uppercase text-slate-400 border-b border-white/10">
              <tr>
                <th className="py-2 pr-3">User</th>
                <th className="py-2 pr-3">Email</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2">CRM Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-slate-200">
              {(rolesData.users || []).map((u) => {
                const locked = u.is_self || u.is_superuser;
                return (
                  <tr key={u.id}>
                    <td className="py-2 pr-3 font-medium text-white">
                      {u.username}{' '}
                      {u.is_self ? <span className="text-[10px] text-[#2DD8C9]">(you)</span> : null}
                      {u.is_superuser ? <span className="text-[10px] text-amber-300">(superuser)</span> : null}
                    </td>
                    <td className="py-2 pr-3 text-slate-400">{u.email || '—'}</td>
                    <td className="py-2 pr-3">{u.is_active ? 'Active' : 'Inactive'}</td>
                    <td className="py-2">
                      <select
                        disabled={locked || busyId === u.id}
                        value={u.role || 'viewer'}
                        onChange={(e) => handleRoleChange(u, e.target.value)}
                        className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1 text-white disabled:opacity-50"
                      >
                        {ROLE_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>{opt.label}</option>
                        ))}
                      </select>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Granular Permission Matrix */}
      <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
        <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
          <Shield className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
          <span>Server-Enforced Outreach Permission Matrix</span>
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="text-[10px] uppercase text-slate-400 border-b border-white/10">
              <tr>
                <th className="py-2 pr-3">Capability</th>
                <th className="py-2 px-3 text-center">Admin</th>
                <th className="py-2 px-3 text-center">Sales</th>
                <th className="py-2 px-3 text-center">Delivery</th>
                <th className="py-2 px-3 text-center">Viewer</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-slate-200">
              {capKeys.map((key) => (
                <tr key={key}>
                  <td className="py-1.5 pr-3">{CAPABILITY_LABELS[key]}</td>
                  {['admin', 'sales', 'delivery', 'viewer'].map((role) => {
                    const allowed = Boolean(matrix[role]?.[key]);
                    return (
                      <td key={role} className="py-1.5 px-3 text-center">
                        {allowed ? (
                          <Check className="w-3.5 h-3.5 text-[#2DD8C9] inline" aria-label="Allowed" />
                        ) : (
                          <X className="w-3.5 h-3.5 text-slate-600 inline" aria-label="Denied" />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Filterable Outreach Audit Log */}
      <section className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
            <History className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
            <span>Outreach Audit Trail (Append-Only, Secrets Redacted)</span>
          </h3>
          <div className="flex flex-wrap gap-2">
            <select
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1 text-white"
            >
              <option value="all">All Actions</option>
              {(auditData?.actions || []).map((a) => (
                <option key={a} value={a}>{a}</option>
              ))}
            </select>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search actor or summary..."
              className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-1 text-white"
            />
          </div>
        </div>
        {(auditData?.results || []).length === 0 ? (
          <p className="text-slate-400">No audit events match the current filter.</p>
        ) : (
          <ul className="divide-y divide-white/5 max-h-64 overflow-y-auto">
            {(auditData?.results || []).map((ev) => (
              <li key={ev.id} className="py-2 space-y-0.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-[#2DD8C9]">{ev.action}</span>
                  <span className="text-[10px] text-slate-400">
                    {ev.actor} · {new Date(ev.created_at).toLocaleString()}
                  </span>
                </div>
                <p className="text-[11px] text-slate-300">{ev.summary}</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

