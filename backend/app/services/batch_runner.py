import asyncio
import logging
import uuid
from collections.abc import Sequence

from app.config import get_settings
from app.services.deps import PipelineDeps
from app.services.pipeline import process_lead

log = logging.getLogger(__name__)

_sem_state: tuple[asyncio.AbstractEventLoop, asyncio.Semaphore] | None = None


def pipeline_semaphore() -> asyncio.Semaphore:
    """Process-wide cap on batch/recovery pipeline runs. Keyed by event loop so tests, which
    use one loop per test, never reuse a semaphore bound to a dead loop."""
    global _sem_state
    loop = asyncio.get_running_loop()
    if _sem_state is None or _sem_state[0] is not loop:
        _sem_state = (loop, asyncio.Semaphore(get_settings().pipeline_max_concurrency))
    return _sem_state[1]


async def run_leads(lead_ids: Sequence[uuid.UUID], *, deps: PipelineDeps) -> None:
    """Run the pipeline for many leads with bounded concurrency. One failing lead can never
    cancel the others (process_lead already never raises; this is the second wall)."""
    sem = pipeline_semaphore()

    async def one(lead_id: uuid.UUID) -> None:
        async with sem:
            try:
                await process_lead(lead_id, deps=deps)
            except Exception:
                log.exception("pipeline run failed for lead %s", lead_id)

    await asyncio.gather(*(one(i) for i in lead_ids))