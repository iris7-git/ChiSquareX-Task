import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import update

from app.background import spawn
from app.services.deps import PipelineDeps

from app.config import get_settings
from app.db import SessionLocal
from app.enrichment.service import Enricher, EnrichmentOutcome, degraded_outcome
from app.extraction.chain import ExtractionChain, ExtractionOutcome
from app.extraction.provider import LLMProvider
from app.models import Lead, PipelineEvent
from app.routing import (
    AUTO_CONFIDENCE,
    GIBBERISH_CONFIDENCE,
    PIPELINE_FAILED_REASON,
    route,
)
from app.trace import TraceEvent

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineResult:
    lead_id: uuid.UUID
    pipeline_state: str
    status: str | None
    extracted: dict[str, Any] | None
    used_safe_default: bool
    enrichment: dict[str, Any] | None = None
    routing_reason: str | None = None


async def _claim(lead_id: uuid.UUID) -> str | None:
    """QUEUED -> PROCESSING atomically. Returns raw_text if we won the claim, else None."""
    async with SessionLocal() as s:
        row = (
            await s.execute(
                update(Lead)
                .where(Lead.id == lead_id, Lead.pipeline_state == "QUEUED")
                .values(pipeline_state="PROCESSING")
                .returning(Lead.raw_text)
            )
        ).first()
        await s.commit()
    return row.raw_text if row else None


async def _persist_success(
    lead_id: uuid.UUID, outcome: ExtractionOutcome, enrichment: EnrichmentOutcome
) -> PipelineResult:
    decision = route(
        outcome.extracted, enrichment.result, extraction_failed=outcome.used_safe_default
    )
    routing_event = TraceEvent(
        "ROUTING",
        True,
        {
            "status": decision.status,
            "rule": decision.rule,
            "reason": decision.reason,
            "blockers": list(decision.blockers),
            "extraction_failed": outcome.used_safe_default,
            "thresholds": {"auto_confidence": AUTO_CONFIDENCE, "gibberish_confidence": GIBBERISH_CONFIDENCE},
        },
    )
    extracted = outcome.extracted.model_dump(mode="json")
    enriched = enrichment.result.model_dump(mode="json")
    async with SessionLocal() as s:
        s.add_all(
            PipelineEvent(lead_id=lead_id, stage=e.stage, ok=e.ok, detail=e.detail)
            for e in [*outcome.events, *enrichment.events, routing_event]
        )
        await s.execute(
            update(Lead)
            .where(Lead.id == lead_id)
            .values(
                extracted=extracted,
                confidence_score=outcome.extracted.confidence_score,
                enrichment=enriched,
                status=decision.status,
                routing_reason=decision.reason,
                pipeline_state="DONE",
            )
        )
        await s.commit()
    return PipelineResult(
        lead_id, "DONE", decision.status, extracted, outcome.used_safe_default, enriched, decision.reason
    )


async def _mark_failed(lead_id: uuid.UUID, exc: Exception) -> None:
    """Our own bug (not an LLM/network problem). The lead is kept, flagged, and visible to a human."""
    try:
        async with SessionLocal() as s:
            s.add_all(
                [
                    PipelineEvent(
                        lead_id=lead_id, stage="PIPELINE_ERROR", ok=False,
                        detail={"error_type": type(exc).__name__},
                    ),
                    PipelineEvent(
                        lead_id=lead_id, stage="ROUTING", ok=False,
                        detail={
                            "status": "NEEDS_REVIEW", "rule": "PIPELINE_FAILED",
                            "reason": PIPELINE_FAILED_REASON, "blockers": [],
                        },
                    ),
                ]
            )
            await s.execute(
                update(Lead)
                .where(Lead.id == lead_id)
                .values(
                    pipeline_state="FAILED", status="NEEDS_REVIEW", routing_reason=PIPELINE_FAILED_REASON
                )
            )
            await s.commit()
    except Exception:
        logger.exception("could not mark lead %s as FAILED", lead_id)


async def process_lead(lead_id: uuid.UUID, *, deps: PipelineDeps) -> PipelineResult | None:
    """The one pipeline function every channel calls.
    claim -> extract -> enrich -> route -> persist -> (AUTO_QUALIFIED) background webhook.
    No DB connection is held during LLM/network calls. Never raises operationally."""
    raw_text = await _claim(lead_id)
    if raw_text is None:
        return None

    s = get_settings()
    try:
        chain = ExtractionChain(
            deps.provider,
            primary_model=s.gemini_primary_model,
            fallback_model=s.gemini_fallback_model,
            call_timeout_s=s.gemini_call_timeout_s,
            total_budget_s=s.gemini_total_budget_s,
        )
        outcome = await chain.run(raw_text)
        try:
            enrichment = await deps.enricher.enrich(outcome.extracted)
        except Exception:  # enrichment must never cost us the extraction we already paid for
            logger.exception("enricher raised for lead %s", lead_id)
            enrichment = degraded_outcome()
        result = await _persist_success(lead_id, outcome, enrichment)
    except Exception as exc:
        logger.exception("pipeline failed for lead %s", lead_id)
        await _mark_failed(lead_id, exc)
        return PipelineResult(lead_id, "FAILED", "NEEDS_REVIEW", None, False, None, PIPELINE_FAILED_REASON)

    if result.status == "AUTO_QUALIFIED":
        # Background: /api/ingest must never wait on a customer's slow endpoint. A restart in the
        # middle loses this delivery; the manual Retry button covers it (documented limitation).
        spawn(deps.webhooks.deliver(lead_id, event="lead.auto_qualified", trigger="auto"))
    return result