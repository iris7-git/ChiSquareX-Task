from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas import IngestAccepted, IngestRequest
from app.services.ingest import ingest_lead

router = APIRouter(prefix="/api")


@router.post("/ingest", response_model=IngestAccepted)
async def ingest(
    payload: IngestRequest,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    result = await ingest_lead(
        session,
        source=payload.source,
        raw_text=payload.raw_text,
        external_id=payload.external_id,
        channel="api",
    )
    response.status_code = 200 if result.duplicate else 201
    return IngestAccepted(
        lead_id=str(result.lead_id),
        duplicate=result.duplicate,
        pipeline_state=result.pipeline_state,
        status=result.status,
        message=(
            "Duplicate of an existing lead; no new processing triggered."
            if result.duplicate
            else "Lead received and queued for processing."
        ),
    )