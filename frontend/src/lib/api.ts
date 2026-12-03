import type {
  BatchDetail,
  EditPatch, Health, LeadDetail, LeadList, Settings, StatusFilter,
  SubmitBody, SubmitResponse, WebhookTestResult,
} from "./types";

const API_URL = ((import.meta.env.VITE_API_URL as string | undefined) ?? "").replace(/\/+$/, "");

export interface ApiErrorDetail {
  field: string;
  message: string;
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: ApiErrorDetail[];

  constructor(status: number, code: string, message: string, details: ApiErrorDetail[] = []) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function rawFetch(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(`${API_URL}${path}`, init);
  } catch (e) {
    if (e instanceof DOMException) {
      if (e.name === "AbortError") throw e;
      if (e.name === "TimeoutError") {
        throw new ApiError(
          0, "timeout",
          "The server took too long to answer. The lead may still finish processing; check the table shortly.",
        );
      }
    }
    throw new ApiError(0, "network", "Cannot reach the server. It may be waking up; try again in a moment.");
  }
}

async function toApiError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as { error?: string; message?: string; details?: ApiErrorDetail[] };
    return new ApiError(
      res.status, body.error ?? "http_error", body.message ?? `Request failed (${res.status})`, body.details ?? [],
    );
  } catch {
    return new ApiError(res.status, "http_error", `Request failed (${res.status})`);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await rawFetch(path, init);
  if (res.ok) return (await res.json()) as T;
  throw await toApiError(res);
}

function timeoutSignal(ms: number): AbortSignal | undefined {
  return typeof AbortSignal !== "undefined" && "timeout" in AbortSignal ? AbortSignal.timeout(ms) : undefined;
}

function jsonInit(method: string, body: unknown, timeoutMs = 60_000): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: timeoutSignal(timeoutMs),
  };
}
const leadPath = (id: string, suffix = "") => `/api/leads/${encodeURIComponent(id)}${suffix}`;

export function describeError(e: unknown): string {
  if (e instanceof ApiError) {
    return e.details.length ? e.details.map((d) => `${d.field}: ${d.message}`).join("; ") : e.message;
  }
  return e instanceof Error ? e.message : "Something went wrong";
}

export interface ExportFile {
  blob: Blob;
  filename: string;
  truncated: boolean;
  rows: number;
}

export const api = {
  async health(signal?: AbortSignal): Promise<Health> {
    const res = await rawFetch("/api/health", { signal });
    if (res.ok || res.status === 503) return (await res.json()) as Health; // 503 body says what is degraded
    throw await toApiError(res);
  },

  listLeads(
    params: { status: StatusFilter; cursor?: string; limit?: number },
    signal?: AbortSignal,
  ): Promise<LeadList> {
    const q = new URLSearchParams({ status: params.status, limit: String(params.limit ?? 25) });
    if (params.cursor) q.set("cursor", params.cursor);
    return request<LeadList>(`/api/leads?${q.toString()}`, { signal });
  },

  getLead(id: string, signal?: AbortSignal): Promise<LeadDetail> {
    return request<LeadDetail>(`/api/leads/${encodeURIComponent(id)}`, { signal });
  },

  submitLead(body: SubmitBody): Promise<SubmitResponse> {
    return request<SubmitResponse>("/api/leads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: timeoutSignal(90_000), // server finishes within ~45 s; don't hang forever beyond that
    });
  },
    editLead(id: string, body: EditPatch & { reviewer: string }): Promise<LeadDetail> {
    return request<LeadDetail>(leadPath(id), jsonInit("PATCH", body));
  },
  approveLead(id: string, body: { reviewer: string; note?: string }): Promise<LeadDetail> {
    return request<LeadDetail>(leadPath(id, "/approve"), jsonInit("POST", body));
  },
  rejectLead(id: string, body: { reviewer: string; note?: string }): Promise<LeadDetail> {
    return request<LeadDetail>(leadPath(id, "/reject"), jsonInit("POST", body));
  },
  retryWebhook(id: string): Promise<LeadDetail> {
    return request<LeadDetail>(leadPath(id, "/webhook/retry"), jsonInit("POST", {}));
  },
  rerunLead(id: string, body: { reviewer: string }): Promise<LeadDetail> {
    return request<LeadDetail>(leadPath(id, "/rerun"), jsonInit("POST", body, 90_000));
  },
  getSettings(signal?: AbortSignal): Promise<Settings> {
    return request<Settings>("/api/settings", { signal });
  },
  saveSettings(webhookUrl: string | null): Promise<Settings> {
    return request<Settings>("/api/settings", jsonInit("PUT", { webhook_url: webhookUrl }));
  },
  testWebhook(): Promise<WebhookTestResult> {
    return request<WebhookTestResult>("/api/settings/webhook/test", jsonInit("POST", {}));
  },
    uploadBatch(file: File): Promise<BatchDetail> {
    const form = new FormData();
    form.append("file", file); // no Content-Type header: the browser adds the multipart boundary
    return request<BatchDetail>("/api/batches", {
      method: "POST",
      body: form,
      signal: timeoutSignal(60_000),
    });
  },
  getBatch(id: string, signal?: AbortSignal): Promise<BatchDetail> {
    return request<BatchDetail>(`/api/batches/${encodeURIComponent(id)}`, { signal });
  },

  async exportLeads(status: StatusFilter): Promise<ExportFile> {
    const q = new URLSearchParams({ status });
    const res = await rawFetch(`/api/leads/export.csv?${q.toString()}`, {
      signal: timeoutSignal(90_000),
    });
    if (!res.ok) throw await toApiError(res);
    const match = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "");
    return {
      blob: await res.blob(),
      filename: match?.[1] ?? "leads.csv",
      truncated: res.headers.get("X-Export-Truncated") === "true",
      rows: Number(res.headers.get("X-Export-Rows") ?? 0),
    };
  },
};