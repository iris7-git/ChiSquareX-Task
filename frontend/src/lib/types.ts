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
  events: TraceEvent[];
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