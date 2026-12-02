import { useCallback, useMemo, useSyncExternalStore } from "react";
import { STATUS_FILTERS, type StatusFilter } from "./types";

const EVENT = "urlstatechange";
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface UrlState {
  status: StatusFilter;
  lead: string | null;
}

export function parseSearch(search: string): UrlState {
  const p = new URLSearchParams(search);
  const status = p.get("status") ?? "";
  const lead = p.get("lead");
  return {
    status: (STATUS_FILTERS as readonly string[]).includes(status) ? (status as StatusFilter) : "ALL",
    lead: lead && UUID_RE.test(lead) ? lead : null,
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

/** Filter + open lead live in the URL (?status=…&lead=…) so views are linkable. */
export function useUrlState(): [UrlState, (patch: Partial<UrlState>) => void] {
  const search = useSyncExternalStore(subscribe, () => window.location.search, () => "");
  const state = useMemo(() => parseSearch(search), [search]);

  const update = useCallback((patch: Partial<UrlState>) => {
    const params = new URLSearchParams(window.location.search);
    if ("status" in patch) {
      if (!patch.status || patch.status === "ALL") params.delete("status");
      else params.set("status", patch.status);
    }
    if ("lead" in patch) {
      if (patch.lead) params.set("lead", patch.lead);
      else params.delete("lead");
    }
    const qs = params.toString();
    window.history.pushState(null, "", qs ? `?${qs}` : window.location.pathname);
    window.dispatchEvent(new Event(EVENT));
  }, []);

  return [state, update];
}