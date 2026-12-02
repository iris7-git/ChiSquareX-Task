import { isInFlight, statusLabel } from "../lib/format";
import type { LeadStatus } from "../lib/types";

const STYLES: Record<LeadStatus, string> = {
  AUTO_QUALIFIED: "bg-emerald-100 text-emerald-800",
  NEEDS_REVIEW: "bg-amber-100 text-amber-800",
  APPROVED: "bg-sky-100 text-sky-800",
  REJECTED: "bg-rose-100 text-rose-800",
};
const BASE = "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap";

export function StatusBadge({ status, pipelineState }: { status: LeadStatus | null; pipelineState: string }) {
  if (!status) {
    const label = isInFlight(pipelineState) ? "Processing…" : pipelineState === "FAILED" ? "Failed" : "Pending";
    return <span className={`${BASE} bg-slate-100 text-slate-600`}>{label}</span>;
  }
  return <span className={`${BASE} ${STYLES[status]}`}>{statusLabel(status)}</span>;
}