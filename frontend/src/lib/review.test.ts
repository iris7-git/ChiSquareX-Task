import { describe, expect, it } from "vitest";
import { makeLead } from "../test/fixtures";
import { ApiError } from "./api";
import { canRerun, diffDraft, draftFrom, fieldErrors, validateDraft, webhookAction } from "./review";
import type { Delivery, TraceEvent } from "./types";

const lead = makeLead();
const ex = lead.extracted!;
const ev = (stage: string, detail: Record<string, unknown> | null = null): TraceEvent => ({
  id: Math.random(), stage, ok: true, detail, created_at: "2026-01-01T00:00:00Z",
});
const del = (id: number, status: "SUCCESS" | "FAILED"): Delivery => ({
  id, delivery_id: "d", event: "lead.approved", trigger: "approve", attempt: 1, url_display: "https://x",
  status, status_code: null, error_code: null, response_snippet: null, duration_ms: 1,
  created_at: "2026-01-01T00:00:00Z",
});

describe("diffDraft", () => {
  it("is empty when nothing changed (blank equals null)", () => {
    expect(diffDraft(ex, draftFrom(ex))).toEqual({});
  });
  it("sends only changed keys and null for cleared optional fields", () => {
    const d = { ...draftFrom(ex), company_name: " Globex ", contact_name: "  " };
    expect(diffDraft(ex, d)).toEqual({ company_name: "Globex", contact_name: null });
  });
});

describe("validateDraft", () => {
  it("requires intent, urgency and summary; checks email shape", () => {
    const d = { ...draftFrom(ex), summary: " ", email: "nope" };
    expect(validateDraft(d)).toEqual({ summary: "Required.", email: "Enter a valid email address." });
  });
});

describe("canRerun", () => {
  it("needs safe_default or FAILED, and no human edit", () => {
    expect(canRerun(lead)).toBe(false);
    const safe = makeLead({ events: [ev("EXTRACTION", { outcome: "safe_default" })] });
    expect(canRerun(safe)).toBe(true);
    expect(canRerun(makeLead({ pipeline_state: "FAILED" }))).toBe(true);
    expect(canRerun({ ...safe, events: [...safe.events, ev("REVIEW_EDIT")] })).toBe(false);
    expect(canRerun({ ...safe, status: "REJECTED" })).toBe(false);
  });
});

describe("webhookAction", () => {
  it("retry when none or last failed, resend when last succeeded, null otherwise", () => {
    expect(webhookAction(makeLead({ status: "APPROVED" }))).toBe("retry");
    expect(webhookAction(makeLead({ status: "APPROVED", deliveries: [del(2, "SUCCESS"), del(1, "FAILED")] }))).toBe("resend");
    expect(webhookAction(makeLead({ status: "APPROVED", deliveries: [del(1, "SUCCESS"), del(2, "FAILED")] }))).toBe("retry");
    expect(webhookAction(makeLead({ status: "REJECTED" }))).toBeNull();
  });
});

describe("fieldErrors", () => {
  it("maps details to the last path segment", () => {
    const e = new ApiError(400, "invalid_request", "x", [{ field: "body.email", message: "bad" }]);
    expect(fieldErrors(e)).toEqual({ email: "bad" });
    expect(fieldErrors(new Error("x"))).toEqual({});
  });
});