export const STATUS_FILTERS = ["ALL", "AUTO_QUALIFIED", "NEEDS_REVIEW", "APPROVED", "REJECTED"] as const;
export type StatusFilter = (typeof STATUS_FILTERS)[number];
export type LeadStatus = Exclude<StatusFilter, "ALL">;
export const SOURCES = ["email", "form", "dm", "transcript"] as const;
export type Source = (typeof SOURCES)[number];

export interface LeadListItem {
  id: string;
  created_at: string;
  source: string;
  status: LeadStatus | null;
  pipeline_state: string;
  intent: string | null;
  urgency: string | null;
  confidence_score: number | null;
  contact_name: string | null;
  email: string | null;
  company_name: string | null;
  summary: string | null;
  routing_reason: string | null;
}

export interface LeadList {
  items: LeadListItem[];
  next_cursor: string | null;
  counts: Record<StatusFilter, number>;
}

export interface Extracted {
  contact_name: string | null;
  email: string | null;
  company_name: string | null;
  company_domain: string | null;
  intent: string;
  urgency: string;
  budget: string | null;
  summary: string;
  confidence_score: number;
  missing_fields: string[];
}

export interface Enrichment {
  domain_valid: boolean;
  is_free_email: boolean;
  website_live: boolean;
  website_status_code: number | null;
  website_title: string | null;
  enrichment_errors: string[];
}

export interface TraceEvent {
  id: number;
  stage: string;
  ok: boolean;
  detail: Record<string, unknown> | null;
  created_at: string;
}

export interface Delivery {
  id: number;
  delivery_id: string;
  event: string;
  trigger: string;
  attempt: number;
  url_display: string;
  status: "SUCCESS" | "FAILED";
  status_code: number | null;
  error_code: string | null;
  response_snippet: string | null;
  duration_ms: number;
  created_at: string;
}

export interface LeadDetail {
  id: string;
  created_at: string;
  updated_at: string;
  source: string;
  external_id: string | null;
  raw_text: string;
  status: LeadStatus | null;
  pipeline_state: string;
  extracted: Extracted | null;
  enrichment: Enrichment | null;
  confidence_score: number | null;
  routing_reason: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  deliveries: Delivery[];
  events: TraceEvent[];
}

export const EDIT_KEYS = [
  "contact_name", "email", "company_name", "company_domain",
  "intent", "urgency", "budget", "summary",
] as const;
export type EditKey = (typeof EDIT_KEYS)[number];
/** Only the changed keys; null clears an optional field. */
export type EditPatch = Partial<Record<EditKey, string | null>>;

export interface Settings {
  webhook_url: string | null;
  warning?: string | null;
}

export interface WebhookTestResult {
  ok: boolean;
  status_code: number | null;
  error_code: string | null;
  response_snippet: string | null;
  duration_ms: number;
  target: string;
}

export interface SubmitBody {
  source: Source;
  raw_text: string;
}

export interface SubmitResponse {
  lead_id: string;
  duplicate: boolean;
  pipeline_state: string;
  status: LeadStatus | null;
  message: string;
  extracted: Extracted | null;
  enrichment: Enrichment | null;
  routing_reason: string | null;
}

export interface Health {
  status: string;
  db: string;
  version: string;
}

export type BatchOutcome = "ACCEPTED" | "DUPLICATE" | "INVALID" | "ERROR";

export interface BatchRow {
  row_number: number;
  outcome: BatchOutcome;
  state: string | null; // pipeline_state of the linked lead
  lead_id: string | null;
  lead_status: LeadStatus | null;
  source: string | null;
  external_id: string | null;
  error: string | null;
}

export interface BatchCounts {
  accepted: number;
  duplicates: number;
  invalid: number;
  errors: number;
  in_flight: number;
  failed: number;
  by_status: Record<LeadStatus, number>;
}

export interface BatchDetail {
  id: string;
  filename: string;
  created_at: string;
  total: number;
  counts: BatchCounts;
  done: boolean;
  rows: BatchRow[];
  warnings: string[];
}