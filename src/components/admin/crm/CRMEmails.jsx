import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileCode2,
  History,
  Info,
  Mail,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Send,
  Sparkles,
  Trash2,
  X,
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
import { decodeDisplayText, formatInquiryDate } from '../../../utils/inquiryUtils';

const DELIVERY_BADGE = {
  queued: { label: 'Queued', cls: 'bg-sky-400/15 text-sky-200 border-sky-400/35' },
  accepted: { label: 'Accepted', cls: 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35' },
  delivered: { label: 'Delivered (Verified)', cls: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35' },
  bounced: { label: 'Bounced', cls: 'bg-amber-400/15 text-amber-200 border-amber-400/35' },
  failed: { label: 'Failed', cls: 'bg-rose-500/15 text-rose-200 border-rose-500/35' },
  not_configured: { label: 'Not Configured', cls: 'bg-white/10 text-slate-300 border-white/20' },
};

const CATEGORIES = ['General', 'Inquiry', 'Lead', 'Client', 'Proposal', 'Follow-Up'];

const EMPTY_TEMPLATE = {
  name: '',
  slug: '',
  category: 'General',
  subject_template: '',
  body_template: '',
  is_active: true,
};

export default function CRMEmails({ onNavigateTab, crmProfile, showToast }) {
  const canManageTemplates = crmProfile?.role === 'admin' || crmProfile?.role === 'sales';

  const [activeSubTab, setActiveSubTab] = useState('history'); // 'history' | 'compose' | 'templates'
  const [statusInfo, setStatusInfo] = useState({
    loading: true,
    error: null,
    httpStatus: null,
    emailStatus: { configured: false, reason: 'Checking provider...', setup_options: [] },
    safeVariables: [],
    allowedTargets: [],
    rateLimit: '',
  });

  const [historyState, setHistoryState] = useState({
    loading: true,
    error: null,
    httpStatus: null,
    results: [],
    count: 0,
    page: 1,
    totalPages: 1,
    summary: { total: 0, queued: 0, accepted: 0, delivered: 0, bounced: 0, failed: 0, not_configured: 0 },
  });
  const [searchInput, setSearchInput] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [targetFilter, setTargetFilter] = useState('all');
  const [page, setPage] = useState(1);

  const [selectedLog, setSelectedLog] = useState(null);
  const [templates, setTemplates] = useState([]);
  const [templatesLoading, setTemplatesLoading] = useState(false);

  // Target record lists for Compose
  const [targetOptions, setTargetOptions] = useState({
    inquiry: [],
    lead: [],
    client: [],
    proposal: [],
  });
  const [composeForm, setComposeForm] = useState({
    target_type: 'client',
    target_id: '',
    template_id: '',
    recipient_email: '',
    subject: '',
    body: '',
  });
  const [previewData, setPreviewData] = useState(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [sendBusy, setSendBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);

  // Template modal
  const [tplModal, setTplModal] = useState(null); // { mode: 'create'|'edit', id?, form }
  const [confirmDeleteTpl, setConfirmDeleteTpl] = useState(null);
  const [tplBusy, setTplBusy] = useState(false);
  const [tplError, setTplError] = useState('');

  const histSeqRef = useRef(0);

  const loadStatus = useCallback(async () => {
    const res = await apiClient.getCRMEmailStatus();
    if (!res.ok) {
      setStatusInfo((prev) => ({
        ...prev,
        loading: false,
        httpStatus: res.status || 500,
        error: res.error || 'Could not check email provider status.',
      }));
      return;
    }
    const allowed = res.data.allowed_targets || [];
    setStatusInfo({
      loading: false,
      error: null,
      httpStatus: 200,
      emailStatus: res.data.email_status || { configured: false, reason: 'Not configured.', setup_options: [] },
      safeVariables: res.data.safe_variables || [],
      allowedTargets: allowed,
      rateLimit: res.data.rate_limit || '',
    });
    if (allowed.length > 0) {
      setComposeForm((prev) => (allowed.includes(prev.target_type) ? prev : { ...prev, target_type: allowed[0], target_id: '' }));
    }
  }, []);

  const loadHistory = useCallback(async () => {
    const seq = ++histSeqRef.current;
    setHistoryState((prev) => ({ ...prev, loading: true, error: null, httpStatus: null }));
    const res = await apiClient.getCRMEmailHistory({
      q: searchInput.trim() || undefined,
      status: statusFilter !== 'all' ? statusFilter : undefined,
      target_type: targetFilter !== 'all' ? targetFilter : undefined,
      page,
      page_size: 15,
    });
    if (seq !== histSeqRef.current) return;
    if (!res.ok) {
      setHistoryState((prev) => ({
        ...prev,
        loading: false,
        httpStatus: res.status || (res.networkError ? 0 : 500),
        error: res.networkError ? 'Cannot reach server.' : res.error || 'Failed to load email history.',
      }));
      return;
    }
    setHistoryState({
      loading: false,
      error: null,
      httpStatus: 200,
      results: res.data.results || [],
      count: res.data.count ?? 0,
      page: res.data.page ?? page,
      totalPages: res.data.total_pages ?? 1,
      summary: res.data.summary || { total: 0, queued: 0, accepted: 0, delivered: 0, bounced: 0, failed: 0, not_configured: 0 },
    });
  }, [searchInput, statusFilter, targetFilter, page]);

  const loadTemplates = useCallback(async () => {
    setTemplatesLoading(true);
    const res = await apiClient.getCRMEmailTemplates();
    setTemplatesLoading(false);
    if (res.ok && Array.isArray(res.data)) {
      setTemplates(res.data);
    }
  }, []);

  const loadTargets = useCallback(async (allowed) => {
    const next = { inquiry: [], lead: [], client: [], proposal: [] };
    const tasks = [];
    if (allowed.includes('client')) {
      tasks.push(apiClient.getCRMClients().then((r) => {
        if (r.ok) next.client = Array.isArray(r.data) ? r.data : (r.data?.results || []);
      }));
    }
    if (allowed.includes('lead')) {
      tasks.push(apiClient.getCRMLeads().then((r) => {
        if (r.ok) next.lead = Array.isArray(r.data) ? r.data : (r.data?.results || []);
      }));
    }
    if (allowed.includes('inquiry')) {
      tasks.push(apiClient.getInquiries().then((r) => {
        if (r.ok) next.inquiry = Array.isArray(r.data) ? r.data : (r.data?.results || []);
      }));
    }
    if (allowed.includes('proposal')) {
      tasks.push(apiClient.getCRMProposals().then((r) => {
        if (r.ok) next.proposal = Array.isArray(r.data) ? r.data : (r.data?.results || []);
      }));
    }
    await Promise.all(tasks);
    setTargetOptions(next);
  }, []);

  useEffect(() => {
    loadStatus();
    loadTemplates();
  }, [loadStatus, loadTemplates]);

  useEffect(() => {
    if (statusInfo.allowedTargets.length > 0) {
      loadTargets(statusInfo.allowedTargets);
    }
  }, [statusInfo.allowedTargets, loadTargets]);

  useEffect(() => {
    loadHistory();
    return () => { histSeqRef.current += 1; };
  }, [loadHistory]);

  // Honor URL query params (?tab=compose&target_type=client&target_id=cli-1)
  useEffect(() => {
    const qs = new URLSearchParams(window.location.search);
    const tType = qs.get('target_type');
    const tId = qs.get('target_id');
    if (tType && tId) {
      setActiveSubTab('compose');
      setComposeForm((prev) => ({ ...prev, target_type: tType, target_id: tId }));
    }
  }, []);

  const currentTargets = targetOptions[composeForm.target_type] || [];

  useEffect(() => {
    if (!composeForm.target_id || composeForm.recipient_email) return;
    const found = currentTargets.find((t) => t.id === composeForm.target_id);
    if (found) {
      const email = found.recipient_email || found.email || '';
      if (email) {
        setComposeForm((prev) => ({ ...prev, recipient_email: email }));
      }
    }
  }, [currentTargets, composeForm.target_id, composeForm.recipient_email]);

  const getTargetLabel = (type, item) => {
    if (type === 'client') return `${decodeDisplayText(item.company_name || item.contact_name)} (${item.email || 'no email'})`;
    if (type === 'lead') return `${decodeDisplayText(item.name)} (${item.email || 'no email'})`;
    if (type === 'inquiry') return `${decodeDisplayText(item.name)} (${item.email || 'no email'})`;
    if (type === 'proposal') return `${decodeDisplayText(item.title)} v${item.current_version} (${item.recipient_email || 'no email'})`;
    return item.id;
  };

  const handleSelectTarget = (id) => {
    const found = currentTargets.find((t) => t.id === id);
    const email = found ? (found.recipient_email || found.email || '') : '';
    setComposeForm((prev) => ({ ...prev, target_id: id, recipient_email: email }));
    setPreviewData(null);
  };

  const handleSelectTemplate = (tplId) => {
    const tpl = templates.find((t) => t.id === tplId);
    setComposeForm((prev) => ({
      ...prev,
      template_id: tplId,
      subject: tpl ? tpl.subject_template : prev.subject,
      body: tpl ? tpl.body_template : prev.body,
    }));
    setPreviewData(null);
  };

  const handlePreview = async () => {
    setFeedback(null);
    if (!composeForm.target_id) {
      setFeedback({ type: 'error', message: 'Select a target CRM record first.' });
      return;
    }
    setPreviewBusy(true);
    const res = await apiClient.previewCRMEmail({
      target_type: composeForm.target_type,
      target_id: composeForm.target_id,
      template_id: composeForm.template_id || null,
      recipient_email: composeForm.recipient_email.trim(),
      subject: composeForm.subject,
      body: composeForm.body,
    });
    setPreviewBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not render email preview.' });
      return;
    }
    setPreviewData(res.data);
  };

  const handleSend = async (e) => {
    e.preventDefault();
    setFeedback(null);
    if (!composeForm.target_id) {
      setFeedback({ type: 'error', message: 'Select a target CRM record before sending.' });
      return;
    }
    setSendBusy(true);
    const res = await apiClient.sendCRMEmail({
      target_type: composeForm.target_type,
      target_id: composeForm.target_id,
      template_id: composeForm.template_id || null,
      recipient_email: composeForm.recipient_email.trim(),
      subject: composeForm.subject,
      body: composeForm.body,
    });
    setSendBusy(false);
    if (!res.ok) {
      const msg = res.error || 'Email was not sent.';
      setFeedback({ type: 'error', message: msg });
      showToast?.(msg, 'error');
      loadHistory();
      return;
    }
    const statusLabel = DELIVERY_BADGE[res.data.delivery_status]?.label || res.data.delivery_status;
    setFeedback({
      type: 'success',
      message: `Email logged as "${statusLabel}" via ${res.data.provider}. ${res.data.status_evidence || ''}`,
    });
    showToast?.(`Email ${statusLabel} (${res.data.provider})`, 'success');
    setPreviewData(null);
    setComposeForm((prev) => ({ ...prev, template_id: '', subject: '', body: '' }));
    loadHistory();
  };

  const handleSeedDefaults = async () => {
    setTplBusy(true);
    const res = await apiClient.seedCRMEmailTemplates();
    setTplBusy(false);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not load starter templates.' });
      return;
    }
    setTemplates(res.data.templates || []);
    setFeedback({ type: 'success', message: `Loaded ${res.data.created_count} starter template(s).` });
  };

  const handleSaveTemplate = async (e) => {
    e.preventDefault();
    if (!tplModal) return;
    setTplError('');
    setTplBusy(true);
    const payload = {
      name: tplModal.form.name.trim(),
      category: tplModal.form.category,
      subject_template: tplModal.form.subject_template.trim(),
      body_template: tplModal.form.body_template.trim(),
      is_active: Boolean(tplModal.form.is_active),
    };
    if (tplModal.form.slug.trim()) payload.slug = tplModal.form.slug.trim();
    const res = tplModal.mode === 'create'
      ? await apiClient.createCRMEmailTemplate(payload)
      : await apiClient.updateCRMEmailTemplate(tplModal.id, payload);
    setTplBusy(false);
    if (!res.ok) {
      setTplError(res.error || 'Could not save template.');
      return;
    }
    setTplModal(null);
    setFeedback({ type: 'success', message: `Template "${res.data.name}" saved.` });
    loadTemplates();
  };

  const handleDeleteTemplate = async () => {
    if (!confirmDeleteTpl) return;
    const tpl = confirmDeleteTpl;
    setConfirmDeleteTpl(null);
    const res = await apiClient.deleteCRMEmailTemplate(tpl.id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not delete template.' });
      return;
    }
    setFeedback({ type: 'success', message: `Template "${tpl.name}" deleted.` });
    loadTemplates();
  };

  if (statusInfo.httpStatus === 401 || statusInfo.httpStatus === 403 || historyState.httpStatus === 401 || historyState.httpStatus === 403) {
    return (
      <CRMLayout
        title="Outbound Email"
        subtitle="Inbox-independent outgoing email history and safe templates."
        breadcrumbs={[{ label: 'Admin', tabId: 'overview' }, { label: 'CRM', tabId: 'crm:overview' }, { label: 'Email' }]}
        roleLabel={crmProfile?.role_label || null}
        onNavigateTab={onNavigateTab}
      >
        <CRMUnauthorizedState
          statusCode={statusInfo.httpStatus || historyState.httpStatus}
          message="Outbound email is restricted to CRM Admin, Sales, and Delivery (client emails only) roles."
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
        {/* Confirm Template Delete */}
      <ConfirmationModal
        isOpen={Boolean(confirmDeleteTpl)}
        onClose={() => setConfirmDeleteTpl(null)}
        onConfirm={handleDeleteTemplate}
        title="Delete Email Template"
        message={`Delete reusable template "${confirmDeleteTpl?.name || ''}"? Past sent email logs will remain intact.`}
        confirmText="Delete Template"
        cancelText="Cancel"
        isDestructive
      />
    </CRMLayout>
    );
  }

  const emailCfg = statusInfo.emailStatus || {};

  return (
    <CRMLayout
      title="Outbound Email"
      subtitle="Send emails from authorized CRM records with safe templates and truthful, inbox-independent sent history."
      breadcrumbs={[{ label: 'Admin', tabId: 'overview' }, { label: 'CRM', tabId: 'crm:overview' }, { label: 'Email' }]}
      roleLabel={crmProfile?.role_label || null}
      actions={
        <button type="button" onClick={() => { loadStatus(); loadHistory(); loadTemplates(); }} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-medium cursor-pointer">
          <RefreshCw className={`w-3.5 h-3.5 ${historyState.loading ? 'animate-spin' : ''}`} />
          <span>Refresh</span>
        </button>
      }
      onNavigateTab={onNavigateTab}
    >
      <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />

      {/* Truthful Provider Status Banner (Never displays credentials) */}
      {statusInfo.error ? (
        <CRMErrorState message={statusInfo.error} onRetry={loadStatus} />
      ) : (
        <div
          role="status"
          className={`rounded-xl border px-4 py-3 text-xs space-y-1.5 ${
            emailCfg.configured
              ? 'border-[#2DD8C9]/35 bg-[#0A1E2B]/90 text-slate-200'
              : 'border-amber-400/35 bg-amber-950/30 text-amber-100'
          }`}
        >
          <div className="flex items-start gap-2.5">
            {emailCfg.configured ? (
              <Info className="w-4 h-4 text-[#2DD8C9] shrink-0 mt-0.5" />
            ) : (
              <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
            )}
            <div className="space-y-1 min-w-0">
              <p className="font-semibold text-white">
                {emailCfg.configured
                  ? `Outbound Provider Configured: ${String(emailCfg.provider || '').toUpperCase()}${emailCfg.host ? ` (${emailCfg.host})` : ''}`
                  : 'Outbound Email Not Configured — Setup Required'}
              </p>
              <p className="opacity-90">{emailCfg.reason}</p>
              {emailCfg.delivery_semantics ? (
                <p className="text-[11px] opacity-80">{emailCfg.delivery_semantics}</p>
              ) : null}
              {!emailCfg.configured && Array.isArray(emailCfg.setup_options) && emailCfg.setup_options.length > 0 ? (
                <div className="pt-1 text-[11px] space-y-0.5">
                  {emailCfg.setup_options.map((opt) => (
                    <div key={opt.provider} className="font-mono">
                      • <strong className="text-white">{opt.provider.toUpperCase()}:</strong> {opt.required_env_vars.join(', ')}
                    </div>
                  ))}
                </div>
              ) : null}
              {statusInfo.rateLimit ? (
                <p className="text-[11px] font-mono text-slate-400">Rate limit: {statusInfo.rateLimit}</p>
              ) : null}
            </div>
          </div>
        </div>
      )}

      {/* Summary Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
        {[
          { label: 'Total Logged', value: historyState.summary.total, filter: 'all' },
          { label: 'Queued', value: historyState.summary.queued, filter: 'queued' },
          { label: 'Accepted', value: historyState.summary.accepted, filter: 'accepted' },
          { label: 'Delivered*', value: historyState.summary.delivered, filter: 'delivered' },
          { label: 'Bounced', value: historyState.summary.bounced, filter: 'bounced' },
          { label: 'Failed', value: historyState.summary.failed, filter: 'failed' },
        ].map((c) => (
          <button
            key={c.label}
            type="button"
            onClick={() => { setStatusFilter(c.filter); setActiveSubTab('history'); setPage(1); }}
            className={`text-left rounded-xl border p-3 cursor-pointer ${
              statusFilter === c.filter && c.filter !== 'all'
                ? 'border-[#2DD8C9] bg-[#2DD8C9]/10'
                : 'border-white/10 bg-[#0A1E2B]/85 hover:border-[#2DD8C9]/40'
            }`}
          >
            <div className="text-[11px] text-slate-400">{c.label}</div>
            <div className="text-xl font-bold text-white mt-0.5">{c.value}</div>
          </button>
        ))}
      </div>
      <p className="text-[10px] text-slate-400 -mt-2">*Delivered / Bounced counts only reflect provider-verified events — SMTP/API acceptance is tracked honestly as Accepted or Queued.</p>

      {/* Sub-navigation Tabs */}
      <div role="tablist" aria-label="Email workspace tabs" className="flex flex-wrap gap-2 border-b border-white/10 pb-2 text-xs">
        {[
          { id: 'history', label: 'Sent History', icon: History },
          { id: 'compose', label: 'Compose & Send', icon: Send },
          { id: 'templates', label: 'Templates', icon: FileCode2 },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = activeSubTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveSubTab(tab.id)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg font-semibold cursor-pointer ${
                active ? 'bg-[#2DD8C9] text-[#0A1E2B]' : 'bg-white/5 text-slate-200 border border-white/10 hover:border-[#2DD8C9]/40'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* TAB: SENT HISTORY */}
      {activeSubTab === 'history' ? (
        <div className="space-y-3">
          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-3 flex flex-wrap items-center gap-2 text-xs">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="search"
                aria-label="Search sent email history"
                placeholder="Search subject, recipient, sender, message ID..."
                value={searchInput}
                onChange={(e) => { setSearchInput(e.target.value); setPage(1); }}
                className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-white"
              />
            </div>
            <select aria-label="Filter by delivery status" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white">
              <option value="all">All Statuses</option>
              <option value="queued">Queued</option>
              <option value="accepted">Accepted</option>
              <option value="delivered">Delivered</option>
              <option value="bounced">Bounced</option>
              <option value="failed">Failed</option>
              <option value="not_configured">Not Configured</option>
            </select>
            <select aria-label="Filter by record type" value={targetFilter} onChange={(e) => { setTargetFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white">
              <option value="all">All Records</option>
              {statusInfo.allowedTargets.map((t) => (
                <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>
              ))}
            </select>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
            {historyState.loading ? (
              <div className="p-6"><CRMLoadingState label="Loading sent email history..." /></div>
            ) : historyState.error ? (
              <div className="p-6"><CRMErrorState message={historyState.error} onRetry={loadHistory} /></div>
            ) : historyState.results.length === 0 ? (
              <div className="p-10 text-center space-y-2">
                <Mail className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
                <h3 className="text-sm font-semibold text-white">No outgoing emails logged yet</h3>
                <p className="text-xs text-slate-400">Sent emails from inquiries, leads, clients, and proposals appear here independently of any external inbox.</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs text-slate-200">
                  <thead className="bg-[#031019]/70 text-[11px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                    <tr>
                      <th className="py-3 px-4">Subject &amp; Record</th>
                      <th className="py-3 px-4">Recipient</th>
                      <th className="py-3 px-4">Sender &amp; Provider</th>
                      <th className="py-3 px-4">Status</th>
                      <th className="py-3 px-4">Timestamp</th>
                      <th className="py-3 px-4 text-right">View</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {historyState.results.map((log) => {
                      const badge = DELIVERY_BADGE[log.delivery_status] || DELIVERY_BADGE.accepted;
                      return (
                        <tr key={log.id} onClick={() => setSelectedLog(log)} className="hover:bg-white/[0.04] cursor-pointer">
                          <td className="py-3 px-4">
                            <div className="font-semibold text-white">{decodeDisplayText(log.subject)}</div>
                            <div className="text-[10px] font-mono text-slate-400">
                              {log.target_type}: {decodeDisplayText(log.target_label || log.target_id)}
                            </div>
                          </td>
                          <td className="py-3 px-4">
                            <div className="text-white">{log.recipient_email}</div>
                            {log.recipient_name ? <div className="text-[10px] text-slate-400">{decodeDisplayText(log.recipient_name)}</div> : null}
                          </td>
                          <td className="py-3 px-4">
                            <div>{log.sent_by_username}</div>
                            <div className="text-[10px] font-mono text-slate-400 uppercase">{log.provider}</div>
                          </td>
                          <td className="py-3 px-4">
                            <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${badge.cls}`}>{badge.label}</span>
                          </td>
                          <td className="py-3 px-4 font-mono text-[11px] text-slate-400">{formatInquiryDate(log.created_at)}</td>
                          <td className="py-3 px-4 text-right">
                            <button type="button" onClick={(e) => { e.stopPropagation(); setSelectedLog(log); }} aria-label={`Inspect email ${log.id}`} className="p-1.5 rounded-lg text-slate-300 hover:text-[#2DD8C9] cursor-pointer">
                              <Eye className="w-3.5 h-3.5" />
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {!historyState.loading && historyState.count > 0 ? (
              <div className="px-4 py-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-300">
                <span>Page <strong className="text-white">{historyState.page}</strong> of <strong className="text-white">{historyState.totalPages}</strong> ({historyState.count} emails)</span>
                <div className="flex items-center gap-2">
                  <button type="button" disabled={historyState.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronLeft className="w-3.5 h-3.5" /></button>
                  <button type="button" disabled={historyState.page >= historyState.totalPages} onClick={() => setPage((p) => Math.min(historyState.totalPages, p + 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronRight className="w-3.5 h-3.5" /></button>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* TAB: COMPOSE & SEND */}
      {activeSubTab === 'compose' ? (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 text-xs">
          <form onSubmit={handleSend} className="lg:col-span-2 rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-5 space-y-3">
            <h2 className="text-sm font-bold text-white">Compose Outbound Email</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="eml-target-type" className="text-slate-400 block mb-1">CRM Record Type *</label>
                <select
                  id="eml-target-type"
                  value={composeForm.target_type}
                  onChange={(e) => { setComposeForm({ ...composeForm, target_type: e.target.value, target_id: '', recipient_email: '' }); setPreviewData(null); }}
                  className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
                >
                  {statusInfo.allowedTargets.map((t) => (
                    <option key={t} value={t}>{t.charAt(0).toUpperCase() + t.slice(1)}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="eml-target-id" className="text-slate-400 block mb-1">Select Record *</label>
                <select
                  id="eml-target-id"
                  required
                  value={composeForm.target_id}
                  onChange={(e) => handleSelectTarget(e.target.value)}
                  className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
                >
                  <option value="">Choose {composeForm.target_type}...</option>
                  {currentTargets.map((item) => (
                    <option key={item.id} value={item.id}>{getTargetLabel(composeForm.target_type, item)}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="eml-recipient" className="text-slate-400 block mb-1">Recipient Email *</label>
                <input
                  id="eml-recipient"
                  type="email"
                  required
                  value={composeForm.recipient_email}
                  onChange={(e) => setComposeForm({ ...composeForm, recipient_email: e.target.value })}
                  className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
                />
              </div>
              <div>
                <label htmlFor="eml-template" className="text-slate-400 block mb-1">Reusable Template (optional)</label>
                <select
                  id="eml-template"
                  value={composeForm.template_id}
                  onChange={(e) => handleSelectTemplate(e.target.value)}
                  className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
                >
                  <option value="">No template (custom email)</option>
                  {templates.filter((t) => t.is_active).map((t) => (
                    <option key={t.id} value={t.id}>{t.name} ({t.category})</option>
                  ))}
                </select>
              </div>
            </div>
            <div>
              <label htmlFor="eml-subject" className="text-slate-400 block mb-1">Subject *</label>
              <input
                id="eml-subject"
                type="text"
                required
                maxLength={255}
                value={composeForm.subject}
                onChange={(e) => { setComposeForm({ ...composeForm, subject: e.target.value }); setPreviewData(null); }}
                className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
              />
            </div>
            <div>
              <label htmlFor="eml-body" className="text-slate-400 block mb-1">Message Body *</label>
              <textarea
                id="eml-body"
                rows={7}
                required
                maxLength={8000}
                value={composeForm.body}
                onChange={(e) => { setComposeForm({ ...composeForm, body: e.target.value }); setPreviewData(null); }}
                className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-y"
              />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
              <button type="button" disabled={previewBusy} onClick={handlePreview} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-[#2DD8C9]/40 text-[#2DD8C9] font-semibold cursor-pointer">
                <Eye className="w-3.5 h-3.5" />
                <span>{previewBusy ? 'Rendering...' : 'Preview Variables'}</span>
              </button>
              <button
                type="submit"
                disabled={sendBusy || !emailCfg.configured}
                title={!emailCfg.configured ? 'Configure an email provider in backend env vars first' : undefined}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-40"
              >
                <Send className="w-3.5 h-3.5" />
                <span>{sendBusy ? 'Submitting...' : (emailCfg.configured ? 'Send Outbound Email' : 'Provider Not Configured')}</span>
              </button>
            </div>
          </form>

          <div className="space-y-3">
            <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/85 p-4 space-y-2">
              <h3 className="font-semibold uppercase tracking-wider text-slate-400">Safe Template Variables</h3>
              <div className="flex flex-wrap gap-1.5">
                {statusInfo.safeVariables.map((v) => (
                  <button
                    key={v.key}
                    type="button"
                    title={v.description}
                    onClick={() => setComposeForm((prev) => ({ ...prev, body: `${prev.body}{{ ${v.key} }}` }))}
                    className="px-2 py-1 rounded bg-[#031019] border border-white/15 font-mono text-[10px] text-[#2DD8C9] hover:border-[#2DD8C9] cursor-pointer"
                  >
                    {`{{ ${v.key} }}`}
                  </button>
                ))}
              </div>
              <p className="text-[10px] text-slate-400">Click any variable to insert into body. Private notes &amp; credentials are never exposed.</p>
            </div>

            {previewData ? (
              <div role="region" aria-label="Email preview" className="rounded-xl border border-[#2DD8C9]/35 bg-[#031019]/80 p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="font-semibold text-[#2DD8C9]">Rendered Preview</h3>
                  {previewData.can_send ? (
                    <span className="inline-flex items-center gap-1 text-[10px] text-emerald-300"><CheckCircle2 className="w-3 h-3" /> Ready</span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-[10px] text-amber-300"><AlertTriangle className="w-3 h-3" /> Fix issues</span>
                  )}
                </div>
                {previewData.unknown_variables?.length > 0 ? (
                  <div className="text-rose-300 text-[11px]">Disallowed variables: {previewData.unknown_variables.join(', ')}</div>
                ) : null}
                {previewData.missing_variables?.length > 0 ? (
                  <div className="text-amber-200 text-[11px]">Missing values: {previewData.missing_variables.join(', ')}</div>
                ) : null}
                <div className="text-[11px] text-slate-400">To: <span className="text-white">{previewData.recipient_email || '—'}</span></div>
                <div className="text-white font-semibold">{previewData.subject}</div>
                <pre className="whitespace-pre-wrap font-sans text-slate-200 text-xs bg-[#0A1E2B]/70 border border-white/10 rounded-lg p-3">{previewData.body}</pre>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* TAB: TEMPLATES */}
      {activeSubTab === 'templates' ? (
        <div className="space-y-3 text-xs">
          {canManageTemplates ? (
            <div className="flex flex-wrap items-center justify-end gap-2">
              <button type="button" disabled={tplBusy} onClick={handleSeedDefaults} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] cursor-pointer">
                <Sparkles className="w-3.5 h-3.5 text-[#2DD8C9]" />
                <span>Load Starter Templates</span>
              </button>
              <button type="button" onClick={() => { setTplError(''); setTplModal({ mode: 'create', form: { ...EMPTY_TEMPLATE } }); }} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">
                <Plus className="w-3.5 h-3.5" />
                <span>New Template</span>
              </button>
            </div>
          ) : null}

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
            {templatesLoading ? (
              <div className="p-6"><CRMLoadingState label="Loading templates..." /></div>
            ) : templates.length === 0 ? (
              <div className="p-10 text-center space-y-2">
                <FileCode2 className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
                <h3 className="text-sm font-semibold text-white">No email templates yet</h3>
                <p className="text-xs text-slate-400">Create reusable templates with safe allowlisted variables or load starter templates.</p>
              </div>
            ) : (
              <div className="divide-y divide-white/[0.06]">
                {templates.map((tpl) => (
                  <div key={tpl.id} className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-white">{tpl.name}</span>
                        <span className="px-2 py-0.5 rounded bg-white/10 text-[10px] text-slate-200">{tpl.category}</span>
                        {!tpl.is_active ? <span className="px-2 py-0.5 rounded bg-rose-500/20 text-rose-200 text-[10px]">Inactive</span> : null}
                      </div>
                      <div className="text-slate-300 truncate">Subject: {tpl.subject_template}</div>
                      <div className="text-[10px] font-mono text-slate-400">Variables: {(tpl.allowed_variables || []).join(', ') || 'none'}</div>
                    </div>
                    {canManageTemplates ? (
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button type="button" onClick={() => { setTplError(''); setTplModal({ mode: 'edit', id: tpl.id, form: { name: tpl.name, slug: tpl.slug, category: tpl.category, subject_template: tpl.subject_template, body_template: tpl.body_template, is_active: tpl.is_active } }); }} className="p-2 rounded-lg border border-white/15 text-slate-200 hover:border-[#2DD8C9] cursor-pointer" aria-label={`Edit template ${tpl.name}`}>
                          <Pencil className="w-3.5 h-3.5" />
                        </button>
                        <button type="button" onClick={() => setConfirmDeleteTpl(tpl)} className="p-2 rounded-lg border border-rose-500/30 text-rose-200 hover:bg-rose-500/15 cursor-pointer" aria-label={`Delete template ${tpl.name}`}>
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      ) : null}

      {/* Email Log Detail Drawer */}
      {selectedLog ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm" onClick={() => setSelectedLog(null)}>
          <div role="dialog" aria-modal="true" aria-label="Outbound email detail" className="w-full max-w-xl h-full bg-[#0A1E2B] border-l border-white/15 shadow-2xl overflow-y-auto p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between border-b border-white/10 pb-3">
              <div>
                <div className="text-[11px] font-mono text-[#2DD8C9] uppercase">Email Log · {selectedLog.id}</div>
                <h2 className="text-base font-bold text-white">{decodeDisplayText(selectedLog.subject)}</h2>
              </div>
              <button type="button" onClick={() => setSelectedLog(null)} aria-label="Close email detail" className="p-2 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            <div className="grid grid-cols-2 gap-3 rounded-xl bg-[#031019]/70 border border-white/10 p-4">
              <div><span className="text-slate-400 block">Recipient</span><span className="text-white">{selectedLog.recipient_email}</span></div>
              <div><span className="text-slate-400 block">Sender (User)</span><span className="text-white">{selectedLog.sent_by_username}</span></div>
              <div><span className="text-slate-400 block">Provider</span><span className="text-white uppercase font-mono">{selectedLog.provider}</span></div>
              <div><span className="text-slate-400 block">Delivery Status</span><span className={`inline-block mt-0.5 px-2 py-0.5 rounded-full text-[10px] font-semibold border ${(DELIVERY_BADGE[selectedLog.delivery_status] || DELIVERY_BADGE.accepted).cls}`}>{(DELIVERY_BADGE[selectedLog.delivery_status] || DELIVERY_BADGE.accepted).label}</span></div>
              <div><span className="text-slate-400 block">Related Record</span><span className="text-[#2DD8C9] font-mono">{selectedLog.target_type}: {selectedLog.target_id}</span></div>
              <div><span className="text-slate-400 block">Timestamp</span><span className="text-white font-mono">{formatInquiryDate(selectedLog.created_at)}</span></div>
              {selectedLog.provider_message_id ? <div className="col-span-2"><span className="text-slate-400 block">Provider Message ID</span><span className="text-white font-mono break-all">{selectedLog.provider_message_id}</span></div> : null}
            </div>
            {selectedLog.status_evidence ? (
              <div className="rounded-lg border border-white/10 bg-white/5 p-3 text-slate-200"><strong className="text-white">Evidence:</strong> {selectedLog.status_evidence}</div>
            ) : null}
            {selectedLog.error_message ? (
              <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-3 text-rose-100"><strong>Error:</strong> {selectedLog.error_message}</div>
            ) : null}
            <div className="space-y-1">
              <div className="text-slate-400 font-semibold uppercase tracking-wider">Sent Message Body</div>
              <pre className="whitespace-pre-wrap font-sans text-slate-200 bg-[#031019]/70 border border-white/10 rounded-xl p-4">{selectedLog.body_text}</pre>
            </div>
          </div>
        </div>
      ) : null}

      {/* Create/Edit Template Modal */}
      {tplModal ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setTplModal(null)}>
          <div role="dialog" aria-modal="true" aria-label={tplModal.mode === 'create' ? 'Create email template' : 'Edit email template'} className="w-full max-w-lg rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="text-base font-bold text-white">{tplModal.mode === 'create' ? 'New Email Template' : 'Edit Email Template'}</h2>
              <button type="button" onClick={() => setTplModal(null)} className="p-1.5 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            {tplError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-rose-100">{tplError}</div> : null}
            <form onSubmit={handleSaveTemplate} className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div><label htmlFor="tpl-name" className="text-slate-400 block mb-1">Name *</label><input id="tpl-name" type="text" required value={tplModal.form.name} onChange={(e) => setTplModal({ ...tplModal, form: { ...tplModal.form, name: e.target.value } })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label htmlFor="tpl-cat" className="text-slate-400 block mb-1">Category</label><select id="tpl-cat" value={tplModal.form.category} onChange={(e) => setTplModal({ ...tplModal, form: { ...tplModal.form, category: e.target.value } })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">{CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
              </div>
              <div><label htmlFor="tpl-subj" className="text-slate-400 block mb-1">Subject Template *</label><input id="tpl-subj" type="text" required value={tplModal.form.subject_template} onChange={(e) => setTplModal({ ...tplModal, form: { ...tplModal.form, subject_template: e.target.value } })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label htmlFor="tpl-body" className="text-slate-400 block mb-1">Body Template *</label><textarea id="tpl-body" rows={6} required value={tplModal.form.body_template} onChange={(e) => setTplModal({ ...tplModal, form: { ...tplModal.form, body_template: e.target.value } })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-y" /></div>
              <label className="inline-flex items-center gap-2 text-slate-200 cursor-pointer"><input type="checkbox" checked={tplModal.form.is_active} onChange={(e) => setTplModal({ ...tplModal, form: { ...tplModal.form, is_active: e.target.checked } })} /><span>Template active</span></label>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setTplModal(null)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={tplBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{tplBusy ? 'Saving...' : 'Save Template'}</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
      {/* Confirm Template Delete */}
      <ConfirmationModal
        isOpen={Boolean(confirmDeleteTpl)}
        onClose={() => setConfirmDeleteTpl(null)}
        onConfirm={handleDeleteTemplate}
        title="Delete Email Template"
        message={`Delete reusable template "${confirmDeleteTpl?.name || ''}"? Past sent email logs will remain intact.`}
        confirmText="Delete Template"
        cancelText="Cancel"
        isDestructive
      />
    </CRMLayout>
  );
}
