import { formatConfidence, formatTime } from "../lib/format";
import type { LeadListItem } from "../lib/types";
import { StatusBadge } from "./Badges";

interface Props {
  items: LeadListItem[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  isLoading: boolean;
  errorMessage: string | null;
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
}

export function LeadTable(p: Props) {
  if (p.isLoading) return <p className="p-6 text-sm text-slate-500">Loading leads…</p>;
  if (p.errorMessage && p.items.length === 0) {
    return <p role="alert" className="p-6 text-sm text-rose-700">{p.errorMessage} Retrying automatically…</p>;
  }
  if (p.items.length === 0) {
    return <p className="p-6 text-sm text-slate-500">No leads in this view yet. Submit one above or POST to /api/ingest.</p>;
  }

  return (
    <div>
      <div className="overflow-x-auto">
        <table className="min-w-full text-left text-sm">
          <thead className="text-xs uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">Received</th>
              <th className="px-3 py-2">Contact</th>
              <th className="px-3 py-2">Company</th>
              <th className="px-3 py-2">Intent</th>
              <th className="px-3 py-2">Conf.</th>
              <th className="px-3 py-2">Status</th>
              <th className="px-3 py-2">Reason</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {p.items.map((l) => (
              <tr
                key={l.id}
                tabIndex={0}
                aria-selected={l.id === p.selectedId}
                onClick={() => p.onSelect(l.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    p.onSelect(l.id);
                  }
                }}
                className={`cursor-pointer hover:bg-slate-50 focus:bg-slate-50 focus:outline-none ${
                  l.id === p.selectedId ? "bg-slate-50" : ""
                }`}
              >
                <td className="whitespace-nowrap px-3 py-2 text-slate-600">{formatTime(l.created_at)}</td>
                <td className="px-3 py-2">
                  <div>{l.contact_name ?? "—"}</div>
                  <div className="text-xs text-slate-500">{l.email ?? "no email"}</div>
                </td>
                <td className="px-3 py-2">{l.company_name ?? "—"}</td>
                <td className="px-3 py-2">
                  {l.intent ?? "—"}
                  {l.urgency && <div className="text-xs text-slate-500">{l.urgency} urgency</div>}
                </td>
                <td className="px-3 py-2">{formatConfidence(l.confidence_score)}</td>
                <td className="px-3 py-2"><StatusBadge status={l.status} pipelineState={l.pipeline_state} /></td>
                <td className="max-w-xs truncate px-3 py-2 text-slate-600" title={l.routing_reason ?? l.summary ?? ""}>
                  {l.routing_reason ?? l.summary ?? ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {p.hasMore && (
        <div className="p-3 text-center">
          <button
            onClick={p.onLoadMore}
            disabled={p.loadingMore}
            className="rounded-md border border-slate-300 px-4 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-60"
          >
            {p.loadingMore ? "Loading…" : "Load more"}
          </button>
        </div>
      )}
    </div>
  );
}