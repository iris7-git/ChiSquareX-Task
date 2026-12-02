import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.enrichment.service import Enricher, get_enricher
from app.errors import ApiError
from app.extraction.provider import LLMProvider, get_llm_provider
from app.schemas import IngestAccepted, IngestRequest
from app.schemas_leads import LeadDetail, LeadList
from app.services.leads import InvalidCursor, StatusFilter, get_lead_detail, list_leads
from app.services.submit import submit_lead

router = APIRouter(prefix="/api")


@router.get("/leads", response_model=LeadList)
async def list_leads_endpoint(
    session: Annotated[AsyncSession, Depends(get_session)],
    status: StatusFilter = "ALL",
    limit: int = Query(25, ge=1, le=100),
    cursor: str | None = None,
):
    try:
        return await list_leads(session, status=status, limit=limit, cursor=cursor)
    except InvalidCursor:
        raise ApiError(
            400, "invalid_request", "Request validation failed",
            [{"field": "cursor", "message": "Invalid cursor"}],
        ) from None


@router.get("/leads/{lead_id}", response_model=LeadDetail)
async def get_lead_endpoint(lead_id: uuid.UUID, session: Annotated[AsyncSession, Depends(get_session)]):
    detail = await get_lead_detail(session, lead_id)
    if detail is None:
        raise ApiError(404, "not_found", "Lead not found")
    return detail


@router.post("/leads", response_model=IngestAccepted)
async def submit_from_ui(
    payload: IngestRequest,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
    provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    enricher: Annotated[Enricher, Depends(get_enricher)],

):
    """UI form submit. Same validation and pipeline as /api/ingest; the trace says channel=ui."""
    result = await submit_lead(
        session, provider=provider, enricher=enricher, source=payload.source,
        raw_text=payload.raw_text, external_id=payload.external_id, channel="ui",
    )
    response.status_code = result.status_code
    return result.body