import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Lead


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