import { ApiError } from "./api";
import type { Delivery, EditKey, EditPatch, Extracted, LeadDetail } from "./types";

export const INTENTS = ["SALES", "PARTNERSHIP", "SUPPORT", "SPAM", "UNKNOWN"] as const;
export const URGENCIES = ["HIGH", "MEDIUM", "LOW"] as const;
/** Required on the backend model, so blank is rejected rather than sent as null. */
const REQUIRED: ReadonlySet<EditKey> = new Set(["intent", "urgency", "summary"]);

export type Draft = Record<EditKey, string>;

export function draftFrom(ex: Extracted): Draft {
  return {
    contact_name: ex.contact_name ?? "",
    email: ex.email ?? "",
    company_name: ex.company_name ?? "",
    company_domain: ex.company_domain ?? "",
    intent: ex.intent,
    urgency: ex.urgency,
    budget: ex.budget ?? "",
    summary: ex.summary,
  };
}

/** Only keys whose normalised value differs from the stored one. Blank optional -> null. */
export function diffDraft(ex: Extracted, draft: Draft): EditPatch {
  const patch: EditPatch = {};
  for (const key of Object.keys(draft) as EditKey[]) {
    const next = draft[key].trim();
    const prev = (ex[key] ?? "").trim();
    if (next === prev) continue;
    patch[key] = REQUIRED.has(key) ? next : next === "" ? null : next;
  }
  return patch;
}

export function validateDraft(draft: Draft): Partial<Record<EditKey, string>> {
  const errors: Partial<Record<EditKey, string>> = {};
  for (const key of REQUIRED) {
    if (!draft[key].trim()) errors[key] = "Required.";
  }
  const email = draft.email.trim();
  if (email && !/^\S+@\S+$/.test(email)) errors.email = "Enter a valid email address.";
  return errors;
}

/** Maps 400 `details` to per-field messages ("body.email" -> "email"). */
export function fieldErrors(e: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (e instanceof ApiError) {
    for (const d of e.details) out[d.field.split(".").pop() ?? d.field] = d.message;
  }
  return out;
}

export function canReview(lead: LeadDetail): boolean {
  return lead.status === "NEEDS_REVIEW";
}

/** Mirrors the backend rule: NEEDS_REVIEW, pipeline failed or safe default, never hand-edited. */
export function canRerun(lead: LeadDetail): boolean {
  if (lead.status !== "NEEDS_REVIEW") return false;
  if (lead.events.some((e) => e.stage === "REVIEW_EDIT")) return false;
  const lastExtraction = lead.events.filter((e) => e.stage === "EXTRACTION").at(-1);
  return lead.pipeline_state === "FAILED" || lastExtraction?.detail?.outcome === "safe_default";
}

export function lastDelivery(deliveries: Delivery[]): Delivery | null {
  return deliveries.reduce<Delivery | null>((a, d) => (a === null || d.id > a.id ? d : a), null);
}

export function webhookAction(lead: LeadDetail): "retry" | "resend" | null {
  if (lead.status !== "AUTO_QUALIFIED" && lead.status !== "APPROVED") return null;
  if (lead.pipeline_state !== "DONE") return null;
  const last = lastDelivery(lead.deliveries);
  return last === null || last.status === "FAILED" ? "retry" : "resend";
}

export function hostOf(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).host;
  } catch {
    return null;
  }
}