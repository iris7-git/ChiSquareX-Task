import { useState, type ChangeEvent, type FormEvent } from "react";
import { describeError } from "../lib/api";
import { MAX_CSV_BYTES, validateCsvFile } from "../lib/batch";
import { useUploadBatch } from "../lib/hooks";
import { SAMPLE_CSV } from "../lib/sampleCsv";

export function CsvUploadCard({ onUploaded }: { onUploaded: (batchId: string) => void }) {
  const upload = useUploadBatch();
  const [file, setFile] = useState<File | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [inputKey, setInputKey] = useState(0); // remounting the input is how a file input is cleared

  function onPick(e: ChangeEvent<HTMLInputElement>) {
    setFile(e.target.files?.[0] ?? null);
    setFormError(null);
    upload.reset();
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const err = validateCsvFile(file);
    setFormError(err);
    if (err || !file) return;
    upload.mutate(file, {
      onSuccess: (batch) => {
        setFile(null);
        setInputKey((k) => k + 1);
        onUploaded(batch.id);
      },
    });
  }

  const pending = upload.isPending;
  const sampleHref = `data:text/csv;charset=utf-8,${encodeURIComponent(SAMPLE_CSV)}`;
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-base font-semibold">Bulk upload (CSV)</h2>
      <p className="mt-1 text-sm text-slate-500">
        Columns: <code>source</code>, <code>raw_text</code>, optional <code>external_id</code>. Up to 100
        rows, {MAX_CSV_BYTES / 1000} KB. Bad rows are reported and skipped; the rest are processed.{" "}
        <a href={sampleHref} download="sample-leads.csv" className="underline">Download a sample</a>
      </p>

      <form onSubmit={onSubmit} className="mt-3 flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor="csv_file" className="block text-sm font-medium">CSV file</label>
          <input
            key={inputKey} id="csv_file" type="file" accept=".csv,text/csv"
            disabled={pending} onChange={onPick} className="mt-1 block text-sm"
          />
        </div>
        <button
          type="submit" disabled={pending} aria-busy={pending}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-60"
        >
          {pending ? "Uploading…" : "Upload CSV"}
        </button>
      </form>

      {formError && <p role="alert" className="mt-3 text-sm text-rose-700">{formError}</p>}
      {upload.isError && (
        <p role="alert" className="mt-3 text-sm text-rose-700">{describeError(upload.error)}</p>
      )}
      {upload.isSuccess && (
        <div role="status" className="mt-3 space-y-1 text-sm text-slate-700">
          <p>
            Batch accepted: {upload.data.total} rows ({upload.data.counts.invalid} invalid,{" "}
            {upload.data.counts.duplicates} duplicate). Progress is shown below.
          </p>
          {upload.data.warnings.map((w) => <p key={w} className="text-amber-800">{w}</p>)}
        </div>
      )}
    </section>
  );
}