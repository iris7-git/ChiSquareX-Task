import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.background import spawn
from app.db import get_session
from app.enrichment.service import Enricher, get_enricher
from app.extraction.provider import LLMProvider, get_llm_provider
from app.schemas import IngestAccepted, IngestRequest
from app.services.ingest import ingest_lead
from app.services.pipeline import process_lead

router = APIRouter(prefix="/api")


@router.post("/ingest", response_model=IngestAccepted)
async def ingest(
    payload: IngestRequest,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
    provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    enricher: Annotated[Enricher, Depends(get_enricher)],
):
    result = await ingest_lead(
        session,
        source=payload.source,
        raw_text=payload.raw_text,
        external_id=payload.external_id,
        channel="api",
    )

    if result.duplicate:
        response.status_code = 200
        return IngestAccepted(
            lead_id=str(result.lead_id),
            duplicate=True,
            pipeline_state=result.pipeline_state,
            status=result.status,
            message="Duplicate of an existing lead; no new processing triggered.",
        )

    response.status_code = 201
    # The pipeline runs as its own task and we await it through shield(): if the client
    # disconnects, this request is cancelled but the pipeline still finishes its DB writes.
    outcome = await asyncio.shield(spawn(process_lead(result.lead_id, provider=provider, enricher=enricher)))

    if outcome is None:  # another worker already claimed it
        return IngestAccepted(
            lead_id=str(result.lead_id),
            duplicate=False,
            pipeline_state=result.pipeline_state,
            status=result.status,
            message="Lead received and queued for processing.",
        )
    return IngestAccepted(
        lead_id=str(result.lead_id),
        duplicate=False,
        pipeline_state=outcome.pipeline_state,
        status=outcome.status,
        extracted=outcome.extracted,
        enrichment=outcome.enrichment,
        message=(
            "Lead extracted. Routing is not implemented yet (status is null)."
            if outcome.pipeline_state == "DONE"
            else "Processing failed; the lead was kept and flagged."
        ),
    )