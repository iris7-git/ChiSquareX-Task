import type { ReactNode } from "react";
import { ApiError, describeError } from "../lib/api";
import { batchProgress } from "../lib/batch";
import { formatTime, statusLabel } from "../lib/format";
import { useBatch } from "../lib/hooks";
import type { BatchRow, LeadStatus } from "../lib/types";
import { StatusBadge } from "./Badges";

interface Props {
  batchId: string;
  selectedLeadId: string | null;
  onOpenLead: (id: string) => void;
  onClose: () => void;
}

const CHIP = "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap";

function Chip({ tone, children }: { tone: "rose" | "slate"; children: ReactNode }) {
  const c = tone === "rose" ? "bg-rose-100 text-rose-800" : "bg-slate-100 text-slate-700";
  return <span className={`${CHIP} ${c}`}>{children}</span>;
}

function RowResult({ row }: { row: BatchRow }) {
  if (row.outcome === "INVALID") return <Chip tone="rose">Invalid</Chip>;
  if (row.outcome === "ERROR") return <Chip tone="rose">Error</Chip>;
  const badge = <StatusBadge status={row.lead_status} pipelineState={row.state ?? ""} />;
  if (row.outcome === "DUPLICATE") {
    return (
      <span className="flex items-center gap-2">
        <Chip tone="slate">Duplicate of existing</Chip>
        {badge}
      </span>
    );
  }
  return badge;
}

export function BatchPanel({ batchId, selectedLeadId, onOpenLead, onClose }: Props) {
  const q = useBatch(batchId);
  const b = q.data;
  const p = b ? batchProgress(b) : null;

  const summary: [string, number][] = b
    ? [
        ["new", b.counts.accepted],
        ["duplicate", b.counts.duplicates],
        ["invalid", b.counts.invalid],
        ["error", b.counts.errors],
        ["pipeline failed", b.counts.failed],
        ...(Object.entries(b.counts.by_status) as [LeadStatus, number][]).map(
          ([k, n]): [string, number] => [statusLabel(k), n],
        ),
      ]
    : [];

  return (
    <section aria-label="Batch progress" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold">CSV batch</h2>
          {b && <p className="break-all text-sm text-slate-500">{b.filename} · {formatTime(b.created_at)}</p>}
        </div>
        <button type="button" onClick={onClose} className="rounded px-2 py-1 text-sm text-slate-500 hover:bg-slate-100">
          Hide
        </button>
      </div>

      {q.isPending && <p className="mt-3 text-sm text-slate-500">Loading batch…</p>}
      {q.isError && (
        <p role="alert" className="mt-3 text-sm text-rose-700">
          {q.error instanceof ApiError && q.error.status === 404 ? "Batch not found." : describeError(q.error)}
        </p>
      )}

      {b && p && (
        <>
          <p className="mt-3 text-sm" aria-live="polite">
            {p.finished} of {p.total} rows finished
            {!b.done && " — processing in the background; you can leave this page."}
          </p>
          <div
            role="progressbar" aria-label="Batch progress" aria-valuemin={0} aria-valuemax={100}
            aria-valuenow={p.percent} className="mt-1 h-2 overflow-hidden rounded bg-slate-100"
          >
            <div className="h-full bg-emerald-500 transition-all" style={{ width: `${p.percent}%` }} />
          </div>
          <p className="mt-2 text-xs text-slate-600">
            {summary.filter(([, n]) => n > 0).map(([label, n]) => `${n} ${label}`).join(" · ")}
          </p>

          <div className="mt-3 overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Row</th>
                  <th className="px-3 py-2">Source</th>
                  <th className="px-3 py-2">Result</th>
                  <th className="px-3 py-2">Detail</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {b.rows.map((r) => {
                  const leadId = r.lead_id;
                  const open = leadId ? () => onOpenLead(leadId) : undefined;
                  return (
                    <tr
                      key={r.row_number}
                      tabIndex={open ? 0 : undefined}
                      onClick={open}
                      onKeyDown={(e) => {
                        if (open && (e.key === "Enter" || e.key === " ")) {
                          e.preventDefault();
                          open();
                        }
                      }}
                      className={`${open ? "cursor-pointer hover:bg-slate-50 focus:bg-slate-50 focus:outline-none" : ""} ${
                        leadId && leadId === selectedLeadId ? "bg-slate-50" : ""
                      }`}
                    >
                      <td className="px-3 py-2 text-slate-600">{r.row_number}</td>
                      <td className="px-3 py-2">{r.source ?? "—"}</td>
                      <td className="px-3 py-2"><RowResult row={r} /></td>
                      <td className="max-w-md break-words px-3 py-2 text-slate-600">
                        {r.error ?? (r.external_id ? `id ${r.external_id}` : "")}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}