import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { isInFlight } from "./format";
import type { StatusFilter } from "./types";

export function useHealth(maxRetries = 6, retryDelayMs = 5000) {
  return useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => api.health(signal),
    retry: maxRetries, // Render free tier cold start: keep trying instead of failing fast
    retryDelay: retryDelayMs,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });
}

export function useLeadsList(status: StatusFilter) {
  return useInfiniteQuery({
    queryKey: ["leads", status],
    queryFn: ({ pageParam, signal }) => api.listLeads({ status, cursor: pageParam }, signal),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    // Poll fast while something is processing, slowly otherwise (pauses in background tabs).
    refetchInterval: (query) => {
      const pages = query.state.data?.pages;
      const inFlight = pages?.some((p) => p.items.some((i) => isInFlight(i.pipeline_state)));
      return inFlight ? 4000 : 15000;
    },
  });
}

export function useLeadDetail(id: string | null) {
  return useQuery({
    queryKey: ["lead", id],
    queryFn: ({ signal }) => api.getLead(id as string, signal),
    enabled: id !== null,
    refetchInterval: (query) => {
      const d = query.state.data;
      return d && isInFlight(d.pipeline_state) ? 3000 : false;
    },
  });
}