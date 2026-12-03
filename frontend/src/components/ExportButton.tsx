import { useMutation } from "@tanstack/react-query";
import { ApiError, api, describeError, type ExportFile } from "../lib/api";
import { statusLabel } from "../lib/format";
import type { StatusFilter } from "../lib/types";

function saveFile({ blob, filename }: ExportFile) {
  const href = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = href;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(href), 0); // free memory after the click is handled
}

function errorText(e: unknown) {
  return e instanceof ApiError && e.code === "timeout"
    ? "Export timed out. Please try again."
    : describeError(e);
}

export function ExportButton({ status }: { status: StatusFilter }) {
  const exportCsv = useMutation({ mutationFn: () => api.exportLeads(status), onSuccess: saveFile });

  return (
    <div className="flex flex-col items-end gap-1 pb-1">
      <button
        type="button"
        onClick={() => exportCsv.mutate()}
        disabled={exportCsv.isPending}
        className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100 disabled:opacity-50"
      >
        {exportCsv.isPending ? "Exporting…" : `Export CSV (${statusLabel(status)})`}
      </button>
      {exportCsv.isError && (
        <p role="alert" className="text-xs text-red-700">{errorText(exportCsv.error)}</p>
      )}
      {exportCsv.data?.truncated && (
        <p role="status" className="text-xs text-amber-700">
          Only the newest {exportCsv.data.rows} leads were exported.
        </p>
      )}
    </div>
  );
}