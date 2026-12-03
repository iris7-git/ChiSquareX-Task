import { describe, expect, it } from "vitest";
import { summarizeEvent } from "./trace";
import type { TraceEvent } from "./types";

const ev = (stage: string, ok: boolean, detail: Record<string, unknown> | null): TraceEvent => ({
  id: 1, stage, ok, detail, created_at: "2026-01-01T00:00:00Z",
});

describe("summarizeEvent", () => {
  it("describes ingestion and duplicates", () => {
    expect(summarizeEvent(ev("INGESTED", true, { channel: "ui", source: "email" }))).toContain("ui");
    expect(summarizeEvent(ev("DUPLICATE", true, { channel: "api" }))).toMatch(/not reprocessed/);
  });
  it("describes successful and failed LLM attempts", () => {
    expect(summarizeEvent(ev("LLM_ATTEMPT", true, { kind: "initial", model: "m1", latency_ms: 812 }))).toContain("812 ms");
    expect(summarizeEvent(ev("LLM_ATTEMPT", false, { kind: "fallback", model: "m2", error_kind: "RATE_LIMITED" }))).toContain("RATE_LIMITED");
  });
  it("describes validation outcomes", () => {
    expect(summarizeEvent(ev("VALIDATION", true, { grounding_fired: ["email_not_in_text"] }))).toContain("email_not_in_text");
    expect(summarizeEvent(ev("VALIDATION", false, { errors: [{}, {}] }))).toContain("2 problem");
  });
  it("describes extraction, enrichment and routing", () => {
    expect(summarizeEvent(ev("EXTRACTION", false, { outcome: "safe_default", reason: "RATE_LIMITED" }))).toContain("Safe default");
    expect(summarizeEvent(ev("ENRICHMENT", false, { errors: ["DNS_NXDOMAIN"] }))).toContain("DNS_NXDOMAIN");
    expect(summarizeEvent(ev("ROUTING", true, { status: "REJECTED", rule: "SPAM" }))).toBe("REJECTED · SPAM");
  });
  it("tolerates missing detail and unknown stages", () => {
    expect(summarizeEvent(ev("LLM_ATTEMPT", true, null))).toContain("?");
    expect(summarizeEvent(ev("SOMETHING_NEW", true, null))).toBe("SOMETHING_NEW");
  });
  it("labels retry and repair attempts", () => {
    expect(summarizeEvent(ev("LLM_ATTEMPT", false, { kind: "retry", model: "m1", error_kind: "SERVER" })))
      .toContain("same-model retry");
    expect(summarizeEvent(ev("LLM_ATTEMPT", true, { kind: "repair", model: "m1", latency_ms: 5 })))
      .toContain("repair attempt");
  });
  it("describes review, webhook and rerun events", () => {
    expect(summarizeEvent(ev("REVIEW_EDIT", true, { actor: "Asha", diff: { email: {}, budget: {} } })))
      .toBe("Asha edited: email, budget");
    expect(summarizeEvent(ev("REVIEW_DECISION", true, { actor: "Asha", decision: "APPROVED" })))
      .toBe("Asha set APPROVED");
    expect(summarizeEvent(ev("WEBHOOK", true, { event: "lead.approved", trigger: "approve", attempt: 1, status_code: 200 })))
      .toBe("lead.approved delivery (approve, attempt 1): HTTP 200");
    expect(summarizeEvent(ev("WEBHOOK", false, { event: "lead.approved", trigger: "auto", attempt: 2, error_code: "TIMEOUT" })))
      .toContain("TIMEOUT");
    expect(summarizeEvent(ev("RERUN", true, { actor: "Asha" }))).toContain("Asha");
  });
  it("describes recovery", () => {
    expect(summarizeEvent(ev("RECOVERY", true, { reason: "startup", previous_state: "QUEUED", age_s: 90 })))
      .toBe("Picked up by recovery (startup); was QUEUED for 90 s");
  });
});