import type { LeadDetail } from "../lib/types";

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