import { formatTime } from "../lib/format";
import { summarizeEvent } from "../lib/trace";
import type { TraceEvent } from "../lib/types";

export function TraceTimeline({ events }: { events: TraceEvent[] }) {
  if (events.length === 0) return <p className="text-sm text-slate-500">No pipeline events yet.</p>;
  return (
    <ol className="space-y-3 border-l border-slate-200 pl-4">
      {events.map((e) => (
        <li key={e.id} className="relative">
          <span
            aria-hidden
            className={`absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full ${e.ok ? "bg-emerald-500" : "bg-rose-500"}`}
          />
          <div className="flex flex-wrap items-baseline gap-x-2">
            <span className="text-sm font-semibold">{e.stage}</span>
            <span className="text-xs text-slate-500">{formatTime(e.created_at)}</span>
            <span className={`text-xs ${e.ok ? "text-emerald-700" : "text-rose-700"}`}>{e.ok ? "ok" : "failed"}</span>
          </div>
          <p className="text-sm text-slate-700">{summarizeEvent(e)}</p>
          {e.detail && (
            <details className="mt-1">
              <summary className="cursor-pointer text-xs text-slate-500">Details (JSON)</summary>
              <pre className="mt-1 max-h-64 overflow-auto rounded bg-slate-50 p-2 text-xs">
                {JSON.stringify(e.detail, null, 2)}
              </pre>
            </details>
          )}
        </li>
      ))}
    </ol>
  );
}