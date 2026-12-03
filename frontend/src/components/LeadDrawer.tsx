import { useEffect, type ReactNode } from "react";
import { describeError } from "../lib/api";
import { formatConfidence, formatTime } from "../lib/format";
import { useLeadDetail } from "../lib/hooks";
import { canReview } from "../lib/review";
import { StatusBadge } from "./Badges";
import { DeliveryLog } from "./DeliveryLog";
import { ReviewPanel } from "./ReviewPanel";
import { Section } from "./Section";
import { TraceTimeline } from "./TraceTimeline";

function Field({ label, value }: { label: string; value: ReactNode }) {
  const empty = value === null || value === undefined || value === "";
  return (
    <div className="grid grid-cols-3 gap-2 text-sm">
      <dt className="text-slate-500">{label}</dt>
      <dd className="col-span-2 break-words">{empty ? <em className="text-slate-400">not found</em> : value}</dd>
    </div>
  );
}

const yesNo = (b: boolean) => (b ? "Yes" : "No");

export function LeadDrawer({ leadId, onClose }: { leadId: string | null; onClose: () => void }) {
  const q = useLeadDetail(leadId);

  useEffect(() => {
    if (!leadId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [leadId, onClose]);

  if (!leadId) return null;
  const lead = q.data;
  const ex = lead?.extracted;
  const en = lead?.enrichment;

  return (
    <div className="fixed inset-0 z-20 flex justify-end bg-slate-900/30" onClick={onClose}>
      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="lead-drawer-title"
        className="h-full w-full max-w-xl space-y-6 overflow-y-auto bg-white p-5 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="lead-drawer-title" className="text-lg font-semibold">Lead detail</h2>
            <p className="break-all font-mono text-xs text-slate-500">{leadId}</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded px-2 py-1 text-slate-500 hover:bg-slate-100">✕</button>
        </div>

        {q.isPending && <p className="text-sm text-slate-500">Loading…</p>}
        {q.isError && (
          <p role="alert" className="text-sm text-rose-700">
            {q.error instanceof Error && "status" in q.error && q.error.status === 404
              ? "Lead not found."
              : describeError(q.error)}
          </p>
        )}

        {lead && (
          <>
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <StatusBadge status={lead.status} pipelineState={lead.pipeline_state} />
              <span className="text-slate-500">via {lead.source}</span>
              <span className="text-slate-500">{formatTime(lead.created_at)}</span>
              <span className="text-slate-400">state: {lead.pipeline_state}</span>
            </div>

            <Section title="Routing reason">
              <p className="rounded-md bg-slate-50 p-3 text-sm">{lead.routing_reason ?? "Not routed yet."}</p>
            </Section>

            {lead.reviewed_by && (
              <Section title="Reviewed">
                <p className="text-sm">
                  By <strong>{lead.reviewed_by}</strong>
                  {lead.reviewed_at ? ` on ${formatTime(lead.reviewed_at)}` : ""}
                </p>
                {lead.review_note && (
                  <p className="whitespace-pre-wrap break-words rounded-md bg-slate-50 p-3 text-sm">{lead.review_note}</p>
                )}
              </Section>
            )}

            {canReview(lead) && <ReviewPanel key={lead.id} lead={lead} />}
            <DeliveryLog lead={lead} />

            <Section title="Raw input">
              <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-md bg-slate-50 p-3 text-sm">
                {lead.raw_text}
              </pre>
            </Section>

            <Section title="Extracted">
              {ex ? (
                <>
                  <dl className="space-y-1">
                    <Field label="Contact" value={ex.contact_name} />
                    <Field label="Email" value={ex.email} />
                    <Field label="Company" value={ex.company_name} />
                    <Field label="Domain" value={ex.company_domain} />
                    <Field label="Intent" value={ex.intent} />
                    <Field label="Urgency" value={ex.urgency} />
                    <Field label="Budget" value={ex.budget} />
                    <Field label="Confidence" value={formatConfidence(ex.confidence_score)} />
                    <Field label="Summary" value={ex.summary} />
                  </dl>
                  {ex.missing_fields.length > 0 && (
                    <p className="text-xs text-slate-500">Missing: {ex.missing_fields.join(", ")}</p>
                  )}
                </>
              ) : (
                <p className="text-sm text-slate-500">Not extracted yet.</p>
              )}
            </Section>

            <Section title="Enrichment">
              {en ? (
                <>
                  <dl className="space-y-1">
                    <Field label="Domain valid (MX)" value={yesNo(en.domain_valid)} />
                    <Field label="Free email" value={yesNo(en.is_free_email)} />
                    <Field label="Website live" value={yesNo(en.website_live)} />
                    <Field label="HTTP status" value={en.website_status_code} />
                    <Field label="Page title" value={en.website_title} />
                  </dl>
                  {en.enrichment_errors.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {en.enrichment_errors.map((c) => (
                        <span key={c} className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-xs text-rose-700">{c}</span>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="text-sm text-slate-500">Not enriched yet.</p>
              )}
            </Section>

            <Section title="Execution trace">
              <TraceTimeline events={lead.events} />
            </Section>
          </>
        )}
      </aside>
    </div>
  );
}