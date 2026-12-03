import type { BatchDetail } from "./types";

export const MAX_CSV_BYTES = 1_000_000;

/** Quick pre-check only; the server is the authority on headers, rows and size. */
export function validateCsvFile(file: File | null): string | null {
  if (!file) return "Choose a .csv file first.";
  if (!/\.csv$/i.test(file.name)) return "The file must have a .csv extension.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_CSV_BYTES) {
    return `File is too large (${Math.round(file.size / 1000)} KB; max ${MAX_CSV_BYTES / 1000} KB).`;
  }
  return null;
}

export function batchProgress(b: BatchDetail) {
  const finished = b.total - b.counts.in_flight;
  const percent = b.total === 0 ? 100 : Math.round((finished / b.total) * 100);
  return { finished, total: b.total, percent };
}