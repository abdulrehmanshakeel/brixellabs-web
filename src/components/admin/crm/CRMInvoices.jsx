import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Banknote,
  Ban,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  History,
  Plus,
  ReceiptText,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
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

const CURRENCIES = ['USD', 'EUR', 'GBP', 'PKR', 'CAD', 'AUD', 'AED'];
const PAYMENT_METHODS = [
  'Bank Transfer (SWIFT)',
  'Bank Transfer (ACH)',
  'Wire Transfer',
  'Local Bank Transfer',
  'Check',
  'Cash',
  'Other',
];

const STATUS_BADGE = {
  Draft: 'bg-white/5 text-slate-200 border-white/15',
  Sent: 'bg-sky-400/15 text-sky-200 border-sky-400/35',
  Unpaid: 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  'Partially Paid': 'bg-purple-400/15 text-purple-200 border-purple-400/35',
  Paid: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  Overdue: 'bg-rose-500/20 text-rose-200 border-rose-500/40',
  Cancelled: 'bg-slate-600/20 text-slate-400 border-slate-500/30',
};

function todayIso() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function plusDaysIso(days) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

const EMPTY_LINE = { description: '', quantity: '1', rate: '' };

function makeEmptyCreate() {
  return {
    invoice_number: '',
    client: '',
    project: '',
    deal: '',
    issue_date: todayIso(),
    due_date: plusDaysIso(15),
    currency: 'USD',
    discount_percent: '0',
    tax_percent: '0',
    recipient_email: '',
    notes: 'Payment via approved bank transfer only. Do not send payment card details via email.',
    line_items: [{ ...EMPTY_LINE }],
  };
}

export default function CRMInvoices({ onNavigateTab, crmProfile, showToast }) {
  const [listState, setListState] = useState({
    loading: true,
    error: null,
    httpStatus: null,
    results: [],
    count: 0,
    page: 1,
    totalPages: 1,
    summary: { total: 0, draft: 0, sent: 0, unpaid: 0, partially_paid: 0, paid: 0, overdue: 0, cancelled: 0, outstanding_by_currency: [] },
    emailStatus: { configured: false, reason: 'Checking email integration...' },
  });

  const [clientsOptions, setClientsOptions] = useState([]);
  const [projectsOptions, setProjectsOptions] = useState([]);
  const [dealsOptions, setDealsOptions] = useState([]);

  const [searchInput, setSearchInput] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [currencyFilter, setCurrencyFilter] = useState('ALL');
  const [sortBy, setSortBy] = useState('-created_at');
  const [page, setPage] = useState(1);

  const [selectedId, setSelectedId] = useState(null);
  const [detailState, setDetailState] = useState({ loading: false, error: null, data: null });
  const [detailFeedback, setDetailFeedback] = useState(null);
  const [detailBusy, setDetailBusy] = useState(false);

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(makeEmptyCreate);
  const [createError, setCreateError] = useState('');
  const [createBusy, setCreateBusy] = useState(false);

  const [isPayOpen, setIsPayOpen] = useState(false);
  const [payForm, setPayForm] = useState({ amount: '', payment_date: todayIso(), method: PAYMENT_METHODS[0], reference: '', notes: '' });
  const [payError, setPayError] = useState('');

  const [cancelTarget, setCancelTarget] = useState(null);
  const [cancelReason, setCancelReason] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const seqRef = useRef(0);
  const detailSeqRef = useRef(0);

  const loadInvoices = useCallback(async () => {
    const seq = ++seqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, httpStatus: null }));
    const res = await apiClient.getCRMInvoices({
      q: searchInput.trim() || undefined,
      status: statusFilter !== 'all' ? statusFilter : undefined,
      currency: currencyFilter !== 'ALL' ? currencyFilter : undefined,
      sort: sortBy,
      page,
      page_size: 15,
    });
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setListState((prev) => ({
        ...prev,
        loading: false,
        httpStatus: res.status || (res.networkError ? 0 : 500),
        error: res.networkError ? 'Cannot reach server.' : res.error || 'Failed to load invoices.',
      }));
      return;
    }
    setListState({
      loading: false,
      error: null,
      httpStatus: 200,
      results: res.data.results || [],
      count: res.data.count ?? 0,
      page: res.data.page ?? page,
      totalPages: res.data.total_pages ?? 1,
      summary: res.data.summary || { total: 0, draft: 0, sent: 0, unpaid: 0, partially_paid: 0, paid: 0, overdue: 0, cancelled: 0, outstanding_by_currency: [] },
      emailStatus: res.data.email_status || { configured: false, reason: 'Email integration not configured.' },
    });
  }, [searchInput, statusFilter, currencyFilter, sortBy, page]);

  useEffect(() => {
    loadInvoices();
    return () => { seqRef.current += 1; };
  }, [loadInvoices]);

  useEffect(() => {
    let active = true;
    (async () => {
      const [cRes, pRes, dRes] = await Promise.all([
        apiClient.getCRMClients({ page_size: 100 }),
        apiClient.getCRMProjects({ page_size: 100 }),
        apiClient.getCRMDeals({ page_size: 100 }),
      ]);
      if (!active) return;
      if (cRes.ok) setClientsOptions(Array.isArray(cRes.data) ? cRes.data : (cRes.data?.results || []));
      if (pRes.ok) setProjectsOptions(Array.isArray(pRes.data) ? pRes.data : (pRes.data?.results || []));
      if (dRes.ok) setDealsOptions(Array.isArray(dRes.data) ? dRes.data : (dRes.data?.results || []));
    })();
    return () => { active = false; };
  }, []);

  const openDetail = useCallback(async (id, { preserveFeedback = false } = {}) => {
    if (!id) return;
    const seq = ++detailSeqRef.current;
    setSelectedId(id);
    if (!preserveFeedback) setDetailFeedback(null);
    setDetailState((prev) => ({ loading: !preserveFeedback, error: null, data: preserveFeedback ? prev.data : null }));
    const res = await apiClient.getCRMInvoice(id);
    if (seq !== detailSeqRef.current) return;
    if (!res.ok) {
      setDetailState((prev) => ({
        loading: false,
        error: preserveFeedback ? null : (res.error || 'Could not load invoice.'),
        data: preserveFeedback ? prev.data : null,
      }));
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
  }, []);

  const closeDetail = () => {
    detailSeqRef.current += 1;
    setSelectedId(null);
    setDetailFeedback(null);
    setIsPayOpen(false);
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreateError('');
    if (!createForm.client) { setCreateError('Select a client.'); return; }
    if (createForm.due_date < createForm.issue_date) { setCreateError('Due date cannot be earlier than issue date.'); return; }
    const validItems = createForm.line_items.filter((li) => li.description.trim() && li.rate !== '');
    if (validItems.length === 0) { setCreateError('Add at least one line item with description and rate.'); return; }

    setCreateBusy(true);
    const res = await apiClient.createCRMInvoice({
      invoice_number: createForm.invoice_number.trim() || undefined,
      client: createForm.client,
      project: createForm.project || null,
      deal: createForm.deal || null,
      issue_date: createForm.issue_date,
      due_date: createForm.due_date,
      currency: createForm.currency,
      discount_percent: createForm.discount_percent || '0',
      tax_percent: createForm.tax_percent || '0',
      recipient_email: createForm.recipient_email.trim(),
      notes: createForm.notes.trim(),
      line_items: validItems.map((li) => ({
        description: li.description.trim(),
        quantity: li.quantity || '1',
        rate: li.rate,
      })),
    });
    setCreateBusy(false);
    if (!res.ok) { setCreateError(res.error || 'Could not create invoice.'); return; }
    setIsCreateOpen(false);
    setCreateForm(makeEmptyCreate());
    setFeedback({ type: 'success', message: `Draft invoice ${res.data.invoice_number} created (${res.data.currency} ${Number(res.data.total).toLocaleString()}).` });
    showToast?.(`Invoice ${res.data.invoice_number} created.`, 'success');
    loadInvoices();
  };

  const handleRecordPayment = async (e) => {
    e.preventDefault();
    if (!detailState.data) return;
    setPayError('');
    const amt = Number(payForm.amount);
    if (!Number.isFinite(amt) || amt <= 0) { setPayError('Payment amount must be greater than zero.'); return; }
    setDetailBusy(true);
    const res = await apiClient.recordCRMInvoicePayment(detailState.data.id, {
      amount: amt.toFixed(2),
      payment_date: payForm.payment_date,
      method: payForm.method,
      reference: payForm.reference.trim(),
      notes: payForm.notes.trim(),
    });
    setDetailBusy(false);
    if (!res.ok) { setPayError(res.error || 'Could not record payment.'); return; }
    setIsPayOpen(false);
    setDetailState({ loading: false, error: null, data: res.data.invoice });
    setDetailFeedback({ type: 'success', message: `Payment recorded. Invoice status is now '${res.data.invoice.status}'.` });
    loadInvoices();
  };

  const handleStatusTransition = async (nextStatus, reason = '') => {
    if (!detailState.data) return;
    setDetailBusy(true);
    const res = await apiClient.transitionCRMInvoiceStatus(detailState.data.id, nextStatus, reason);
    setDetailBusy(false);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Status transition failed.' });
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data });
    setDetailFeedback({ type: 'success', message: `Invoice status updated to '${nextStatus}'.` });
    loadInvoices();
  };

  const handleSendEmail = async () => {
    if (!detailState.data) return;
    setDetailBusy(true);
    setDetailFeedback(null);
    const res = await apiClient.sendCRMInvoiceEmail(detailState.data.id);
    setDetailBusy(false);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not send invoice email — status was NOT changed to Sent.' });
      openDetail(detailState.data.id, { preserveFeedback: true });
      loadInvoices();
      return;
    }
    setDetailState({ loading: false, error: null, data: res.data.invoice });
    setDetailFeedback({ type: 'success', message: `Invoice email submitted (${res.data.delivery_status}) and logged in Email Center.` });
    loadInvoices();
  };

  const handleDownloadPdf = async (inv) => {
    const res = await apiClient.downloadCRMInvoicePdf(inv.id, inv.invoice_number);
    if (!res.ok) {
      showToast?.(res.error || 'PDF export failed.', 'error');
    } else {
      showToast?.(`Downloaded ${inv.invoice_number}.pdf`, 'success');
    }
  };

  const handleCheckOverdue = async () => {
    const res = await apiClient.checkCRMOverdueInvoices();
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Overdue check failed.' });
      return;
    }
    setFeedback({
      type: 'success',
      message: `Overdue scan complete: ${res.data.flagged_overdue} invoice(s) marked Overdue, ${res.data.notifications_created} alert(s) created.`,
    });
    if (selectedId) openDetail(selectedId, { preserveFeedback: true });
    loadInvoices();
  };

  const handleDeleteDraft = async () => {
    if (!confirmDelete) return;
    const inv = confirmDelete;
    setConfirmDelete(null);
    const res = await apiClient.deleteCRMInvoice(inv.id);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not delete invoice.' });
      return;
    }
    closeDetail();
    setFeedback({ type: 'success', message: `Draft invoice ${inv.invoice_number} deleted.` });
    loadInvoices();
  };

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: 'Invoices & Payments' },
  ];

  // Lightweight preview only — server ALWAYS recomputes with Decimal ROUND_HALF_UP
  const previewSubtotal = createForm.line_items.reduce((acc, li) => {
    const q = Number(li.quantity || 0);
    const r = Number(li.rate || 0);
    return acc + (Number.isFinite(q) && Number.isFinite(r) ? q * r : 0);
  }, 0);
  const previewDisc = previewSubtotal * (Number(createForm.discount_percent || 0) / 100);
  const previewTax = Math.max(0, previewSubtotal - previewDisc) * (Number(createForm.tax_percent || 0) / 100);
  const previewTotal = Math.max(0, previewSubtotal - previewDisc) + previewTax;

  return (
    <CRMLayout
      title="Invoices & Payments"
      subtitle="Internal invoicing & manual payment record-keeping (no payment gateway or card storage)."
      breadcrumbs={breadcrumbs}
      roleLabel={crmProfile?.role_label || null}
      actions={
        <>
          <button type="button" onClick={handleCheckOverdue} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-amber-400/35 bg-amber-950/30 text-amber-200 text-xs font-medium cursor-pointer"><Clock className="w-3.5 h-3.5" /><span>Scan Overdue</span></button>
          <button type="button" onClick={loadInvoices} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white text-xs font-medium cursor-pointer"><RefreshCw className={`w-3.5 h-3.5 ${listState.loading ? 'animate-spin' : ''}`} /><span>Refresh</span></button>
          <button type="button" onClick={() => { setCreateError(''); setCreateForm(makeEmptyCreate()); setIsCreateOpen(true); }} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer"><Plus className="w-3.5 h-3.5" /><span>New Invoice</span></button>
        </>
      }
      onNavigateTab={onNavigateTab}
    >
      {listState.httpStatus === 401 || listState.httpStatus === 403 ? (
        <CRMUnauthorizedState
          statusCode={listState.httpStatus}
          message="Invoices & Payments are strictly restricted to CRM Admin accounts."
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
      ) : (
        <>
          <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />

          <div className="rounded-xl border border-[#2DD8C9]/25 bg-[#0A1E2B]/80 px-4 py-2.5 flex items-start gap-2.5 text-xs text-slate-200">
            <ShieldCheck className="w-4 h-4 text-[#2DD8C9] shrink-0 mt-0.5" />
            <span>
              <strong className="text-white">Internal Ledger Only:</strong> Zero payment gateways connected. Never store credit/debit card details. Invoices are marked <em>Paid</em> or <em>Partially Paid</em> solely when an authorized payment entry is recorded.
            </span>
          </div>

          {!listState.emailStatus?.configured ? (
            <div role="status" className="rounded-xl border border-amber-400/35 bg-amber-950/30 px-4 py-3 flex items-start gap-2.5 text-xs text-amber-100">
              <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold text-white">Email Center not configured</p>
                <p className="opacity-90">{listState.emailStatus.reason} You can still create invoices, download PDFs, and record payments — invoices will never be falsely marked Sent.</p>
              </div>
            </div>
          ) : null}

          <div className="space-y-2">
            {(listState.summary.outstanding_by_currency || []).length > 0 ? (
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-300">
                <span>Outstanding Balance:</span>
                {listState.summary.outstanding_by_currency.map((c) => (
                  <span key={c.currency} className="px-2 py-0.5 rounded bg-[#0A1E2B] border border-[#2DD8C9]/30 text-[#2DD8C9] font-mono">
                    {c.currency} {Number(c.balance).toLocaleString()}
                  </span>
                ))}
              </div>
            ) : null}
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
              {[
                { label: 'Total', value: listState.summary.total, filter: 'all' },
                { label: 'Draft', value: listState.summary.draft, filter: 'Draft' },
                { label: 'Sent', value: listState.summary.sent, filter: 'Sent' },
                { label: 'Unpaid', value: listState.summary.unpaid, filter: 'Unpaid' },
                { label: 'Partial', value: listState.summary.partially_paid, filter: 'Partially Paid' },
                { label: 'Paid', value: listState.summary.paid, filter: 'Paid' },
                { label: 'Overdue', value: listState.summary.overdue, filter: 'Overdue', danger: listState.summary.overdue > 0 },
              ].map((c) => (
                <button key={c.label} type="button" onClick={() => { setStatusFilter(c.filter); setPage(1); }} className={`text-left rounded-xl border p-3 cursor-pointer ${statusFilter === c.filter && c.filter !== 'all' ? 'border-[#2DD8C9] bg-[#2DD8C9]/10' : c.danger ? 'border-rose-500/40 bg-rose-950/25' : 'border-white/10 bg-[#0A1E2B]/85'}`}>
                  <div className="text-[11px] text-slate-400">{c.label}</div>
                  <div className={`text-xl font-bold mt-0.5 ${c.danger ? 'text-rose-200' : 'text-white'}`}>{c.value}</div>
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-3 flex flex-wrap items-center gap-2 text-xs">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input type="search" aria-label="Search invoices" placeholder="Search invoice #, client, project, deal..." value={searchInput} onChange={(e) => { setSearchInput(e.target.value); setPage(1); }} className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-white" />
            </div>
            <select aria-label="Filter by currency" value={currencyFilter} onChange={(e) => { setCurrencyFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
              <option value="ALL">All Currencies</option>
              {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <select aria-label="Sort invoices" value={sortBy} onChange={(e) => { setSortBy(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
              <option value="-created_at">Newest First</option>
              <option value="due_date">Due Date (Earliest)</option>
              <option value="-due_date">Due Date (Latest)</option>
              <option value="-total">Highest Total</option>
              <option value="-balance">Highest Balance</option>
              <option value="issue_date">Issue Date (Oldest)</option>
            </select>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
            {listState.loading ? <div className="p-6"><CRMLoadingState label="Loading invoices..." /></div> : listState.error ? <div className="p-6"><CRMErrorState message={listState.error} onRetry={loadInvoices} /></div> : listState.results.length === 0 ? (
              <div className="p-10 text-center space-y-2">
                <ReceiptText className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
                <h3 className="text-sm font-semibold text-white">
                  {(searchInput.trim() || statusFilter !== 'all' || currencyFilter !== 'ALL') ? 'No invoices match your filters' : 'No invoices yet'}
                </h3>
                <p className="text-xs text-slate-400">
                  {(searchInput.trim() || statusFilter !== 'all' || currencyFilter !== 'ALL')
                    ? 'Try clearing your search or status/currency filters.'
                    : 'Create an invoice linked to a client (and optionally a project or deal).'}
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs text-slate-200">
                  <thead className="bg-[#031019]/70 text-[11px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                    <tr>
                      <th className="py-3 px-4">Invoice #</th>
                      <th className="py-3 px-4">Client</th>
                      <th className="py-3 px-4">Total</th>
                      <th className="py-3 px-4">Balance</th>
                      <th className="py-3 px-4">Status</th>
                      <th className="py-3 px-4">Due Date</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {listState.results.map((inv) => (
                      <tr key={inv.id} onClick={() => openDetail(inv.id)} className="hover:bg-white/[0.04] cursor-pointer">
                        <td className="py-3 px-4 font-mono font-semibold text-white">{inv.invoice_number}</td>
                        <td className="py-3 px-4">
                          <div className="text-white">{decodeDisplayText(inv.client_name)}</div>
                          {inv.project_name ? <div className="text-[10px] text-slate-400">Project: {decodeDisplayText(inv.project_name)}</div> : null}
                        </td>
                        <td className="py-3 px-4 font-mono text-white">{inv.currency} {Number(inv.total).toLocaleString()}</td>
                        <td className="py-3 px-4 font-mono text-[#2DD8C9] font-semibold">{inv.currency} {Number(inv.balance).toLocaleString()}</td>
                        <td className="py-3 px-4"><span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${STATUS_BADGE[inv.status] || STATUS_BADGE.Draft}`}>{inv.status}</span></td>
                        <td className="py-3 px-4 font-mono text-[11px] text-slate-300">{inv.due_date}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {!listState.loading && listState.count > 0 ? (
              <div className="px-4 py-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-300">
                <span>Page <strong className="text-white">{listState.page}</strong> of <strong className="text-white">{listState.totalPages}</strong> ({listState.count} invoices)</span>
                <div className="flex items-center gap-2">
                  <button type="button" aria-label="Previous invoices page" disabled={listState.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronLeft className="w-3.5 h-3.5" /></button>
                  <button type="button" aria-label="Next invoices page" disabled={listState.page >= listState.totalPages} onClick={() => setPage((p) => Math.min(listState.totalPages, p + 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronRight className="w-3.5 h-3.5" /></button>
                </div>
              </div>
            ) : null}
          </div>
        </>
      )}

      {/* Invoice Detail Drawer */}
      {selectedId ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm" onClick={closeDetail}>
          <div role="dialog" aria-modal="true" aria-label="Invoice detail" className="w-full max-w-2xl h-full bg-[#0A1E2B] border-l border-white/15 shadow-2xl overflow-y-auto p-6 space-y-5 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between border-b border-white/10 pb-3">
              <div>
                <div className="text-[11px] font-mono text-[#2DD8C9] uppercase">Invoice</div>
                <h2 className="text-base font-bold text-white">{detailState.data ? detailState.data.invoice_number : 'Loading...'}</h2>
              </div>
              <button type="button" onClick={closeDetail} aria-label="Close invoice detail" className="p-2 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            <CRMFeedbackBanner type={detailFeedback?.type} message={detailFeedback?.message} onDismiss={() => setDetailFeedback(null)} />
            {detailState.loading ? <CRMLoadingState label="Loading invoice..." /> : detailState.error ? <CRMErrorState message={detailState.error} onRetry={() => openDetail(selectedId)} /> : detailState.data ? (
              <div className="space-y-4">
                {detailState.data.last_send_error ? (
                  <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-3 text-rose-100"><strong>Last Send Error:</strong> {detailState.data.last_send_error}</div>
                ) : null}

                <div className="flex flex-wrap items-center gap-2">
                  <span className={`px-2.5 py-1 rounded-full font-semibold border ${STATUS_BADGE[detailState.data.status] || STATUS_BADGE.Draft}`}>Status: {detailState.data.status}</span>
                  <button type="button" onClick={() => handleDownloadPdf(detailState.data)} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/15 bg-white/5 text-white cursor-pointer"><Download className="w-3.5 h-3.5" /><span>Download PDF</span></button>
                  {!['Cancelled', 'Paid'].includes(detailState.data.status) ? (
                    <>
                      <button type="button" disabled={detailBusy} onClick={handleSendEmail} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer"><Send className="w-3.5 h-3.5" /><span>Send Email</span></button>
                      <button type="button" disabled={detailBusy} onClick={() => { setPayError(''); setPayForm({ amount: String(detailState.data.balance), payment_date: todayIso(), method: PAYMENT_METHODS[0], reference: '', notes: '' }); setIsPayOpen(true); }} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 text-[#031422] font-semibold cursor-pointer"><Banknote className="w-3.5 h-3.5" /><span>Record Payment</span></button>
                    </>
                  ) : null}
                  {detailState.data.status === 'Draft' ? (
                    <button type="button" disabled={detailBusy} onClick={() => handleStatusTransition('Unpaid')} className="px-2.5 py-1.5 rounded-lg border border-amber-400/40 text-amber-200 cursor-pointer">Mark Unpaid</button>
                  ) : null}
                  {!['Cancelled', 'Paid'].includes(detailState.data.status) && Number(detailState.data.paid_amount) === 0 ? (
                    <button type="button" disabled={detailBusy} onClick={() => { setCancelReason(''); setCancelTarget(detailState.data); }} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rose-500/40 text-rose-200 cursor-pointer"><Ban className="w-3 h-3" /><span>Cancel</span></button>
                  ) : null}
                  {detailState.data.status === 'Draft' && Number(detailState.data.paid_amount) === 0 ? (
                    <button type="button" onClick={() => setConfirmDelete(detailState.data)} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rose-500/35 text-rose-200 cursor-pointer"><Trash2 className="w-3 h-3" /><span>Delete Draft</span></button>
                  ) : null}
                </div>

                {/* Totals Grid */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 rounded-xl border border-white/10 bg-[#031019]/70 p-4">
                  <div><span className="text-slate-400 block">Subtotal</span><span className="font-mono text-white">{detailState.data.currency} {Number(detailState.data.subtotal).toLocaleString()}</span></div>
                  <div><span className="text-slate-400 block">Discount / Tax</span><span className="font-mono text-white">{detailState.data.discount_percent}% / {detailState.data.tax_percent}%</span></div>
                  <div><span className="text-slate-400 block">Total / Paid</span><span className="font-mono text-white">{Number(detailState.data.total).toLocaleString()} / {Number(detailState.data.paid_amount).toLocaleString()}</span></div>
                  <div><span className="text-slate-400 block">Balance Due</span><span className="font-mono text-[#2DD8C9] font-bold">{detailState.data.currency} {Number(detailState.data.balance).toLocaleString()}</span></div>
                </div>

                {/* Line Items */}
                <div className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2">
                  <h3 className="font-semibold uppercase tracking-wider text-slate-400">Line Items</h3>
                  <ul className="divide-y divide-white/[0.06]">
                    {(detailState.data.line_items || []).map((li, i) => (
                      <li key={i} className="py-2 flex items-center justify-between gap-2">
                        <span className="text-slate-200">{decodeDisplayText(li.description)} <span className="text-slate-400 font-mono">({li.quantity} × {li.rate})</span></span>
                        <span className="font-mono text-white">{detailState.data.currency} {Number(li.amount).toLocaleString()}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                {/* Recorded Payments */}
                <section aria-label="Recorded payments" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2">
                  <h3 className="font-semibold uppercase tracking-wider text-slate-400">Recorded Payments ({(detailState.data.payments || []).length})</h3>
                  {(detailState.data.payments || []).length === 0 ? (
                    <p className="text-slate-400">No payments recorded yet.</p>
                  ) : (
                    <ul className="space-y-1.5">
                      {detailState.data.payments.map((p) => (
                        <li key={p.id} className="rounded-lg bg-[#0A1E2B]/80 border border-white/10 p-3 flex items-center justify-between gap-2">
                          <div>
                            <div className="font-semibold text-white">{p.method} {p.reference ? `· ${p.reference}` : ''}</div>
                            <div className="text-[10px] font-mono text-slate-400">{p.payment_date} · Recorded by {p.recorded_by_username}</div>
                          </div>
                          <span className="font-mono text-emerald-300 font-bold">{detailState.data.currency} {Number(p.amount).toLocaleString()}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                {/* Activity */}
                <section aria-label="Invoice activity history" className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-2">
                  <div className="flex items-center gap-2"><History className="w-4 h-4 text-[#2DD8C9]" /><h3 className="font-semibold uppercase tracking-wider text-slate-400">Activity ({(detailState.data.activities || []).length})</h3></div>
                  <ul className="space-y-1.5">
                    {(detailState.data.activities || []).map((a) => (
                      <li key={a.id} className="rounded-lg bg-[#0A1E2B]/80 border border-white/10 p-2.5">
                        <div className="flex justify-between gap-2"><span className="font-semibold text-white">{a.action}</span><span className="text-[10px] font-mono text-slate-400">{a.actor}</span></div>
                        <p className="text-slate-200 mt-0.5">{decodeDisplayText(a.summary)}</p>
                        <div className="text-[10px] font-mono text-slate-400">{formatInquiryDate(a.created_at)}</div>
                      </li>
                    ))}
                  </ul>
                </section>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Create Invoice Modal */}
      {isCreateOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setIsCreateOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Create invoice" className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="text-base font-bold text-white">Create Draft Invoice</h2>
              <button type="button" aria-label="Close create invoice modal" onClick={() => setIsCreateOpen(false)} className="p-1.5 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            {createError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-rose-100">{createError}</div> : null}
            <form onSubmit={handleCreate} className="space-y-3">
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-slate-400 block mb-1">Client *</label>
                  <select
                    required
                    value={createForm.client}
                    onChange={(e) => {
                      const nextClient = e.target.value;
                      setCreateForm((prev) => ({
                        ...prev,
                        client: nextClient,
                        project: projectsOptions.some((p) => p.id === prev.project && (!p.client || p.client === nextClient)) ? prev.project : '',
                        deal: dealsOptions.some((d) => d.id === prev.deal && (!d.client || d.client === nextClient)) ? prev.deal : '',
                      }));
                    }}
                    className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"
                  >
                    <option value="">Choose client...</option>
                    {clientsOptions.map((c) => <option key={c.id} value={c.id}>{decodeDisplayText(c.company_name || c.contact_name)}</option>)}
                  </select>
                </div>
                <div>
                  <label className="text-slate-400 block mb-1">Project (optional)</label>
                  <select value={createForm.project} onChange={(e) => setCreateForm({ ...createForm, project: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                    <option value="">None</option>
                    {projectsOptions
                      .filter((p) => !createForm.client || !p.client || p.client === createForm.client)
                      .map((p) => <option key={p.id} value={p.id}>{decodeDisplayText(p.name)}</option>)}
                  </select>
                </div>
                <div>
                  <label className="text-slate-400 block mb-1">Deal (optional)</label>
                  <select value={createForm.deal} onChange={(e) => setCreateForm({ ...createForm, deal: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                    <option value="">None</option>
                    {dealsOptions
                      .filter((d) => !createForm.client || !d.client || d.client === createForm.client)
                      .map((d) => <option key={d.id} value={d.id}>{decodeDisplayText(d.title)}</option>)}
                  </select>
                </div>
                <div><label className="text-slate-400 block mb-1">Invoice # (auto if blank)</label><input type="text" value={createForm.invoice_number} onChange={(e) => setCreateForm({ ...createForm, invoice_number: e.target.value })} placeholder="INV-2026-0001" className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Issue Date *</label><input type="date" required value={createForm.issue_date} onChange={(e) => setCreateForm({ ...createForm, issue_date: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Due Date *</label><input type="date" required value={createForm.due_date} onChange={(e) => setCreateForm({ ...createForm, due_date: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Currency</label><select value={createForm.currency} onChange={(e) => setCreateForm({ ...createForm, currency: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">{CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
                <div><label className="text-slate-400 block mb-1">Discount %</label><input type="number" min="0" max="100" step="0.01" value={createForm.discount_percent} onChange={(e) => setCreateForm({ ...createForm, discount_percent: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label className="text-slate-400 block mb-1">Tax %</label><input type="number" min="0" max="100" step="0.01" value={createForm.tax_percent} onChange={(e) => setCreateForm({ ...createForm, tax_percent: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              </div>
              <div>
                <label className="text-slate-400 block mb-1">Recipient Email Override (optional — defaults to client email)</label>
                <input type="email" value={createForm.recipient_email} onChange={(e) => setCreateForm({ ...createForm, recipient_email: e.target.value })} placeholder="billing@client.com" className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between"><span className="text-slate-400 font-semibold">Line Items</span><button type="button" onClick={() => setCreateForm((p) => ({ ...p, line_items: [...p.line_items, { ...EMPTY_LINE }] }))} className="text-[#2DD8C9] hover:underline cursor-pointer">+ Add Line</button></div>
                {createForm.line_items.map((li, idx) => (
                  <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                    <input type="text" required placeholder="Description" value={li.description} onChange={(e) => setCreateForm((p) => ({ ...p, line_items: p.line_items.map((x, i) => (i === idx ? { ...x, description: e.target.value } : x)) }))} className="col-span-6 rounded bg-[#031019] border border-white/15 px-2.5 py-1.5 text-white" />
                    <input type="number" min="0.0001" step="any" required placeholder="Qty" value={li.quantity} onChange={(e) => setCreateForm((p) => ({ ...p, line_items: p.line_items.map((x, i) => (i === idx ? { ...x, quantity: e.target.value } : x)) }))} className="col-span-2 rounded bg-[#031019] border border-white/15 px-2 py-1.5 text-white" />
                    <input type="number" min="0" step="any" required placeholder="Rate" value={li.rate} onChange={(e) => setCreateForm((p) => ({ ...p, line_items: p.line_items.map((x, i) => (i === idx ? { ...x, rate: e.target.value } : x)) }))} className="col-span-3 rounded bg-[#031019] border border-white/15 px-2 py-1.5 text-white" />
                    {createForm.line_items.length > 1 ? <button type="button" aria-label={`Remove line item ${idx + 1}`} onClick={() => setCreateForm((p) => ({ ...p, line_items: p.line_items.filter((_, i) => i !== idx) }))} className="col-span-1 text-slate-400 hover:text-rose-300 cursor-pointer"><X className="w-4 h-4" /></button> : null}
                  </div>
                ))}
                <div className="text-right font-mono text-[#2DD8C9]">Preview Total (authoritative value computed on server): {createForm.currency} {previewTotal.toFixed(2)}</div>
              </div>

              <div><label className="text-slate-400 block mb-1">Invoice Notes (no card numbers)</label><textarea rows={2} value={createForm.notes} onChange={(e) => setCreateForm({ ...createForm, notes: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-none" /></div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setIsCreateOpen(false)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={createBusy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{createBusy ? 'Creating...' : 'Create Invoice'}</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}

      {/* Record Manual Payment Modal */}
      {isPayOpen && detailState.data ? (
        <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setIsPayOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Record payment" className="w-full max-w-md rounded-2xl border border-emerald-400/35 bg-[#0A1E2B] p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-2">
              <h2 className="text-base font-bold text-white">Record Manual Payment</h2>
              <button type="button" aria-label="Close record payment modal" onClick={() => setIsPayOpen(false)} className="p-1 rounded text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            {payError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-rose-100">{payError}</div> : null}
            <form onSubmit={handleRecordPayment} className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div><label htmlFor="pay-amount" className="text-slate-400 block mb-1">Amount ({detailState.data.currency}) *</label><input id="pay-amount" type="number" min="0.01" step="0.01" max={detailState.data.balance} required value={payForm.amount} onChange={(e) => setPayForm({ ...payForm, amount: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label htmlFor="pay-date" className="text-slate-400 block mb-1">Payment Date *</label><input id="pay-date" type="date" required value={payForm.payment_date} onChange={(e) => setPayForm({ ...payForm, payment_date: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              </div>
              <div><label htmlFor="pay-method" className="text-slate-400 block mb-1">Method (no card details)</label><select id="pay-method" value={payForm.method} onChange={(e) => setPayForm({ ...payForm, method: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">{PAYMENT_METHODS.map((m) => <option key={m} value={m}>{m}</option>)}</select></div>
              <div><label htmlFor="pay-ref" className="text-slate-400 block mb-1">Bank / Wire Reference</label><input id="pay-ref" type="text" maxLength={128} value={payForm.reference} onChange={(e) => setPayForm({ ...payForm, reference: e.target.value })} placeholder="e.g. WIRE-2026-9910" className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div><label htmlFor="pay-notes" className="text-slate-400 block mb-1">Notes</label><textarea id="pay-notes" rows={2} value={payForm.notes} onChange={(e) => setPayForm({ ...payForm, notes: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-none" /></div>
              <div className="flex justify-end gap-2 pt-1">
                <button type="button" onClick={() => setIsPayOpen(false)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={detailBusy} className="px-4 py-2 rounded-lg bg-emerald-500 text-[#031422] font-semibold cursor-pointer">Save Payment</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}

      {/* Cancel Confirmation Modal */}
      {cancelTarget ? (
        <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setCancelTarget(null)}>
          <div role="dialog" aria-modal="true" aria-label="Cancel invoice" className="w-full max-w-md rounded-2xl border border-rose-500/35 bg-[#0A1E2B] p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <h2 className="text-base font-bold text-white">Cancel Invoice {cancelTarget.invoice_number}</h2>
            <p className="text-slate-300">Cancelled invoices are locked and cannot receive payments or be emailed.</p>
            <input type="text" placeholder="Optional cancellation reason..." value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setCancelTarget(null)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Back</button>
              <button type="button" onClick={() => { const r = cancelReason.trim(); setCancelTarget(null); handleStatusTransition('Cancelled', r); }} className="px-4 py-2 rounded-lg bg-rose-500 text-white font-semibold cursor-pointer">Confirm Cancel</button>
            </div>
          </div>
        </div>
      ) : null}

      <ConfirmationModal
        isOpen={Boolean(confirmDelete)}
        onClose={() => setConfirmDelete(null)}
        onConfirm={handleDeleteDraft}
        title="Delete Draft Invoice"
        message={`Delete draft invoice "${confirmDelete?.invoice_number || ''}" permanently?`}
        confirmText="Delete Draft"
        cancelText="Cancel"
        isDestructive
      />
    </CRMLayout>
  );
}
