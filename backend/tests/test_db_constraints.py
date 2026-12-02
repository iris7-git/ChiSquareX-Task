import uuid

import pytest
import pytest_asyncio
from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.models import Lead
from app.services.ingest import ingest_lead

PREFIX = "Stage4 test lead"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(Lead).where(Lead.raw_text.like(f"{PREFIX}%")))
        await s.commit()


async def test_database_refuses_done_without_status():
    async with SessionLocal() as s:
        res = await ingest_lead(s, source="api", raw_text=f"{PREFIX} {uuid.uuid4()}")
    async with SessionLocal() as s:
        with pytest.raises(IntegrityError):
            await s.execute(update(Lead).where(Lead.id == res.lead_id).values(pipeline_state="DONE"))
            await s.commit()