import asyncio
import logging
import uuid
from collections.abc import Callable, Sequence
from datetime import timedelta

from sqlalchemy import and_, func, or_, select, update

from app.config import get_settings
from app.db import SessionLocal
from app.models import Lead, PipelineEvent
from app.services.batch_runner import run_leads
from app.services.deps import PipelineDeps, build_pipeline_deps

log = logging.getLogger(__name__)


async def recover_stuck_leads(
    deps: PipelineDeps, *, startup: bool, only_ids: Sequence[uuid.UUID] | None = None
) -> int:
    """Re-run leads orphaned by a restart.

    startup=True: every QUEUED lead (nothing of this process is in flight yet).
    startup=False (periodic sweep): QUEUED older than recovery_queued_min_age_s.
    Always: PROCESSING older than recovery_stale_processing_s is reset to QUEUED first.
    Ages use the DB clock. Safe next to live work: the pipeline's atomic claim means a lead
    is never processed twice. `only_ids` scopes a pass (tests share the dev database)."""
    cfg = get_settings()
    stale_processing = and_(
        Lead.pipeline_state == "PROCESSING",
        Lead.updated_at < func.now() - timedelta(seconds=cfg.recovery_stale_processing_s),
    )
    queued = Lead.pipeline_state == "QUEUED"
    if not startup:
        queued = and_(
            queued, Lead.updated_at < func.now() - timedelta(seconds=cfg.recovery_queued_min_age_s)
        )
    age = func.extract("epoch", func.now() - Lead.updated_at).label("age_s")
    stmt = (
        select(Lead.id, Lead.pipeline_state, Lead.updated_at, age)
        .where(or_(stale_processing, queued))
        .order_by(Lead.created_at)
    )
    if only_ids is not None:
        stmt = stmt.where(Lead.id.in_(list(only_ids)))

    ids: list[uuid.UUID] = []
    async with SessionLocal() as session:
        for row in (await session.execute(stmt)).all():
            if row.pipeline_state == "PROCESSING":
                reset = await session.execute(  # compare-and-set: skip if it moved meanwhile
                    update(Lead)
                    .where(
                        Lead.id == row.id,
                        Lead.pipeline_state == "PROCESSING",
                        Lead.updated_at == row.updated_at,
                    )
                    .values(pipeline_state="QUEUED")
                )
                if reset.rowcount == 0:
                    continue
            session.add(
                PipelineEvent(
                    lead_id=row.id, stage="RECOVERY", ok=True,
                    detail={
                        "reason": "startup" if startup else "sweep",
                        "previous_state": row.pipeline_state,
                        "age_s": int(row.age_s),
                    },
                )
            )
            ids.append(row.id)
        await session.commit()
    if ids:
        await run_leads(ids, deps=deps)
    return len(ids)


async def recovery_loop(deps_factory: Callable[[], PipelineDeps] = build_pipeline_deps) -> None:
    cfg = get_settings()
    startup = True
    while True:
        try:
            count = await recover_stuck_leads(deps_factory(), startup=startup)
            if count:
                log.info("recovery picked up %d lead(s)", count)
        except Exception:  # e.g. Neon waking up; the next pass retries
            log.exception("recovery pass failed")
        startup = False
        if cfg.recovery_interval_s <= 0:
            return
        await asyncio.sleep(cfg.recovery_interval_s)