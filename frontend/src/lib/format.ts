import type { StatusFilter } from "./types";

export const STATUS_LABELS: Record<StatusFilter, string> = {
  ALL: "All",
  AUTO_QUALIFIED: "Auto-Qualified",
  NEEDS_REVIEW: "Needs Review",
  APPROVED: "Approved",
  REJECTED: "Rejected",
};

export function statusLabel(s: StatusFilter): string {
  return STATUS_LABELS[s];
}

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleString();
}

export function formatConfidence(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : `${Math.round(n * 100)}%`;
}

export function isInFlight(pipelineState: string): boolean {
  return pipelineState === "QUEUED" || pipelineState === "PROCESSING";
}

export function dedupeById<T extends { id: string }>(items: T[]): T[] {
  const seen = new Set<string>();
  return items.filter((i) => (seen.has(i.id) ? false : (seen.add(i.id), true)));
}