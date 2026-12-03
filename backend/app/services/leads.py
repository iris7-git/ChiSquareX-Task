import base64
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Lead, PipelineEvent, WebhookDelivery
from app.schemas_leads import (
    DeliveryOut,
    LeadDetail,
    LeadList,
    LeadListItem,
    TraceEventOut,
)

StatusFilter = Literal["ALL", "AUTO_QUALIFIED", "NEEDS_REVIEW", "APPROVED", "REJECTED"]
COUNT_KEYS = ("ALL", "AUTO_QUALIFIED", "NEEDS_REVIEW", "APPROVED", "REJECTED")


class InvalidCursor(ValueError):
    pass


def encode_cursor(created_at: datetime, lead_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{lead_id}".encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        ts_s, id_s = raw.split("|")
        ts = datetime.fromisoformat(ts_s)
        if ts.tzinfo is None:
            raise ValueError("naive timestamp")
        return ts, uuid.UUID(id_s)
    except ValueError as exc:  # also covers binascii.Error and UnicodeDecodeError
        raise InvalidCursor("invalid cursor") from exc


@dataclass(frozen=True)
class LeadSnapshot:
    pipeline_state: str
    status: str | None
    extracted: dict[str, Any] | None
    enrichment: dict[str, Any] | None
    routing_reason: str | None


async def get_snapshot(session: AsyncSession, lead_id: uuid.UUID) -> LeadSnapshot | None:
    row = (
        await session.execute(
            select(
                Lead.pipeline_state, Lead.status, Lead.extracted, Lead.enrichment, Lead.routing_reason
            ).where(Lead.id == lead_id)
        )
    ).first()
    return LeadSnapshot(*row) if row else None

def filter_by_status(stmt: Select, status: StatusFilter) -> Select:
    """The one definition of what each dashboard tab contains (list and export share it)."""
    return stmt if status == "ALL" else stmt.where(Lead.status == status)

async def list_leads(
    session: AsyncSession, *, status: StatusFilter, limit: int, cursor: str | None
) -> LeadList:
    """Keyset pagination over (created_at DESC, id DESC): stable while new leads arrive,
    no OFFSET scans. Rows still in flight (status NULL) only appear under ALL."""
    stmt = (
        select(
            Lead.id, Lead.created_at, Lead.source, Lead.status, Lead.pipeline_state,
            Lead.extracted, Lead.confidence_score, Lead.routing_reason,
        )
        .order_by(Lead.created_at.desc(), Lead.id.desc())
        .limit(limit + 1)
    )
    
    stmt = filter_by_status(stmt, status)
    if cursor:
        ts, cid = decode_cursor(cursor)
        stmt = stmt.where(or_(Lead.created_at < ts, and_(Lead.created_at == ts, Lead.id < cid)))

    rows = (await session.execute(stmt)).all()
    page = rows[:limit]
    next_cursor = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None

    items = []
    for r in page:
        ex = r.extracted or {}
        items.append(
            LeadListItem(
                id=str(r.id), created_at=r.created_at, source=r.source, status=r.status,
                pipeline_state=r.pipeline_state, intent=ex.get("intent"), urgency=ex.get("urgency"),
                confidence_score=r.confidence_score, contact_name=ex.get("contact_name"),
                email=ex.get("email"), company_name=ex.get("company_name"),
                summary=ex.get("summary"), routing_reason=r.routing_reason,
            )
        )

    counts = dict.fromkeys(COUNT_KEYS, 0)
    for st, n in (await session.execute(select(Lead.status, func.count()).group_by(Lead.status))).all():
        counts["ALL"] += n
        if st is not None:
            counts[st] = n
    return LeadList(items=items, next_cursor=next_cursor, counts=counts)


async def get_lead_detail(session: AsyncSession, lead_id: uuid.UUID) -> LeadDetail | None:
    lead = await session.get(Lead, lead_id, populate_existing=True)
    if lead is None:
        return None
    events = (
        await session.scalars(
            select(PipelineEvent)
            .where(PipelineEvent.lead_id == lead_id)
            .order_by(PipelineEvent.created_at, PipelineEvent.id)
        )
    ).all()
    deliveries = (
        await session.scalars(
            select(WebhookDelivery)
            .where(WebhookDelivery.lead_id == lead_id)
            .order_by(WebhookDelivery.created_at, WebhookDelivery.id)
        )
    ).all()
    return LeadDetail(
        id=str(lead.id), created_at=lead.created_at, updated_at=lead.updated_at, source=lead.source,
        external_id=lead.external_id, raw_text=lead.raw_text, status=lead.status,
        pipeline_state=lead.pipeline_state, extracted=lead.extracted, enrichment=lead.enrichment,
        confidence_score=lead.confidence_score, routing_reason=lead.routing_reason,
        reviewed_by=lead.reviewed_by, reviewed_at=lead.reviewed_at, review_note=lead.review_note,
        deliveries=[
            DeliveryOut(
                id=d.id, delivery_id=str(d.delivery_id), event=d.event, trigger=d.trigger,
                attempt=d.attempt, url_display=d.url_display, status=d.status,
                status_code=d.status_code, error_code=d.error_code,
                response_snippet=d.response_snippet, duration_ms=d.duration_ms, created_at=d.created_at,
            )
            for d in deliveries
        ],
        events=[
            TraceEventOut(id=e.id, stage=e.stage, ok=e.ok, detail=e.detail, created_at=e.created_at)
            for e in events
        ],
    )