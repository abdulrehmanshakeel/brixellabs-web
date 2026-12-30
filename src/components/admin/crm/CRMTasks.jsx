import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CalendarClock,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Circle,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  User,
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

const PRIORITIES = ['Low', 'Medium', 'High', 'Urgent'];
const STATUSES = ['Pending', 'In Progress', 'Completed'];

const PRIORITY_BADGE = {
  Low: 'bg-white/5 text-slate-300 border-white/15',
  Medium: 'bg-sky-400/15 text-sky-200 border-sky-400/35',
  High: 'bg-amber-400/15 text-amber-200 border-amber-400/35',
  Urgent: 'bg-rose-500/20 text-rose-200 border-rose-500/40',
};

const STATUS_BADGE = {
  Pending: 'bg-white/5 text-slate-200 border-white/15',
  'In Progress': 'bg-[#2DD8C9]/15 text-[#2DD8C9] border-[#2DD8C9]/35',
  Completed: 'bg-emerald-400/15 text-emerald-200 border-emerald-400/35',
  Overdue: 'bg-rose-500/20 text-rose-200 border-rose-500/40',
};

const EMPTY_FORM = {
  title: '',
  description: '',
  due_at: '',
  priority: 'Medium',
  status: 'Pending',
  assignee: '',
  linkType: 'none',
  lead: '',
  client: '',
  deal: '',
  project_ref: '',
};

function toDateTimeLocalValue(iso) {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
}

function toIsoOrNull(localStr) {
  if (!localStr) return { ok: true, value: null };
  const dt = new Date(localStr);
  if (Number.isNaN(dt.getTime())) return { ok: false, value: null };
  return { ok: true, value: dt.toISOString() };
}

export default function CRMTasks({ onNavigateTab, crmProfile, showToast }) {
  const canWrite = Boolean(crmProfile ? crmProfile.can_write : false);
  const isDelivery = crmProfile?.role === 'delivery';

  const [listState, setListState] = useState({
    loading: true,
    error: null,
    httpStatus: null,
    results: [],
    count: 0,
    page: 1,
    totalPages: 1,
    summary: { total: 0, pending: 0, in_progress: 0, completed: 0, overdue: 0, due_today: 0, timezone: 'Asia/Karachi' },
  });

  const [assignees, setAssignees] = useState([]);
  const [leadsOptions, setLeadsOptions] = useState([]);
  const [clientsOptions, setClientsOptions] = useState([]);
  const [dealsOptions, setDealsOptions] = useState([]);

  const [searchInput, setSearchInput] = useState('');
  const [assigneeFilter, setAssigneeFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [dueFilter, setDueFilter] = useState('all');
  const [targetFilter, setTargetFilter] = useState('all');
  const [page, setPage] = useState(1);

  const [selectedTask, setSelectedTask] = useState(null);
  const [editDraft, setEditDraft] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(EMPTY_FORM);
  const [busy, setBusy] = useState(false);
  const [createError, setCreateError] = useState('');
  const [detailFeedback, setDetailFeedback] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const seqRef = useRef(0);

  const loadTasks = useCallback(async () => {
    const seq = ++seqRef.current;
    setListState((prev) => ({ ...prev, loading: true, error: null, httpStatus: null }));
    const res = await apiClient.getCRMTasks({
      q: searchInput.trim() || undefined,
      assignee: assigneeFilter !== 'all' ? assigneeFilter : undefined,
      status: statusFilter !== 'all' ? statusFilter : undefined,
      due: dueFilter !== 'all' ? dueFilter : undefined,
      target_type: targetFilter !== 'all' ? targetFilter : undefined,
      page,
      page_size: 20,
    });
    if (seq !== seqRef.current) return;
    if (!res.ok) {
      setListState((prev) => ({
        ...prev,
        loading: false,
        httpStatus: res.status || (res.networkError ? 0 : 500),
        error: res.networkError ? 'Cannot reach server.' : res.error || 'Failed to load tasks.',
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
      summary: res.data.summary || { total: 0, pending: 0, in_progress: 0, completed: 0, overdue: 0, due_today: 0, timezone: 'Asia/Karachi' },
    });
  }, [searchInput, assigneeFilter, statusFilter, dueFilter, targetFilter, page]);

  useEffect(() => {
    loadTasks();
    return () => { seqRef.current += 1; };
  }, [loadTasks]);

  useEffect(() => {
    let active = true;
    (async () => {
      const [aRes, cRes] = await Promise.all([
        apiClient.getCRMTaskAssignees(),
        apiClient.getCRMClients(),
      ]);
      if (!active) return;
      if (aRes.ok && Array.isArray(aRes.data)) setAssignees(aRes.data);
      if (cRes.ok) setClientsOptions(Array.isArray(cRes.data) ? cRes.data : (cRes.data?.results || []));

      if (!isDelivery) {
        const [lRes, dRes] = await Promise.all([
          apiClient.getCRMLeads(),
          apiClient.getCRMDeals(),
        ]);
        if (!active) return;
        if (lRes.ok) setLeadsOptions(Array.isArray(lRes.data) ? lRes.data : (lRes.data?.results || []));
        if (dRes.ok) setDealsOptions(Array.isArray(dRes.data) ? dRes.data : (dRes.data?.results || []));
      }
    })();
    return () => { active = false; };
  }, [isDelivery]);

  const openTask = useCallback(async (task) => {
    const id = typeof task === 'string' ? task : task?.id;
    if (!id) return;
    const res = await apiClient.getCRMTask(id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not load task.' });
      return;
    }
    const t = res.data;
    setSelectedTask(t);
    setDetailFeedback(null);
    setEditDraft({
      title: decodeDisplayText(t.title || ''),
      description: decodeDisplayText(t.description || ''),
      due_at: toDateTimeLocalValue(t.due_at),
      priority: t.priority || 'Medium',
      status: t.status || 'Pending',
      assignee: t.assignee ? String(t.assignee) : '',
      project_ref: t.project_ref || '',
    });
  }, []);

  useEffect(() => {
    const deepId = new URLSearchParams(window.location.search).get('task');
    if (deepId) openTask(deepId);
  }, [openTask]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreateError('');
    if (createForm.title.trim().length < 2) {
      setCreateError('Task title must be at least 2 characters.');
      return;
    }
    const dueParsed = toIsoOrNull(createForm.due_at);
    if (!dueParsed.ok) {
      setCreateError('Please enter a valid due date and time.');
      return;
    }
    setBusy(true);
    const payload = {
      title: createForm.title.trim(),
      description: createForm.description.trim(),
      due_at: dueParsed.value,
      priority: createForm.priority,
      status: createForm.status,
      assignee: createForm.assignee ? Number(createForm.assignee) : null,
      lead: createForm.linkType === 'lead' && createForm.lead ? createForm.lead : null,
      client: createForm.linkType === 'client' && createForm.client ? createForm.client : null,
      deal: createForm.linkType === 'deal' && createForm.deal ? createForm.deal : null,
      project_ref: createForm.linkType === 'project' ? createForm.project_ref.trim() : '',
    };
    const res = await apiClient.createCRMTask(payload);
    setBusy(false);
    if (!res.ok) {
      setCreateError(res.error || 'Could not create task.');
      return;
    }
    setIsCreateOpen(false);
    setCreateForm(EMPTY_FORM);
    setFeedback({ type: 'success', message: `Task "${decodeDisplayText(res.data.title)}" created.` });
    showToast?.('Task created.', 'success');
    loadTasks();
  };

  const handleSaveEdit = async (e) => {
    e.preventDefault();
    if (!selectedTask || !editDraft || !canWrite) return;
    setDetailFeedback(null);
    const dueParsed = toIsoOrNull(editDraft.due_at);
    if (!dueParsed.ok) {
      setDetailFeedback({ type: 'error', message: 'Please enter a valid due date and time.' });
      return;
    }
    setBusy(true);
    const res = await apiClient.updateCRMTask(selectedTask.id, {
      title: editDraft.title.trim(),
      description: editDraft.description.trim(),
      due_at: dueParsed.value,
      priority: editDraft.priority,
      status: editDraft.status,
      assignee: editDraft.assignee ? Number(editDraft.assignee) : null,
      project_ref: editDraft.project_ref.trim(),
    });
    setBusy(false);
    if (!res.ok) {
      setDetailFeedback({ type: 'error', message: res.error || 'Could not update task.' });
      return;
    }
    setSelectedTask(res.data);
    setDetailFeedback({ type: 'success', message: 'Task updated.' });
    loadTasks();
  };

  const handleToggleComplete = async (task) => {
    if (!canWrite) return;
    const nextStatus = task.status === 'Completed' ? 'Pending' : 'Completed';
    const res = await apiClient.updateCRMTask(task.id, { status: nextStatus });
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not update task status.' });
      return;
    }
    showToast?.(`Task marked ${nextStatus}.`, 'success');
    if (selectedTask?.id === task.id) {
      setSelectedTask(res.data);
      setEditDraft((prev) => (prev ? { ...prev, status: nextStatus } : prev));
    }
    loadTasks();
  };

  const handleDelete = async () => {
    if (!confirmDelete) return;
    const task = confirmDelete;
    setConfirmDelete(null);
    const res = await apiClient.deleteCRMTask(task.id);
    if (!res.ok) {
      setFeedback({ type: 'error', message: res.error || 'Could not delete task.' });
      return;
    }
    if (selectedTask?.id === task.id) setSelectedTask(null);
    setFeedback({ type: 'success', message: 'Task deleted.' });
    loadTasks();
  };

  const getLinkedLabel = (t) => {
    if (t.client_name) return `Client: ${decodeDisplayText(t.client_name)}`;
    if (t.deal_title) return `Deal: ${decodeDisplayText(t.deal_title)}`;
    if (t.lead_name) return `Lead: ${decodeDisplayText(t.lead_name)}`;
    if (t.project_ref) return `Project Ref: ${t.project_ref}`;
    return 'General';
  };

  return (
    <CRMLayout
      title="Tasks & Reminders"
      subtitle={`Track follow-ups, ownership, and deadlines (${listState.summary.timezone || 'Asia/Karachi'}).`}
      breadcrumbs={[{ label: 'Admin', tabId: 'overview' }, { label: 'CRM', tabId: 'crm:overview' }, { label: 'Follow-Ups & Tasks' }]}
      roleLabel={crmProfile?.role_label || null}
      actions={
        <>
          <button type="button" onClick={loadTasks} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] text-xs font-medium cursor-pointer">
            <RefreshCw className={`w-3.5 h-3.5 ${listState.loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
          {canWrite ? (
            <button type="button" onClick={() => { setCreateError(''); setCreateForm(EMPTY_FORM); setIsCreateOpen(true); }} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] text-xs font-semibold cursor-pointer">
              <Plus className="w-3.5 h-3.5" />
              <span>New Task</span>
            </button>
          ) : null}
        </>
      }
      onNavigateTab={onNavigateTab}
    >
      {listState.httpStatus === 401 || listState.httpStatus === 403 ? (
        <CRMUnauthorizedState statusCode={listState.httpStatus} message="You do not have permission to access Tasks & Reminders." onGoBack={() => onNavigateTab?.('crm:overview')} />
      ) : (
        <>
          <CRMFeedbackBanner type={feedback?.type} message={feedback?.message} onDismiss={() => setFeedback(null)} />

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
            {[
              { label: 'Total', value: listState.summary.total, filter: 'all' },
              { label: 'Pending', value: listState.summary.pending, filter: 'pending' },
              { label: 'In Progress', value: listState.summary.in_progress, filter: 'in progress' },
              { label: 'Due Today', value: listState.summary.due_today, due: 'today' },
              { label: 'Overdue', value: listState.summary.overdue, filter: 'overdue', danger: listState.summary.overdue > 0 },
              { label: 'Completed', value: listState.summary.completed, filter: 'completed' },
            ].map((c) => (
              <button
                key={c.label}
                type="button"
                onClick={() => {
                  if (c.due) { setDueFilter(c.due); setStatusFilter('all'); }
                  else { setStatusFilter(c.filter); setDueFilter('all'); }
                  setPage(1);
                }}
                className={`text-left rounded-xl border p-3 cursor-pointer ${
                  (c.due ? dueFilter === c.due : statusFilter === c.filter && c.filter !== 'all')
                    ? 'border-[#2DD8C9] bg-[#2DD8C9]/10'
                    : c.danger
                      ? 'border-rose-500/40 bg-rose-950/25'
                      : 'border-white/10 bg-[#0A1E2B]/85 hover:border-[#2DD8C9]/40'
                }`}
              >
                <div className="text-[11px] text-slate-400">{c.label}</div>
                <div className={`text-xl font-bold mt-0.5 ${c.danger ? 'text-rose-200' : 'text-white'}`}>{c.value}</div>
              </button>
            ))}
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-3 flex flex-wrap items-center gap-2 text-xs">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input type="search" aria-label="Search tasks" placeholder="Search title, linked record..." value={searchInput} onChange={(e) => { setSearchInput(e.target.value); setPage(1); }} className="w-full rounded-lg bg-[#031019] border border-white/15 pl-9 pr-3 py-2 text-white" />
            </div>
            <select aria-label="Filter by assignee" value={assigneeFilter} onChange={(e) => { setAssigneeFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white">
              <option value="all">All Assignees</option>
              <option value="me">Assigned to Me</option>
              <option value="unassigned">Unassigned</option>
              {assignees.map((u) => <option key={u.id} value={String(u.id)}>{u.username}</option>)}
            </select>
            <select aria-label="Filter by status" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white">
              <option value="all">All Statuses</option>
              <option value="pending">Pending</option>
              <option value="in progress">In Progress</option>
              <option value="overdue">Overdue</option>
              <option value="completed">Completed</option>
            </select>
            <select aria-label="Filter by due date" value={dueFilter} onChange={(e) => { setDueFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white">
              <option value="all">Any Due Date</option>
              <option value="today">Due Today</option>
              <option value="overdue">Overdue</option>
              <option value="upcoming">Upcoming</option>
              <option value="none">No Due Date</option>
            </select>
            <select aria-label="Filter by linked record" value={targetFilter} onChange={(e) => { setTargetFilter(e.target.value); setPage(1); }} className="rounded-lg bg-[#031019] border border-white/15 px-2.5 py-2 text-white">
              <option value="all">All Links</option>
              <option value="lead">Lead</option>
              <option value="client">Client</option>
              <option value="deal">Deal</option>
              <option value="project">Project Ref</option>
            </select>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
            {listState.loading ? (
              <div className="p-6"><CRMLoadingState label="Loading tasks..." /></div>
            ) : listState.error ? (
              <div className="p-6"><CRMErrorState message={listState.error} onRetry={loadTasks} /></div>
            ) : listState.results.length === 0 ? (
              <div className="p-10 text-center space-y-2">
                <CalendarClock className="w-8 h-8 text-[#2DD8C9] mx-auto opacity-80" />
                <h3 className="text-sm font-semibold text-white">No tasks match your filters</h3>
                <p className="text-xs text-slate-400">Create a task with due date, priority, and assignee to track follow-ups.</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs text-slate-200">
                  <thead className="bg-[#031019]/70 text-[11px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                    <tr>
                      <th className="py-3 px-4">Task</th>
                      <th className="py-3 px-4">Linked Record</th>
                      <th className="py-3 px-4">Priority</th>
                      <th className="py-3 px-4">Status</th>
                      <th className="py-3 px-4">Due ({listState.summary.timezone})</th>
                      <th className="py-3 px-4">Assignee</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {listState.results.map((t) => (
                      <tr key={t.id} onClick={() => openTask(t)} className="hover:bg-white/[0.04] cursor-pointer">
                        <td className="py-3 px-4">
                          <div className="flex items-center gap-2">
                            {canWrite ? (
                              <button
                                type="button"
                                onClick={(e) => { e.stopPropagation(); handleToggleComplete(t); }}
                                aria-label={`Toggle completion for ${decodeDisplayText(t.title)}`}
                                className="text-slate-400 hover:text-emerald-300 cursor-pointer shrink-0"
                              >
                                {t.status === 'Completed' ? <CheckCircle2 className="w-4 h-4 text-emerald-400" /> : <Circle className="w-4 h-4" />}
                              </button>
                            ) : null}
                            <span className={`font-semibold ${t.status === 'Completed' ? 'line-through text-slate-400' : 'text-white'}`}>
                              {decodeDisplayText(t.title)}
                            </span>
                          </div>
                        </td>
                        <td className="py-3 px-4 text-slate-300">{getLinkedLabel(t)}</td>
                        <td className="py-3 px-4"><span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${PRIORITY_BADGE[t.priority] || PRIORITY_BADGE.Medium}`}>{t.priority}</span></td>
                        <td className="py-3 px-4">
                          <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border ${STATUS_BADGE[t.effective_status] || STATUS_BADGE.Pending}`}>
                            {t.is_overdue ? <AlertCircle className="w-3 h-3" /> : null}
                            <span>{t.effective_status}</span>
                          </span>
                        </td>
                        <td className="py-3 px-4 font-mono text-[11px] text-slate-300">{t.due_at ? formatInquiryDate(t.due_at) : '—'}</td>
                        <td className="py-3 px-4"><span className="inline-flex items-center gap-1"><User className="w-3 h-3 text-slate-400" />{t.assignee_username || 'Unassigned'}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {!listState.loading && listState.count > 0 ? (
              <div className="px-4 py-3 border-t border-white/10 flex items-center justify-between text-xs text-slate-300">
                <span>Page <strong className="text-white">{listState.page}</strong> of <strong className="text-white">{listState.totalPages}</strong> ({listState.count} tasks)</span>
                <div className="flex items-center gap-2">
                  <button type="button" disabled={listState.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronLeft className="w-3.5 h-3.5" /></button>
                  <button type="button" disabled={listState.page >= listState.totalPages} onClick={() => setPage((p) => Math.min(listState.totalPages, p + 1))} className="px-2.5 py-1.5 rounded-lg border border-white/15 bg-white/5 disabled:opacity-40 cursor-pointer"><ChevronRight className="w-3.5 h-3.5" /></button>
                </div>
              </div>
            ) : null}
          </div>
        </>
      )}

      {/* Task Detail Drawer */}
      {selectedTask && editDraft ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm" onClick={() => setSelectedTask(null)}>
          <div role="dialog" aria-modal="true" aria-label="Task detail" className="w-full max-w-lg h-full bg-[#0A1E2B] border-l border-white/15 shadow-2xl overflow-y-auto p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between border-b border-white/10 pb-3">
              <div>
                <div className="text-[11px] font-mono text-[#2DD8C9] uppercase">Task · {selectedTask.id}</div>
                <h2 className="text-base font-bold text-white">{decodeDisplayText(selectedTask.title)}</h2>
              </div>
              <button type="button" onClick={() => setSelectedTask(null)} aria-label="Close task detail" className="p-2 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            <CRMFeedbackBanner type={detailFeedback?.type} message={detailFeedback?.message} onDismiss={() => setDetailFeedback(null)} />
            <div className="text-slate-300">Linked: <strong className="text-white">{getLinkedLabel(selectedTask)}</strong> · Effective Status: <strong className={selectedTask.is_overdue ? 'text-rose-300' : 'text-[#2DD8C9]'}>{selectedTask.effective_status}</strong></div>
            <form onSubmit={handleSaveEdit} className="space-y-3">
              <div><label htmlFor="task-edit-title" className="text-slate-400 block mb-1">Title *</label><input id="task-edit-title" type="text" required disabled={!canWrite} value={editDraft.title} onChange={(e) => setEditDraft({ ...editDraft, title: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
              <div className="grid grid-cols-2 gap-3">
                <div><label htmlFor="task-edit-status" className="text-slate-400 block mb-1">Status</label><select id="task-edit-status" disabled={!canWrite} value={editDraft.status} onChange={(e) => setEditDraft({ ...editDraft, status: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white disabled:opacity-60">{STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
                <div><label htmlFor="task-edit-prio" className="text-slate-400 block mb-1">Priority</label><select id="task-edit-prio" disabled={!canWrite} value={editDraft.priority} onChange={(e) => setEditDraft({ ...editDraft, priority: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white disabled:opacity-60">{PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}</select></div>
                <div><label htmlFor="task-edit-due" className="text-slate-400 block mb-1">Due Date &amp; Time</label><input id="task-edit-due" type="datetime-local" disabled={!canWrite} value={editDraft.due_at} onChange={(e) => setEditDraft({ ...editDraft, due_at: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
                <div><label htmlFor="task-edit-assignee" className="text-slate-400 block mb-1">Assignee</label><select id="task-edit-assignee" disabled={!canWrite} value={editDraft.assignee} onChange={(e) => setEditDraft({ ...editDraft, assignee: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white disabled:opacity-60"><option value="">Unassigned</option>{assignees.map((u) => <option key={u.id} value={String(u.id)}>{u.username}</option>)}</select></div>
              </div>
              <div><label htmlFor="task-edit-proj" className="text-slate-400 block mb-1">Project Reference (optional, future module)</label><input id="task-edit-proj" type="text" maxLength={64} disabled={!canWrite} value={editDraft.project_ref} onChange={(e) => setEditDraft({ ...editDraft, project_ref: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white disabled:opacity-60" /></div>
              <div><label htmlFor="task-edit-desc" className="text-slate-400 block mb-1">Description</label><textarea id="task-edit-desc" rows={4} disabled={!canWrite} value={editDraft.description} onChange={(e) => setEditDraft({ ...editDraft, description: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white disabled:opacity-60 resize-y" /></div>
              {canWrite ? (
                <div className="flex items-center justify-between pt-2">
                  <button type="button" onClick={() => setConfirmDelete(selectedTask)} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-rose-500/35 text-rose-200 hover:bg-rose-500/15 cursor-pointer"><Trash2 className="w-3.5 h-3.5" /><span>Delete</span></button>
                  <button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{busy ? 'Saving...' : 'Save Task'}</button>
                </div>
              ) : null}
            </form>
          </div>
        </div>
      ) : null}

      {/* Create Task Modal */}
      {isCreateOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm" onClick={() => setIsCreateOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Create task" className="w-full max-w-lg rounded-2xl border border-white/15 bg-[#0A1E2B] p-6 space-y-4 text-xs" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <h2 className="text-base font-bold text-white">New Task / Reminder</h2>
              <button type="button" onClick={() => setIsCreateOpen(false)} className="p-1.5 rounded-lg text-slate-300 cursor-pointer"><X className="w-4 h-4" /></button>
            </div>
            {createError ? <div role="alert" className="rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-rose-100">{createError}</div> : null}
            <form onSubmit={handleCreate} className="space-y-3">
              <div><label htmlFor="task-title" className="text-slate-400 block mb-1">Title *</label><input id="task-title" type="text" required value={createForm.title} onChange={(e) => setCreateForm({ ...createForm, title: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
              <div className="grid grid-cols-2 gap-3">
                <div><label htmlFor="task-due" className="text-slate-400 block mb-1">Due Date &amp; Time</label><input id="task-due" type="datetime-local" value={createForm.due_at} onChange={(e) => setCreateForm({ ...createForm, due_at: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></div>
                <div><label htmlFor="task-prio" className="text-slate-400 block mb-1">Priority</label><select id="task-prio" value={createForm.priority} onChange={(e) => setCreateForm({ ...createForm, priority: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">{PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}</select></div>
                <div><label htmlFor="task-status" className="text-slate-400 block mb-1">Status</label><select id="task-status" value={createForm.status} onChange={(e) => setCreateForm({ ...createForm, status: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">{STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
                <div><label htmlFor="task-assignee" className="text-slate-400 block mb-1">Assignee</label><select id="task-assignee" value={createForm.assignee} onChange={(e) => setCreateForm({ ...createForm, assignee: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"><option value="">Assign to me</option>{assignees.map((u) => <option key={u.id} value={String(u.id)}>{u.username}</option>)}</select></div>
                <div>
                  <label htmlFor="task-link-type" className="text-slate-400 block mb-1">Optional Link</label>
                  <select id="task-link-type" value={createForm.linkType} onChange={(e) => setCreateForm({ ...createForm, linkType: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white">
                    <option value="none">No link (general)</option>
                    {!isDelivery ? <option value="lead">Lead</option> : null}
                    <option value="client">Client</option>
                    {!isDelivery ? <option value="deal">Deal</option> : null}
                    <option value="project">Project Ref (future module)</option>
                  </select>
                </div>
                <div>
                  {createForm.linkType === 'lead' ? (
                    <><label className="text-slate-400 block mb-1">Lead</label><select value={createForm.lead} onChange={(e) => setCreateForm({ ...createForm, lead: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"><option value="">Choose lead...</option>{leadsOptions.map((l) => <option key={l.id} value={l.id}>{decodeDisplayText(l.name)}</option>)}</select></>
                  ) : createForm.linkType === 'client' ? (
                    <><label className="text-slate-400 block mb-1">Client</label><select value={createForm.client} onChange={(e) => setCreateForm({ ...createForm, client: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"><option value="">Choose client...</option>{clientsOptions.map((c) => <option key={c.id} value={c.id}>{decodeDisplayText(c.company_name || c.contact_name)}</option>)}</select></>
                  ) : createForm.linkType === 'deal' ? (
                    <><label className="text-slate-400 block mb-1">Deal</label><select value={createForm.deal} onChange={(e) => setCreateForm({ ...createForm, deal: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white"><option value="">Choose deal...</option>{dealsOptions.map((d) => <option key={d.id} value={d.id}>{decodeDisplayText(d.title)}</option>)}</select></>
                  ) : createForm.linkType === 'project' ? (
                    <><label className="text-slate-400 block mb-1">Project Reference</label><input type="text" placeholder="e.g. proj-001 (optional)" value={createForm.project_ref} onChange={(e) => setCreateForm({ ...createForm, project_ref: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white" /></>
                  ) : null}
                </div>
              </div>
              <div><label htmlFor="task-desc" className="text-slate-400 block mb-1">Description</label><textarea id="task-desc" rows={3} value={createForm.description} onChange={(e) => setCreateForm({ ...createForm, description: e.target.value })} className="w-full rounded-lg bg-[#031019] border border-white/15 px-3 py-2 text-white resize-none" /></div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setIsCreateOpen(false)} className="px-3.5 py-2 rounded-lg text-slate-300 cursor-pointer">Cancel</button>
                <button type="submit" disabled={busy} className="px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer">{busy ? 'Creating...' : 'Create Task'}</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}

      <ConfirmationModal
        isOpen={Boolean(confirmDelete)}
        onClose={() => setConfirmDelete(null)}
        onConfirm={handleDelete}
        title="Delete Task"
        message={`Delete "${decodeDisplayText(confirmDelete?.title || '')}" permanently?`}
        confirmText="Delete Task"
        cancelText="Cancel"
        isDestructive
      />
    </CRMLayout>
  );
}
