import { useState } from "react";
import { describeError } from "../lib/api";
import { useSaveSettings, useSettings, useTestWebhook } from "../lib/hooks";
import { hostOf } from "../lib/review";

export function SettingsCard() {
  const q = useSettings();
  const save = useSaveSettings();
  const test = useTestWebhook();
  const [draft, setDraft] = useState<string | null>(null);
  const [openState, setOpen] = useState<boolean | null>(null);

  const saved = q.data?.webhook_url ?? null;
  const value = draft ?? saved ?? "";
  const dirty = draft !== null && draft.trim() !== (saved ?? "");
  const open = openState ?? (q.isSuccess && !saved);
  const host = hostOf(saved);

  function onSave() {
    test.reset();
    setOpen(true); // keep the card open so the save result/warning stays visible
    save.mutate(value.trim() || null, { onSuccess: () => setDraft(null) });
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left">
        <span className="text-base font-semibold">Outbound webhook</span>
        <span className="text-sm text-slate-500">
          {q.isPending ? "Loading…" : host ? `Configured: ${host}` : "Not configured"}
        </span>
      </button>

      {open && (
        <div className="space-y-3 border-t border-slate-100 px-4 pb-4 pt-3">
          <p className="text-sm text-amber-800">
            This dashboard is open to anyone with the link, so use a throwaway URL (for example
            a webhook.site address), not a real secret endpoint.
          </p>
          {q.isError && <p role="alert" className="text-sm text-rose-700">{describeError(q.error)}</p>}
          <div>
            <label htmlFor="webhook_url" className="block text-sm font-medium">Webhook URL</label>
            <input id="webhook_url" value={value} disabled={save.isPending}
              onChange={(e) => setDraft(e.target.value)} placeholder="https://webhook.site/…"
              className="mt-1 w-full rounded-md border border-slate-300 p-2 text-sm" />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={onSave} disabled={!dirty || save.isPending}
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-60">
              {save.isPending ? "Saving…" : "Save"}
            </button>
            <button type="button" onClick={() => test.mutate()} disabled={!saved || dirty || test.isPending}
              className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium hover:bg-slate-50 disabled:opacity-50">
              {test.isPending ? "Sending…" : "Send test event"}
            </button>
          </div>
          {save.isError && <p role="alert" className="text-sm text-rose-700">{describeError(save.error)}</p>}
          {save.isSuccess && save.data.warning && (
            <p role="status" className="text-sm text-amber-800">{save.data.warning}</p>
          )}
          {test.isError && <p role="alert" className="text-sm text-rose-700">{describeError(test.error)}</p>}
          {test.isSuccess && (
            <p role="status" className={`text-sm ${test.data.ok ? "text-emerald-700" : "text-rose-700"}`}>
              {test.data.ok ? "Delivered" : "Failed"} to {test.data.target}
              {test.data.status_code ? ` · HTTP ${test.data.status_code}` : ""}
              {test.data.error_code ? ` · ${test.data.error_code}` : ""} · {test.data.duration_ms} ms
              {test.data.response_snippet ? ` · ${test.data.response_snippet}` : ""}
            </p>
          )}
        </div>
      )}
    </section>
  );
}