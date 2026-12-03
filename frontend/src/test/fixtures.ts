import type { LeadDetail } from "../lib/types";
import type { BatchDetail } from "../lib/types";

export function makeLead(over: Partial<LeadDetail> = {}): LeadDetail {
  return {
    id: "lead-1", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
    source: "email", external_id: null, raw_text: "hello", status: "NEEDS_REVIEW",
    pipeline_state: "DONE",
    extracted: {
      contact_name: "Asha", email: "asha@gmail.com", company_name: "Acme", company_domain: null,
      intent: "SALES", urgency: "LOW", budget: null, summary: "Wants pricing",
      confidence_score: 0.8, missing_fields: ["company_domain", "budget"],
    },
    enrichment: null, confidence_score: 0.8, routing_reason: "Needs review",
    reviewed_by: null, reviewed_at: null, review_note: null, deliveries: [], events: [],
    ...over,
  };
}

export function makeBatch(over: Partial<BatchDetail> = {}): BatchDetail {
  return {
    id: "b-1", filename: "leads.csv", created_at: "2026-01-01T00:00:00Z", total: 3,
    counts: {
      accepted: 2, duplicates: 0, invalid: 1, errors: 0, in_flight: 1, failed: 0,
      by_status: { AUTO_QUALIFIED: 1, NEEDS_REVIEW: 0, APPROVED: 0, REJECTED: 0 },
    },
    done: false,
    rows: [
      { row_number: 1, outcome: "ACCEPTED", state: "DONE", lead_id: "lead-1", lead_status: "AUTO_QUALIFIED",
        source: "email", external_id: null, error: null },
      { row_number: 2, outcome: "ACCEPTED", state: "PROCESSING", lead_id: "lead-2", lead_status: null,
        source: "dm", external_id: "X2", error: null },
      { row_number: 3, outcome: "INVALID", state: null, lead_id: null, lead_status: null,
        source: "fax", external_id: null, error: "source: Input should be 'email'" },
    ],
    warnings: [],
    ...over,
  };
}