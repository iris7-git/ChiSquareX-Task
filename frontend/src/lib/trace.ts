import type { TraceEvent } from "./types";

function s(v: unknown): string {
  return v === undefined || v === null ? "?" : String(v);
}

const KIND_LABELS: Record<string, string> = {
  initial: "initial call",
  retry: "same-model retry",
  repair: "repair attempt",
  fallback: "fallback model",
};
const kindLabel = (k: unknown) => KIND_LABELS[String(k)] ?? s(k);

/** One-line, human-readable summary of a trace event (full JSON stays available in the UI). */
export function summarizeEvent(e: TraceEvent): string {
  const d = e.detail ?? {};
  switch (e.stage) {
    case "INGESTED":
      return `Received via ${s(d.channel)} (source: ${s(d.source)})`;
    case "DUPLICATE":
      return `Duplicate submission via ${s(d.channel)}; not reprocessed`;
    case "LLM_ATTEMPT":
      return e.ok
        ? `${kindLabel(d.kind)} on ${s(d.model)} answered in ${s(d.latency_ms)} ms`
        : `${kindLabel(d.kind)} on ${s(d.model)} failed: ${s(d.error_kind)}`;
    case "VALIDATION": {
      if (!e.ok) return `Output invalid: ${Array.isArray(d.errors) ? d.errors.length : "?"} problem(s)`;
      const fired = Array.isArray(d.grounding_fired) ? d.grounding_fired : [];
      return fired.length ? `Valid; grounding adjusted: ${fired.join(", ")}` : "Valid";
    }
    case "EXTRACTION":
      return d.outcome === "extracted"
        ? `Extracted by ${s(d.model_used)}${d.used_fallback_model ? " (fallback model)" : ""}, confidence ${s(d.confidence_score)}`
        : `Safe default used (${s(d.reason)})`;
    case "ENRICHMENT": {
      const errs = Array.isArray(d.errors) ? d.errors : [];
      return errs.length ? `Completed with issues: ${errs.join(", ")}` : "All performed checks passed";
    }
    case "ROUTING":
      return `${s(d.status)} · ${s(d.rule)}`;
    case "REVIEW_EDIT": {
      const changed = d.diff && typeof d.diff === "object" ? Object.keys(d.diff) : [];
      return `${s(d.actor ?? d.reviewer)} edited: ${changed.length ? changed.join(", ") : "?"}`;
    }
    case "REVIEW_DECISION":
      return `${s(d.actor ?? d.reviewer)} set ${s(d.decision ?? d.status)}`;
    case "WEBHOOK": {
      const outcome = e.ok
        ? `HTTP ${s(d.status_code)}`
        : `failed (${s(d.error_code)}${d.status_code ? `, HTTP ${s(d.status_code)}` : ""})`;
      return `${s(d.event)} delivery (${s(d.trigger)}, attempt ${s(d.attempt)}): ${outcome}`;
    }
    case "RERUN":
      return `Extraction re-run requested by ${s(d.actor ?? d.reviewer)}`;
    case "RECOVERY":
      return `Picked up by recovery (${s(d.reason)}); was ${s(d.previous_state)} for ${s(d.age_s)} s`;
    case "PIPELINE_ERROR":
      return `Internal error: ${s(d.error_type)}`;
    default:
      return e.stage;
  }
}