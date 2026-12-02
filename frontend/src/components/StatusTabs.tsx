import { statusLabel } from "../lib/format";
import { STATUS_FILTERS, type StatusFilter } from "../lib/types";

interface Props {
  value: StatusFilter;
  counts: Record<StatusFilter, number> | undefined;
  onChange: (s: StatusFilter) => void;
}

export function StatusTabs({ value, counts, onChange }: Props) {
  return (
    <div role="tablist" aria-label="Filter leads by status" className="flex flex-wrap gap-1 border-b border-slate-200">
      {STATUS_FILTERS.map((s) => {
        const selected = s === value;
        return (
          <button
            key={s}
            role="tab"
            aria-selected={selected}
            onClick={() => onChange(s)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${
              selected ? "border-slate-900 font-semibold text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            {statusLabel(s)}{" "}
            <span className="ml-1 rounded-full bg-slate-100 px-1.5 text-xs text-slate-600">{counts?.[s] ?? "–"}</span>
          </button>
        );
      })}
    </div>
  );
}