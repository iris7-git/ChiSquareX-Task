import asyncio
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.background import spawn
from app.enrichment.service import Enricher
from app.extraction.provider import LLMProvider
from app.schemas import IngestAccepted
from app.services.ingest import ingest_lead
from app.services.leads import get_snapshot
from app.services.pipeline import process_lead


@dataclass(frozen=True)
class SubmitResult:
    body: IngestAccepted
    status_code: int


async def submit_lead(
    session: AsyncSession,
    *,
    provider: LLMProvider,
    enricher: Enricher,
    source: str,
    raw_text: str,
    external_id: str | None,
    channel: str,
) -> SubmitResult:
    result = await ingest_lead(
        session, source=source, raw_text=raw_text, external_id=external_id, channel=channel
    )

    if result.duplicate:
        snap = await get_snapshot(session, result.lead_id)
        return SubmitResult(
            IngestAccepted(
                lead_id=str(result.lead_id),
                duplicate=True,
                pipeline_state=snap.pipeline_state if snap else result.pipeline_state,
                status=snap.status if snap else result.status,
                extracted=snap.extracted if snap else None,
                enrichment=snap.enrichment if snap else None,
                routing_reason=snap.routing_reason if snap else None,
                message="Duplicate of an existing lead; no new processing triggered.",
            ),
            200,
        )

    # Own task + shield: a client disconnect cancels this request, not the pipeline's DB writes.
    outcome = await asyncio.shield(
        spawn(process_lead(result.lead_id, provider=provider, enricher=enricher))
    )
    if outcome is None:  # another worker already claimed it
        return SubmitResult(
            IngestAccepted(
                lead_id=str(result.lead_id), duplicate=False, pipeline_state=result.pipeline_state,
                status=result.status, message="Lead received and queued for processing.",
            ),
            201,
        )
    return SubmitResult(
        IngestAccepted(
            lead_id=str(result.lead_id), duplicate=False, pipeline_state=outcome.pipeline_state,
            status=outcome.status, extracted=outcome.extracted, enrichment=outcome.enrichment,
            routing_reason=outcome.routing_reason,
            message=(
                "Lead processed."
                if outcome.pipeline_state == "DONE"
                else "Processing failed internally; the lead was kept and flagged for review."
            ),
        ),
        201,
    )