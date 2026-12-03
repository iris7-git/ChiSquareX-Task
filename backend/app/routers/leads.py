import asyncio
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.background import spawn
from app.db import get_session
from app.errors import ApiError
from app.schemas import IngestAccepted, IngestRequest
from app.schemas_leads import LeadDetail, LeadList
from app.schemas_review import LeadEdit, RerunRequest, ReviewDecision
from app.services.deps import PipelineDeps, get_pipeline_deps
from app.services.export import export_leads
from app.services.leads import InvalidCursor, StatusFilter, get_lead_detail, list_leads
from app.services.pipeline import process_lead
from app.services.review import decide_lead, edit_lead, request_rerun, webhook_event_for
from app.services.submit import submit_lead

router = APIRouter(prefix="/api")

Session = Annotated[AsyncSession, Depends(get_session)]
Deps = Annotated[PipelineDeps, Depends(get_pipeline_deps)]


async def _detail(session: AsyncSession, lead_id: uuid.UUID) -> LeadDetail:
    detail = await get_lead_detail(session, lead_id)
    if detail is None:
        raise ApiError(404, "not_found", "Lead not found")
    return detail


@router.get("/leads", response_model=LeadList)
async def list_leads_endpoint(
    session: Session,
    status: StatusFilter = "ALL",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: str | None = None,
):
    try:
        return await list_leads(session, status=status, limit=limit, cursor=cursor)
    except InvalidCursor:
        raise ApiError(
            400, "invalid_request", "Request validation failed",
            [{"field": "cursor", "message": "Invalid cursor"}],
        ) from None

@router.get("/leads/export.csv", response_class=Response)
async def export_leads_endpoint(session: Session, status: StatusFilter = "ALL"):
    result = await export_leads(session, status=status)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    filename = f"leads-{status.lower().replace('_', '-')}-{stamp}.csv"
    return Response(
        content=result.content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Rows": str(result.row_count),
            "X-Export-Truncated": str(result.truncated).lower(),
            "Cache-Control": "no-store",
        },
    )

@router.get("/leads/{lead_id}", response_model=LeadDetail)
async def get_lead_endpoint(lead_id: uuid.UUID, session: Session):
    return await _detail(session, lead_id)


@router.post("/leads", response_model=IngestAccepted)
async def submit_from_ui(payload: IngestRequest, response: Response, session: Session, deps: Deps):
    """UI form submit. Same validation and pipeline as /api/ingest; the trace says channel=ui."""
    result = await submit_lead(
        session, deps=deps, source=payload.source,
        raw_text=payload.raw_text, external_id=payload.external_id, channel="ui",
    )
    response.status_code = result.status_code
    return result.body


@router.patch("/leads/{lead_id}", response_model=LeadDetail)
async def edit_lead_endpoint(lead_id: uuid.UUID, payload: LeadEdit, session: Session, deps: Deps):
    await edit_lead(session, deps.enricher, lead_id, payload)
    return await _detail(session, lead_id)


@router.post("/leads/{lead_id}/approve", response_model=LeadDetail)
async def approve_endpoint(lead_id: uuid.UUID, payload: ReviewDecision, session: Session, deps: Deps):
    await decide_lead(session, lead_id, decision="APPROVED", reviewer=payload.reviewer, note=payload.note)
    # Inline so the reviewer sees the real delivery result; shielded so a dropped connection
    # cannot interrupt the attempt log.
    await asyncio.shield(
        spawn(deps.webhooks.deliver(lead_id, event="lead.approved", trigger="approve"))
    )
    return await _detail(session, lead_id)


@router.post("/leads/{lead_id}/reject", response_model=LeadDetail)
async def reject_endpoint(lead_id: uuid.UUID, payload: ReviewDecision, session: Session):
    await decide_lead(session, lead_id, decision="REJECTED", reviewer=payload.reviewer, note=payload.note)
    return await _detail(session, lead_id)


@router.post("/leads/{lead_id}/webhook/retry", response_model=LeadDetail)
async def retry_webhook_endpoint(lead_id: uuid.UUID, session: Session, deps: Deps):
    event = await webhook_event_for(session, lead_id)
    await asyncio.shield(spawn(deps.webhooks.deliver(lead_id, event=event, trigger="manual_retry")))
    return await _detail(session, lead_id)


@router.post("/leads/{lead_id}/rerun", response_model=LeadDetail)
async def rerun_endpoint(lead_id: uuid.UUID, payload: RerunRequest, session: Session, deps: Deps):
    await request_rerun(session, lead_id, payload.reviewer)
    await asyncio.shield(spawn(process_lead(lead_id, deps=deps)))
    return await _detail(session, lead_id)