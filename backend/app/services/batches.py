import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Batch, BatchRow, Lead
from app.schemas_batches import BatchCounts, BatchDetail, BatchRowOut
from app.services.csv_import import ParsedCsv
from app.services.ingest import ingest_lead

log = logging.getLogger(__name__)
LEAD_STATUSES = ("AUTO_QUALIFIED", "NEEDS_REVIEW", "APPROVED", "REJECTED")
IN_FLIGHT = ("QUEUED", "PROCESSING")


async def create_batch(
    session: AsyncSession, *, filename: str, parsed: ParsedCsv
) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """Persist the batch and every row's immediate outcome. Returns (batch_id, new lead ids to
    process). Each row is isolated: a failure becomes an ERROR row, never an aborted upload."""
    batch_id = uuid.uuid4()  # local copy: ORM attributes expire on commit
    session.add(Batch(id=batch_id, filename=filename, total=len(parsed.rows)))
    for row in parsed.rows:
        if row.request is None:
            session.add(
                BatchRow(
                    batch_id=batch_id, row_number=row.row_number, row_status="INVALID",
                    source=row.source, external_id=row.external_id, error=row.error,
                )
            )
    await session.commit()

    to_process: list[uuid.UUID] = []
    for row in parsed.rows:
        req = row.request
        if req is None:
            continue
        try:
            result = await ingest_lead(
                session, source=req.source, raw_text=req.raw_text,
                external_id=req.external_id, batch_id=batch_id, channel="csv",
            )
            session.add(
                BatchRow(
                    batch_id=batch_id, row_number=row.row_number,
                    row_status="DUPLICATE" if result.duplicate else "ACCEPTED",
                    lead_id=result.lead_id, source=req.source, external_id=req.external_id,
                )
            )
            await session.commit()
        except Exception:
            await session.rollback()
            log.exception("could not store CSV row %s of batch %s", row.row_number, batch_id)
            session.add(
                BatchRow(
                    batch_id=batch_id, row_number=row.row_number, row_status="ERROR",
                    source=req.source, external_id=req.external_id,
                    error="Could not be stored (internal error). Re-upload this row.",
                )
            )
            await session.commit()
            continue
        if not result.duplicate:
            to_process.append(result.lead_id)
    return batch_id, to_process


async def get_batch_detail(session: AsyncSession, batch_id: uuid.UUID) -> BatchDetail | None:
    batch = await session.get(Batch, batch_id)
    if batch is None:
        return None
    result = await session.execute(
        select(BatchRow, Lead.pipeline_state, Lead.status)
        .outerjoin(Lead, Lead.id == BatchRow.lead_id)
        .where(BatchRow.batch_id == batch_id)
        .order_by(BatchRow.row_number)
    )
    rows: list[BatchRowOut] = []
    counts = {"accepted": 0, "duplicates": 0, "invalid": 0, "errors": 0, "in_flight": 0, "failed": 0}
    by_status = dict.fromkeys(LEAD_STATUSES, 0)
    for br, state, lead_status in result.all():
        rows.append(
            BatchRowOut(
                row_number=br.row_number, outcome=br.row_status, state=state,
                lead_id=str(br.lead_id) if br.lead_id else None, lead_status=lead_status,
                source=br.source, external_id=br.external_id, error=br.error,
            )
        )
        if br.row_status == "INVALID":
            counts["invalid"] += 1
        elif br.row_status == "ERROR":
            counts["errors"] += 1
        elif br.row_status == "DUPLICATE":
            counts["duplicates"] += 1
        else:
            counts["accepted"] += 1
            if state in IN_FLIGHT:
                counts["in_flight"] += 1
            if state == "FAILED":
                counts["failed"] += 1
            if lead_status in by_status:
                by_status[lead_status] += 1
    return BatchDetail(
        id=str(batch_id), filename=batch.filename, created_at=batch.created_at,
        total=batch.total, counts=BatchCounts(**counts, by_status=by_status),
        done=counts["in_flight"] == 0, rows=rows,
    )