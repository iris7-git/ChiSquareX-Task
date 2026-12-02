import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, describeError } from "../lib/api";
import { statusLabel } from "../lib/format";
import { PRESETS } from "../lib/presets";
import { SOURCES, type Source, type SubmitBody } from "../lib/types";
import { MAX_RAW_TEXT, validateRawText } from "../lib/validation";

export function SubmitCard({ onSubmitted }: { onSubmitted: (leadId: string) => void }) {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [source, setSource] = useState<Source>("email");
  const [formError, setFormError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (body: SubmitBody) => api.submitLead(body),
    onSuccess: async (res) => {
      await qc.invalidateQueries({ queryKey: ["leads"] });
      onSubmitted(res.lead_id);
    },
  });

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const err = validateRawText(text);
    setFormError(err);
    if (err) return;
    mutation.mutate({ source, raw_text: text.trim() });
  }

  const pending = mutation.isPending;
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-base font-semibold">Submit a lead</h2>
      <p className="mt-1 text-sm text-slate-500">Paste any messy text, or try a sample:</p>

      <div className="mt-2 flex flex-wrap gap-2">
        {PRESETS.map((p) => (
          <button
            key={p.id}
            type="button"
            disabled={pending}
            onClick={() => {
              setText(p.text);
              setSource(p.source);
              setFormError(null);
              mutation.reset();
            }}
            className="rounded-full border border-slate-300 px-3 py-1 text-xs hover:bg-slate-50 disabled:opacity-50"
          >
            {p.label}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="mt-3 space-y-3">
        <div>
          <label htmlFor="raw_text" className="block text-sm font-medium">Lead text</label>
          <textarea
            id="raw_text"
            value={text}
            disabled={pending}
            onChange={(e) => setText(e.target.value)}
            rows={5}
            className="mt-1 w-full rounded-md border border-slate-300 p-2 text-sm focus:border-slate-500 focus:outline-none"
            placeholder="e.g. Hi, I'm Rohan from Acme Logistics (rohan@acmelogistics.io). Looking to automate invoice processing…"
          />
          <p className="mt-1 text-right text-xs text-slate-400">
            {text.length.toLocaleString()} / {MAX_RAW_TEXT.toLocaleString()}
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor="source" className="block text-sm font-medium">Source</label>
            <select
              id="source"
              value={source}
              disabled={pending}
              onChange={(e) => setSource(e.target.value as Source)}
              className="mt-1 rounded-md border border-slate-300 p-2 text-sm"
            >
              {SOURCES.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
          <button
            type="submit"
            disabled={pending}
            aria-busy={pending}
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-60"
          >
            {pending ? "Processing… (can take up to ~45 s)" : "Submit lead"}
          </button>
        </div>
      </form>

      {formError && <p role="alert" className="mt-3 text-sm text-rose-700">{formError}</p>}
      {mutation.isError && (
        <p role="alert" className="mt-3 text-sm text-rose-700">{describeError(mutation.error)}</p>
      )}
      {mutation.isSuccess && (
        <p role="status" className="mt-3 text-sm text-slate-700">
          {mutation.data.duplicate ? "Duplicate of an existing lead — showing its result. " : ""}
          Result: <strong>{mutation.data.status ? statusLabel(mutation.data.status) : "Processing…"}</strong>
          {mutation.data.routing_reason ? ` — ${mutation.data.routing_reason}` : ""}
        </p>
      )}
    </section>
  );
}