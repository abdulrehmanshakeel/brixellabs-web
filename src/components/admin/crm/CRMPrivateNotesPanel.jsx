import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronUp, Lock, Pencil, Plus, StickyNote } from 'lucide-react';
import { apiClient } from '../../../api/client';
import { formatInquiryDate } from '../../../utils/inquiryUtils';

/**
 * Strictly internal private notes panel for Leads & Clients.
 * Backend enforces permissions on every request; UI handles 403 honestly.
 */
export default function CRMPrivateNotesPanel({ targetType, targetId }) {
  const [state, setState] = useState({ loading: true, forbidden: false, error: null, notes: [] });
  const [newBody, setNewBody] = useState('');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');

  const [editingId, setEditingId] = useState(null);
  const [editBody, setEditBody] = useState('');
  const [editBusy, setEditBusy] = useState(false);
  const [expandedHistoryId, setExpandedHistoryId] = useState(null);

  const seqRef = useRef(0);

  const loadNotes = useCallback(async () => {
    if (!targetId) return;
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, forbidden: false, error: null }));

    const res = await apiClient.getPrivateNotes(targetType, targetId);
    if (seq !== seqRef.current) return;

    if (res.status === 401 || res.status === 403) {
      setState({ loading: false, forbidden: true, error: null, notes: [] });
      return;
    }
    if (!res.ok) {
      setState({
        loading: false,
        forbidden: false,
        error: res.error || 'Could not load private notes.',
        notes: [],
      });
      return;
    }
    setState({ loading: false, forbidden: false, error: null, notes: Array.isArray(res.data) ? res.data : [] });
  }, [targetType, targetId]);

  useEffect(() => {
    // Reset draft/edit/error state whenever switching between leads/clients
    setNewBody('');
    setFormError('');
    setEditingId(null);
    setEditBody('');
    setExpandedHistoryId(null);
    loadNotes();
    return () => {
      seqRef.current += 1;
    };
  }, [loadNotes]);

  const handleAddNote = async (e) => {
    e.preventDefault();
    setFormError('');
    const clean = newBody.trim();
    if (!clean) {
      setFormError('Please enter a note before saving.');
      return;
    }
    const seq = seqRef.current;
    setSaving(true);
    const res = await apiClient.createPrivateNote(targetType, targetId, clean);
    setSaving(false);
    if (seq !== seqRef.current) return;

    if (res.status === 401 || res.status === 403) {
      setState({ loading: false, forbidden: true, error: null, notes: [] });
      return;
    }
    if (!res.ok) {
      setFormError(res.error || 'Could not save private note.');
      return;
    }
    setNewBody('');
    setState((prev) => ({ ...prev, notes: [res.data, ...prev.notes] }));
  };

  const handleSaveEdit = async (noteId) => {
    setFormError('');
    const clean = editBody.trim();
    if (!clean) {
      setFormError('Note content cannot be empty.');
      return;
    }
    const seq = seqRef.current;
    setEditBusy(true);
    const res = await apiClient.updatePrivateNote(noteId, clean);
    setEditBusy(false);
    if (seq !== seqRef.current) return;

    if (res.status === 401 || res.status === 403) {
      setState({ loading: false, forbidden: true, error: null, notes: [] });
      return;
    }
    if (!res.ok) {
      setFormError(res.error || 'Could not update note.');
      return;
    }
    setEditingId(null);
    setEditBody('');
    setState((prev) => ({
      ...prev,
      notes: prev.notes.map((n) => (n.id === noteId ? res.data : n)),
    }));
  };

  return (
    <section
      aria-label="Private internal notes"
      className="rounded-xl border border-white/10 bg-[#031019]/60 p-4 space-y-3 text-xs"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Lock className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
          <h3 className="font-semibold uppercase tracking-wider text-slate-300">
            Private Internal Notes
          </h3>
        </div>
        <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-[#0A1E2B] border border-[#2DD8C9]/30 text-[#2DD8C9]">
          Internal Only
        </span>
      </div>

      {state.loading ? (
        <p className="text-slate-400">Loading private notes...</p>
      ) : state.forbidden ? (
        <div className="rounded-lg border border-amber-400/30 bg-amber-950/30 p-3 text-amber-100 flex items-start gap-2">
          <Lock className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
          <p>Private internal notes are restricted for your role.</p>
        </div>
      ) : state.error ? (
        <div className="rounded-lg border border-rose-500/35 bg-rose-950/40 p-3 text-rose-100 flex items-center justify-between gap-2">
          <span>{state.error}</span>
          <button type="button" onClick={loadNotes} className="underline text-white cursor-pointer">Retry</button>
        </div>
      ) : (
        <>
          <form onSubmit={handleAddNote} className="space-y-2">
            {formError ? (
              <div role="alert" className="text-rose-300 text-[11px]">{formError}</div>
            ) : null}
            <textarea
              rows={2}
              aria-label="Add private internal note"
              placeholder="Write an internal team note (never visible to clients or exports)..."
              value={newBody}
              onChange={(e) => setNewBody(e.target.value)}
              className="w-full rounded-lg bg-[#0A1E2B] border border-white/15 px-3 py-2 text-white placeholder-slate-500 focus:outline-none focus:border-[#2DD8C9] resize-none"
            />
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] font-semibold cursor-pointer disabled:opacity-50"
              >
                <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{saving ? 'Saving...' : 'Add Private Note'}</span>
              </button>
            </div>
          </form>

          {state.notes.length === 0 ? (
            <div className="rounded-lg border border-dashed border-white/15 p-5 text-center space-y-1">
              <StickyNote className="w-5 h-5 text-slate-500 mx-auto" aria-hidden="true" />
              <p className="text-slate-300 font-medium">No private notes yet</p>
              <p className="text-[11px] text-slate-400">
                Record sensitive context, pricing discussions, or internal handoffs here.
              </p>
            </div>
          ) : (
            <ul className="space-y-2">
              {state.notes.map((note) => {
                const isEditing = editingId === note.id;
                const history = Array.isArray(note.edit_history) ? note.edit_history : [];
                const showHistory = expandedHistoryId === note.id;

                return (
                  <li key={note.id} className="rounded-lg border border-white/10 bg-[#0A1E2B]/85 p-3 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                      <span className="font-semibold text-white">
                        {note.author_username}
                        {note.last_edited_by ? (
                          <span className="text-slate-400 font-normal"> · edited by {note.last_edited_by}</span>
                        ) : null}
                      </span>
                      <div className="flex items-center gap-2 text-slate-400 font-mono text-[10px]">
                        <span>{formatInquiryDate(note.created_at)}</span>
                        {!isEditing ? (
                          <button
                            type="button"
                            onClick={() => {
                              setEditingId(note.id);
                              setEditBody(note.body);
                              setFormError('');
                            }}
                            aria-label="Edit private note"
                            className="p-1 rounded hover:bg-white/10 text-slate-300 hover:text-[#2DD8C9] cursor-pointer"
                          >
                            <Pencil className="w-3 h-3" aria-hidden="true" />
                          </button>
                        ) : null}
                      </div>
                    </div>

                    {isEditing ? (
                      <div className="space-y-2">
                        <textarea
                          rows={3}
                          value={editBody}
                          onChange={(e) => setEditBody(e.target.value)}
                          className="w-full rounded-lg bg-[#031019] border border-[#2DD8C9]/50 px-3 py-2 text-white focus:outline-none focus:border-[#2DD8C9] resize-none"
                        />
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => { setEditingId(null); setEditBody(''); }}
                            className="px-2.5 py-1 rounded-lg bg-white/10 text-slate-200 cursor-pointer"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            disabled={editBusy}
                            onClick={() => handleSaveEdit(note.id)}
                            className="px-3 py-1 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold cursor-pointer disabled:opacity-50"
                          >
                            {editBusy ? 'Saving...' : 'Save Note'}
                          </button>
                        </div>
                      </div>
                    ) : (
                      <p className="text-slate-100 whitespace-pre-wrap leading-relaxed">{note.body}</p>
                    )}

                    <div className="flex items-center justify-between text-[10px] text-slate-400">
                      <span className="font-mono">Updated: {formatInquiryDate(note.updated_at)}</span>
                      {history.length > 0 ? (
                        <button
                          type="button"
                          onClick={() => setExpandedHistoryId(showHistory ? null : note.id)}
                          className="inline-flex items-center gap-1 text-[#2DD8C9] hover:underline cursor-pointer"
                        >
                          <span>Edit history ({history.length})</span>
                          {showHistory ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                        </button>
                      ) : null}
                    </div>

                    {showHistory && history.length > 0 ? (
                      <ul className="mt-2 pt-2 border-t border-white/10 space-y-1.5">
                        {history.slice().reverse().map((h, idx) => (
                          <li key={idx} className="rounded bg-[#031019]/70 p-2 text-[11px] space-y-0.5">
                            <div className="text-[10px] text-slate-400 font-mono">
                              Previous version before edit by {h.editor} · {formatInquiryDate(h.edited_at)}
                            </div>
                            <p className="text-slate-300 whitespace-pre-wrap">{h.previous_body}</p>
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
