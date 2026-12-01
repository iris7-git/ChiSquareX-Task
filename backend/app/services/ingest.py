import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.dedup import dedup_hash
from app.models import Lead, PipelineEvent


@dataclass(frozen=True)
class IngestResult:
    lead_id: uuid.UUID
    pipeline_state: str
    status: str | None
    duplicate: bool


async def ingest_lead(
    session: AsyncSession,
    *,
    source: str,
    raw_text: str,
    external_id: str | None = None,
    batch_id: uuid.UUID | None = None,
    channel: str = "api",
) -> IngestResult:
    """Single entry point for every channel (webhook, UI form, CSV row).

    Race-safe: the unique constraint on dedup_hash arbitrates concurrent identical
    submissions, so exactly one caller creates the row and the rest get it back.
    """
    h = dedup_hash(raw_text)

    insert_stmt = (
        pg_insert(Lead)
        .values(
            source=source,
            raw_text=raw_text,
            external_id=external_id,
            dedup_hash=h,
            pipeline_state="QUEUED",
            batch_id=batch_id,
        )
        .on_conflict_do_nothing(index_elements=["dedup_hash"])
        .returning(Lead.id, Lead.pipeline_state, Lead.status)
    )
    created = (await session.execute(insert_stmt)).first()

    if created is not None:
        session.add(
            PipelineEvent(
                lead_id=created.id,
                stage="INGESTED",
                ok=True,
                detail={
                    "channel": channel,
                    "source": source,
                    "external_id": external_id,
                    "raw_text_chars": len(raw_text),
                },
            )
        )
        await session.commit()
        return IngestResult(created.id, created.pipeline_state, created.status, duplicate=False)

    existing = (
        await session.execute(
            select(Lead.id, Lead.pipeline_state, Lead.status).where(Lead.dedup_hash == h)
        )
    ).one()
    session.add(
        PipelineEvent(
            lead_id=existing.id,
            stage="DUPLICATE",
            ok=True,
            detail={"channel": channel, "source": source, "external_id": external_id},
        )
    )
    await session.commit()
    return IngestResult(existing.id, existing.pipeline_state, existing.status, duplicate=True)