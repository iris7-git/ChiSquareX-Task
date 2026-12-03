import { useCallback, useMemo, useSyncExternalStore } from "react";
import { STATUS_FILTERS, type StatusFilter } from "./types";

const EVENT = "urlstatechange";
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface UrlState {
  status: StatusFilter;
  lead: string | null;
  batch: string | null;
}

const asUuid = (v: string | null) => (v && UUID_RE.test(v) ? v : null);

export function parseSearch(search: string): UrlState {
  const p = new URLSearchParams(search);
  const status = p.get("status") ?? "";
  return {
    status: (STATUS_FILTERS as readonly string[]).includes(status) ? (status as StatusFilter) : "ALL",
    lead: asUuid(p.get("lead")),
    batch: asUuid(p.get("batch")),
  };
}

function subscribe(cb: () => void): () => void {
  window.addEventListener("popstate", cb);
  window.addEventListener(EVENT, cb);
  return () => {
    window.removeEventListener("popstate", cb);
    window.removeEventListener(EVENT, cb);
  };
}

function setOrDelete(params: URLSearchParams, key: string, value: string | null | undefined) {
  if (value) params.set(key, value);
  else params.delete(key);
}

/** Filter, open lead and open batch live in the URL (?status=…&lead=…&batch=…). */
export function useUrlState(): [UrlState, (patch: Partial<UrlState>) => void] {
  const search = useSyncExternalStore(subscribe, () => window.location.search, () => "");
  const state = useMemo(() => parseSearch(search), [search]);

  const update = useCallback((patch: Partial<UrlState>) => {
    const params = new URLSearchParams(window.location.search);
    if ("status" in patch) setOrDelete(params, "status", patch.status === "ALL" ? null : patch.status);
    if ("lead" in patch) setOrDelete(params, "lead", patch.lead);
    if ("batch" in patch) setOrDelete(params, "batch", patch.batch);
    const qs = params.toString();
    window.history.pushState(null, "", qs ? `?${qs}` : window.location.pathname);
    window.dispatchEvent(new Event(EVENT));
  }, []);

  return [state, update];
}