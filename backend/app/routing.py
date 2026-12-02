"""Deterministic triage. The LLM never sets status; this function does, from validated data.

Rules are first-match, in this order (each decision carries a stable `rule` code):
  1. extraction_failed        -> NEEDS_REVIEW  (guard: an outage must NOT look like gibberish)
  2. intent SPAM              -> REJECTED
  3. gibberish                -> REJECTED      (UNKNOWN + confidence < 0.30 + no email)
  4. no blockers              -> AUTO_QUALIFIED
  5. otherwise                -> NEEDS_REVIEW  (first blocker is the reason; all are recorded)
"""

from dataclasses import dataclass

from app.domains import email_domain, is_free_email_domain
from app.enrichment.schema import EnrichmentResult
from app.extraction.schema import ExtractedLead

AUTO_CONFIDENCE = 0.75  # inclusive
GIBBERISH_CONFIDENCE = 0.30  # strictly below
AUTO_INTENTS = frozenset({"SALES", "PARTNERSHIP"})

PIPELINE_FAILED_REASON = (
    "The pipeline hit an internal error before routing; the lead was kept for manual review."
)


@dataclass(frozen=True)
class RoutingDecision:
    status: str  # AUTO_QUALIFIED | NEEDS_REVIEW | REJECTED
    rule: str  # stable machine code, e.g. REVIEW_FREE_EMAIL_PROVIDER
    reason: str  # human-readable, shown in the UI and API
    blockers: tuple[str, ...] = ()  # every reason it did not auto-qualify (observability)


def _same_company(email_dom: str, company_dom: str | None) -> bool:
    return bool(company_dom) and (email_dom == company_dom or email_dom.endswith("." + company_dom))


def route(
    extracted: ExtractedLead,
    enrichment: EnrichmentResult,
    *,
    extraction_failed: bool = False,
) -> RoutingDecision:
    conf = extracted.confidence_score

    # 1. Outage guard: the safe default (UNKNOWN, 0.0, no email) would otherwise match the
    #    gibberish rule below and silently reject every lead during an LLM outage.
    if extraction_failed:
        return RoutingDecision(
            "NEEDS_REVIEW",
            "EXTRACTION_FAILED",
            "Automatic extraction was unavailable (LLM failure), so no field could be trusted; "
            "routed to manual review.",
        )

    # 2. Spam
    if extracted.intent == "SPAM":
        return RoutingDecision("REJECTED", "SPAM", f"Classified as spam (confidence {conf:.2f}).")

    # 3. Gibberish / no actionable request
    if extracted.intent == "UNKNOWN" and conf < GIBBERISH_CONFIDENCE and not extracted.email:
        return RoutingDecision(
            "REJECTED",
            "GIBBERISH",
            f"No actionable request: intent unclear, confidence {conf:.2f} < "
            f"{GIBBERISH_CONFIDENCE:.2f}, and no contact details.",
        )

    ed = email_domain(extracted.email) if extracted.email else None
    # Recomputed from the email on purpose: if enrichment degraded, is_free_email may be a
    # false default, and a free-mail lead must never auto-qualify because of that.
    is_free = enrichment.is_free_email or (ed is not None and is_free_email_domain(ed))

    email_verified = bool(ed) and not is_free and enrichment.domain_valid
    website_verified = (
        bool(ed) and not is_free and enrichment.website_live
        and _same_company(ed, extracted.company_domain)
    )

    blockers: list[str] = []
    if extracted.intent == "SUPPORT":
        blockers.append("support_request")
    elif extracted.intent not in AUTO_INTENTS:
        blockers.append("intent_unclear")
    if conf < AUTO_CONFIDENCE:
        blockers.append("low_confidence")
    if not extracted.email:
        blockers.append("no_contact_email")
    elif is_free:
        blockers.append("free_email_provider")
    elif not (email_verified or website_verified):
        blockers.append("business_email_unverified")

    # 4. Auto-qualify iff nothing blocks it
    if not blockers:
        if email_verified:
            return RoutingDecision(
                "AUTO_QUALIFIED",
                "AUTO_EMAIL_VERIFIED",
                f"Auto-qualified: {extracted.intent} intent, confidence {conf:.2f} >= "
                f"{AUTO_CONFIDENCE:.2f}, business email {extracted.email} on {ed} with valid mail records.",
            )
        return RoutingDecision(
            "AUTO_QUALIFIED",
            "AUTO_WEBSITE_VERIFIED",
            f"Auto-qualified: {extracted.intent} intent, confidence {conf:.2f} >= "
            f"{AUTO_CONFIDENCE:.2f}, business email on {ed} matches the live company website "
            f"(HTTP {enrichment.website_status_code}).",
        )

    # 5. Needs review: first blocker is the headline, the rest are appended
    first = blockers[0]
    errors = ", ".join(enrichment.enrichment_errors) or "none"
    headline = {
        "support_request": "Support request, not a sales/partnership lead.",
        "intent_unclear": f"Intent could not be determined ({extracted.intent}).",
        "low_confidence": f"Confidence {conf:.2f} is below the {AUTO_CONFIDENCE:.2f} auto-qualify threshold.",
        "no_contact_email": "No contact email was found in the message.",
        "free_email_provider": f"Contact uses a free email provider ({ed}); needs a human decision.",
        "business_email_unverified": (
            f"Business email domain {ed} could not be verified (domain_valid="
            f"{str(enrichment.domain_valid).lower()}, website_live="
            f"{str(enrichment.website_live).lower()}, enrichment errors: {errors})."
        ),
    }[first]
    also = f" Also: {', '.join(blockers[1:])}." if len(blockers) > 1 else ""
    return RoutingDecision(
        "NEEDS_REVIEW", f"REVIEW_{first.upper()}", f"Needs review: {headline}{also}", tuple(blockers)
    )