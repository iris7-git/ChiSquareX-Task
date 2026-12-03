import { useState } from "react";
import { api, describeError } from "../lib/api";
import { useLeadAction, useReviewerName, useSettings } from "../lib/hooks";
import {
  INTENTS, URGENCIES, canRerun, diffDraft, draftFrom, fieldErrors, hostOf, validateDraft,
  type Draft,
} from "../lib/review";
import { EDIT_KEYS, type EditKey, type EditPatch, type LeadDetail } from "../lib/types";
import { MAX_NOTE, validateNote, validateReviewer } from "../lib/validation";
import { Section } from "./Section";

const LABELS: Record<EditKey, string> = {
  contact_name: "Contact name", email: "Email", company_name: "Company name",
  company_domain: "Company domain", intent: "Intent", urgency: "Urgency",
  budget: "Budget", summary: "Summary",
};
const INPUT = "mt-1 w-full rounded-md border border-slate-300 p-1.5 text-sm";
const BTN = "rounded-md px-3 py-1.5 text-sm font-medium disabled:opacity-50";

export function ReviewPanel({ lead }: { lead: LeadDetail }) {
  const ex = lead.extracted;
  const [reviewer, setReviewer] = useReviewerName();
  const [note, setNote] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [clientErrors, setClientErrors] = useState<Partial<Record<EditKey, string>>>({});
  const [confirming, setConfirming] = useState(false);
  const settings = useSettings();

  const who = reviewer.trim();
  const edit = useLeadAction(lead.id, (patch: EditPatch) => api.editLead(lead.id, { reviewer: who, ...patch }));
  const decisionBody = () => (note.trim() ? { reviewer: who, note: note.trim() } : { reviewer: who });
  const approve = useLeadAction(lead.id, () => api.approveLead(lead.id, decisionBody()));
  const reject = useLeadAction(lead.id, () => api.rejectLead(lead.id, decisionBody()));
  const rerun = useLeadAction(lead.id, () => api.rerunLead(lead.id, { reviewer: who }));

  const busy = edit.isPending || approve.isPending || reject.isPending || rerun.isPending;
  const patch = ex && draft ? diffDraft(ex, draft) : {};
  const changed = Object.keys(patch).length;
  const dirty = draft !== null && changed > 0;
  const reviewerErr = validateReviewer(reviewer);
  const noteErr = validateNote(note);
  const blocked = busy || reviewerErr !== null || noteErr !== null;
  const serverFieldErrors = fieldErrors(edit.error);
  const host = hostOf(settings.data?.webhook_url);
  const actionError = [approve, reject, rerun, edit].find((m) => m.isError)?.error;

  function save() {
    if (!ex || !draft) return;
    const errs = validateDraft(draft);
    setClientErrors(errs);
    if (Object.keys(errs).length || changed === 0) return;
    edit.mutate(patch, { onSuccess: () => setDraft(null) });
  }

  function setField(key: EditKey, value: string) {
    setDraft((d) => (d ? { ...d, [key]: value } : d));
  }

  function renderField(key: EditKey, d: Draft) {
    const id = `edit-${key}`;
    const err = clientErrors[key] ?? serverFieldErrors[key];
    const common = {
      id, value: d[key], disabled: busy, "aria-invalid": err ? true : undefined,
      className: INPUT,
    };
    return (
      <div key={key}>
        <label htmlFor={id} className="block text-xs font-medium text-slate-600">{LABELS[key]}</label>
        {key === "intent" || key === "urgency" ? (
          <select {...common} onChange={(e) => setField(key, e.target.value)}>
            {(key === "intent" ? INTENTS : URGENCIES).map((v) => <option key={v} value={v}>{v}</option>)}
          </select>
        ) : key === "summary" ? (
          <textarea {...common} rows={3} onChange={(e) => setField(key, e.target.value)} />
        ) : (
          <input {...common} onChange={(e) => setField(key, e.target.value)} />
        )}
        {err && <p role="alert" className="text-xs text-rose-700">{err}</p>}
      </div>
    );
  }

  return (
    <Section title="Review">
      <div className="space-y-3 rounded-md border border-amber-200 bg-amber-50/50 p-3">
        <div>
          <label htmlFor="reviewer" className="block text-xs font-medium text-slate-600">Your name</label>
          <input
            id="reviewer" value={reviewer} onChange={(e) => setReviewer(e.target.value)}
            maxLength={80} autoComplete="name" className={INPUT}
          />
          <p className="mt-1 text-xs text-slate-500">
            {reviewerErr ?? "Recorded with your decision. Not verified (the dashboard has no login)."}
          </p>
        </div>

        {ex && draft === null && (
          <button type="button" disabled={busy} onClick={() => { setDraft(draftFrom(ex)); setClientErrors({}); edit.reset(); }}
            className={`${BTN} border border-slate-300 bg-white hover:bg-slate-50`}>
            Edit fields
          </button>
        )}

        {ex && draft !== null && (
          <div className="space-y-2">
            {EDIT_KEYS.map((k) => renderField(k, draft))}
            <p className="text-xs text-slate-500">
              Changing email or domain re-runs the live DNS/website checks. Confidence is not editable.
            </p>
            <div className="flex items-center gap-2">
              <button type="button" onClick={save} disabled={blocked || changed === 0}
                className={`${BTN} bg-slate-900 text-white hover:bg-slate-700`}>
                {edit.isPending ? "Saving…" : "Save changes"}
              </button>
              <button type="button" disabled={busy} onClick={() => { setDraft(null); setClientErrors({}); edit.reset(); }}
                className={`${BTN} border border-slate-300 bg-white`}>
                Discard
              </button>
              <span className="text-xs text-slate-500">{changed} changed</span>
            </div>
          </div>
        )}

        <div>
          <label htmlFor="review-note" className="block text-xs font-medium text-slate-600">
            Note (optional)
          </label>
          <textarea id="review-note" value={note} rows={2} maxLength={MAX_NOTE + 100}
            onChange={(e) => setNote(e.target.value)} className={INPUT} />
          {noteErr && <p role="alert" className="text-xs text-rose-700">{noteErr}</p>}
        </div>

        {dirty && <p className="text-xs text-amber-800">Save or discard your edits first.</p>}
        {lead.pipeline_state !== "DONE" && (
          <p className="text-xs text-amber-800">Approve is unavailable until processing has finished.</p>
        )}

        {confirming ? (
          <div role="group" aria-label="Confirm approval" className="space-y-2 rounded-md bg-white p-2">
            <p className="text-sm">
              {host ? `Approve and send this lead to ${host}?` : "Approve this lead? No webhook URL is configured, so nothing will be delivered."}
            </p>
            <div className="flex gap-2">
              <button type="button" disabled={blocked} onClick={() => approve.mutate(undefined, { onSettled: () => setConfirming(false) })}
                className={`${BTN} bg-sky-700 text-white hover:bg-sky-600`}>
                {approve.isPending ? "Approving…" : "Confirm approve"}
              </button>
              <button type="button" disabled={busy} onClick={() => setConfirming(false)}
                className={`${BTN} border border-slate-300`}>
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => setConfirming(true)}
              disabled={blocked || dirty || lead.pipeline_state !== "DONE"}
              className={`${BTN} bg-sky-700 text-white hover:bg-sky-600`}>
              Approve
            </button>
            <button type="button" onClick={() => reject.mutate()} disabled={blocked || dirty}
              className={`${BTN} bg-rose-700 text-white hover:bg-rose-600`}>
              {reject.isPending ? "Rejecting…" : "Reject"}
            </button>
            {canRerun(lead) && (
              <button type="button" onClick={() => rerun.mutate()} disabled={blocked}
                className={`${BTN} border border-slate-300 bg-white hover:bg-slate-50`}>
                {rerun.isPending ? "Re-running… (up to ~45 s)" : "Re-run extraction"}
              </button>
            )}
          </div>
        )}

        {actionError !== undefined && (
          <p role="alert" className="text-sm text-rose-700">
            {actionError instanceof Error && "status" in actionError && actionError.status === 409
              ? "This lead was changed by someone else. Showing the latest state."
              : describeError(actionError)}
          </p>
        )}
      </div>
    </Section>
  );
}