import { ApiError, api } from "./api";
import { isInFlight } from "./format";
import type { StatusFilter } from "./types";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import type { LeadDetail } from "./types";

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

/** Runs a lead mutation, shows the returned detail immediately, then refetches list + detail
 *  (also on error, so a 409 pulls the winning reviewer's state). */
export function useLeadAction<V>(leadId: string, fn: (vars: V) => Promise<LeadDetail>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (lead) => {
      qc.setQueryData(["lead", leadId], lead);
    },
    onSettled: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["leads"] }),
        qc.invalidateQueries({ queryKey: ["lead", leadId] }),
      ]);
    },
  });
}

export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: ({ signal }) => api.getSettings(signal),
    refetchOnWindowFocus: false,
  });
}

export function useSaveSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (url: string | null) => api.saveSettings(url),
    onSuccess: (data) => {
      qc.setQueryData(["settings"], data);
    },
  });
}

export function useTestWebhook() {
  return useMutation({ mutationFn: () => api.testWebhook() });
}

const REVIEWER_KEY = "reviewerName";
function readReviewer(): string {
  try {
    return localStorage.getItem(REVIEWER_KEY) ?? "";
  } catch {
    return ""; // storage blocked (private mode): the name just isn't remembered
  }
}

export function useReviewerName() {
  const [name, setName] = useState(readReviewer);
  const update = useCallback((v: string) => {
    setName(v);
    try {
      localStorage.setItem(REVIEWER_KEY, v);
    } catch {
      /* ignore: persistence is a convenience only */
    }
  }, []);
  return [name, update] as const;
}

export function useBatch(id: string | null) {
  return useQuery({
    queryKey: ["batch", id],
    queryFn: ({ signal }) => api.getBatch(id as string, signal),
    enabled: id !== null,
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 2,
    // Poll while any row is still being processed; stop once the batch is done.
    refetchInterval: (query) => {
      const d = query.state.data;
      return d && d.counts.in_flight > 0 ? 2000 : false;
    },
  });
}

export function useUploadBatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => api.uploadBatch(file),
    onSuccess: async (batch) => {
      qc.setQueryData(["batch", batch.id], batch);
      await qc.invalidateQueries({ queryKey: ["leads"] });
    },
  });
}