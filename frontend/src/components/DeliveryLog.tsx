import { api, describeError } from "../lib/api";
import { formatTime } from "../lib/format";
import { useLeadAction } from "../lib/hooks";
import { webhookAction } from "../lib/review";
import type { LeadDetail } from "../lib/types";
import { Section } from "./Section";

export function DeliveryLog({ lead }: { lead: LeadDetail }) {
  const action = webhookAction(lead);
  const retry = useLeadAction(lead.id, () => api.retryWebhook(lead.id));
  const rows = [...lead.deliveries].sort((a, b) => b.id - a.id);
  if (rows.length === 0 && action === null) return null;

  return (
    <Section title="Webhook deliveries">
      {rows.length === 0 && <p className="text-sm text-slate-500">No delivery attempted yet.</p>}
      <ul className="space-y-2">
        {rows.map((d) => (
          <li key={d.id} className="rounded-md border border-slate-200 p-2 text-sm">
            <div className="flex flex-wrap items-center gap-x-2">
              <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${d.status === "SUCCESS" ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"}`}>
                {d.status}
              </span>
              <span>{d.event} · {d.trigger} · attempt {d.attempt}</span>
              <span className="text-xs text-slate-500">{formatTime(d.created_at)}</span>
            </div>
            <p className="text-xs text-slate-600">
              {d.url_display} · {d.status_code ? `HTTP ${d.status_code}` : "no response"}
              {d.error_code ? ` · ${d.error_code}` : ""} · {d.duration_ms} ms
            </p>
            {d.response_snippet && (
              <p className="mt-1 break-words rounded bg-slate-50 p-1 font-mono text-xs">{d.response_snippet}</p>
            )}
          </li>
        ))}
      </ul>
      {action && (
        <button type="button" onClick={() => retry.mutate()} disabled={retry.isPending}
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-50 disabled:opacity-50">
          {retry.isPending ? "Sending…" : action === "retry" ? "Retry webhook" : "Resend webhook"}
        </button>
      )}
      {retry.isError && <p role="alert" className="text-sm text-rose-700">{describeError(retry.error)}</p>}
    </Section>
  );
}