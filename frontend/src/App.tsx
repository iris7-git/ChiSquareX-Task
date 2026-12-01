import { useEffect, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL as string;

type Health = { status: string; db: string; version: string };
type State =
  | { kind: "loading" }
  | { kind: "ok"; data: Health }
  | { kind: "error"; message: string };

export default function App() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API_URL}/api/health`, { signal: controller.signal })
      .then(async (r) => {
        const data = (await r.json()) as Health;
        setState(r.ok ? { kind: "ok", data } : { kind: "error", message: `DB: ${data.db}` });
      })
      .catch((e: Error) => {
        if (e.name !== "AbortError") setState({ kind: "error", message: e.message });
      });
    return () => controller.abort();
  }, []);

  return (
    <main className="mx-auto max-w-xl p-8">
      <h1 className="text-2xl font-semibold">Lead Intake & Triage</h1>
      <p className="mt-4 text-sm text-gray-600">
        {state.kind === "loading" && "Connecting to backend (it may be waking up)…"}
        {state.kind === "ok" && `Backend ${state.data.status} · DB ${state.data.db} · v${state.data.version}`}
        {state.kind === "error" && `Backend unreachable: ${state.message}`}
      </p>
    </main>
  );
}