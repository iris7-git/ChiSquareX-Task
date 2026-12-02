import { useHealth } from "../lib/hooks";

export function HealthBanner({ maxRetries = 6, retryDelayMs = 5000 }: { maxRetries?: number; retryDelayMs?: number }) {
  const q = useHealth(maxRetries, retryDelayMs);

  if (q.isPending) {
    return (
      <p role="status" className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
        Connecting to backend… the free tier can take up to a minute to wake up.
      </p>
    );
  }
  if (q.isError) {
    return (
      <p role="alert" className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-800">
        Backend unreachable. Reload the page to try again.
      </p>
    );
  }
  if (q.data.status !== "ok") {
    return (
      <p role="status" className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
        Backend degraded · DB {q.data.db}
      </p>
    );
  }
  return (
    <p className="text-xs text-slate-500">
      Backend ok · DB {q.data.db} · v{q.data.version}
    </p>
  );
}