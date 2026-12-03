from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas import IngestAccepted, IngestRequest
from app.services.deps import PipelineDeps, get_pipeline_deps
from app.services.submit import submit_lead

router = APIRouter(prefix="/api")


@router.post("/ingest", response_model=IngestAccepted)
async def ingest(
    payload: IngestRequest,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
    deps: Annotated[PipelineDeps, Depends(get_pipeline_deps)],
):
    result = await submit_lead(
        session, deps=deps, source=payload.source,
        raw_text=payload.raw_text, external_id=payload.external_id, channel="api",
    )
    response.status_code = result.status_code
    return result.body