import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import update

from app.config import get_settings
from app.db import SessionLocal
from app.extraction.chain import ExtractionChain, ExtractionOutcome
from app.extraction.provider import LLMProvider
from app.models import Lead, PipelineEvent

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineResult:
    lead_id: uuid.UUID
    pipeline_state: str
    status: str | None
    extracted: dict[str, Any] | None
    used_safe_default: bool


async def _claim(lead_id: uuid.UUID) -> str | None:
    """QUEUED -> PROCESSING atomically. Returns raw_text if we won the claim, else None.
    Idempotent: a second caller (retry, startup re-queue) gets None and does nothing."""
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


async def _persist_success(lead_id: uuid.UUID, outcome: ExtractionOutcome) -> PipelineResult:
    data = outcome.extracted.model_dump(mode="json")
    async with SessionLocal() as s:
        s.add_all(
            PipelineEvent(lead_id=lead_id, stage=e.stage, ok=e.ok, detail=e.detail)
            for e in outcome.events
        )
        await s.execute(
            update(Lead)
            .where(Lead.id == lead_id)
            .values(
                extracted=data,
                confidence_score=outcome.extracted.confidence_score,
                pipeline_state="DONE",
            )
        )
        await s.commit()
    return PipelineResult(lead_id, "DONE", None, data, outcome.used_safe_default)


async def _mark_failed(lead_id: uuid.UUID, exc: Exception) -> None:
    try:
        async with SessionLocal() as s:
            s.add(
                PipelineEvent(
                    lead_id=lead_id,
                    stage="PIPELINE_ERROR",
                    ok=False,
                    detail={"error_type": type(exc).__name__},
                )
            )
            await s.execute(update(Lead).where(Lead.id == lead_id).values(pipeline_state="FAILED"))
            await s.commit()
    except Exception:
        logger.exception("could not mark lead %s as FAILED", lead_id)


async def process_lead(lead_id: uuid.UUID, *, provider: LLMProvider) -> PipelineResult | None:
    """The one pipeline function every channel calls. Stage 2: extraction only.
    Later stages append enrichment, routing and delivery here.

    No DB connection is held while waiting on the LLM. Never raises for operational errors."""
    raw_text = await _claim(lead_id)
    if raw_text is None:
        return None

    s = get_settings()
    try:
        chain = ExtractionChain(
            provider,
            primary_model=s.gemini_primary_model,
            fallback_model=s.gemini_fallback_model,
            call_timeout_s=s.gemini_call_timeout_s,
            total_budget_s=s.gemini_total_budget_s,
        )
        outcome = await chain.run(raw_text)
        return await _persist_success(lead_id, outcome)
    except Exception as exc:
        logger.exception("pipeline failed for lead %s", lead_id)
        await _mark_failed(lead_id, exc)
        return PipelineResult(lead_id, "FAILED", None, None, False)