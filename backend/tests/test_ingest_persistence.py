import asyncio
import uuid

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select

from app.db import SessionLocal
from app.main import app
from app.models import Lead, PipelineEvent

PREFIX = "Stage1 test lead"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup_test_rows():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(Lead).where(Lead.raw_text.like(f"{PREFIX}%")))
        await s.commit()


@pytest.fixture
def text():
    return f"{PREFIX} {uuid.uuid4()} from Acme Logistics, budget $8k"


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_new_lead_is_created_and_queued(text):
    async with _client() as c:
        r = await c.post("/api/ingest", json={"source": "email", "raw_text": text})
    assert r.status_code == 201
    body = r.json()
    uuid.UUID(body["lead_id"])
    assert body["duplicate"] is False
    assert body["pipeline_state"] == "DONE"
    assert body["status"] == "NEEDS_REVIEW"


async def test_duplicate_returns_existing_lead_and_logs_event(text):
    async with _client() as c:
        first = await c.post("/api/ingest", json={"source": "email", "raw_text": text})
        # same content, different case/whitespace/source
        variant = "  " + text.upper().replace(" ", "   ") + "\n"
        second = await c.post("/api/ingest", json={"source": "form", "raw_text": variant})

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["lead_id"] == first.json()["lead_id"]

    lead_id = uuid.UUID(first.json()["lead_id"])
    async with SessionLocal() as s:
        n = await s.scalar(select(func.count()).select_from(Lead).where(Lead.id == lead_id))
        stages = (
            await s.scalars(
                select(PipelineEvent.stage)
                .where(PipelineEvent.lead_id == lead_id)
                .order_by(PipelineEvent.created_at, PipelineEvent.id)
            )
        ).all()
    assert n == 1
    assert stages == ["INGESTED", "LLM_ATTEMPT", "VALIDATION", "EXTRACTION", "ENRICHMENT", "ROUTING", "DUPLICATE"]


async def test_concurrent_identical_submissions_create_exactly_one_lead(text):
    async with _client() as c:
        responses = await asyncio.gather(
            *[c.post("/api/ingest", json={"raw_text": text}) for _ in range(5)]
        )
    codes = sorted(r.status_code for r in responses)
    assert codes == [200, 200, 200, 200, 201]
    assert len({r.json()["lead_id"] for r in responses}) == 1


async def test_nul_bytes_are_stripped_not_a_500(text):
    async with _client() as c:
        r = await c.post("/api/ingest", json={"raw_text": text.replace("Acme", "Ac\x00me")})
    assert r.status_code == 201
    async with SessionLocal() as s:
        stored = await s.scalar(select(Lead.raw_text).where(Lead.id == uuid.UUID(r.json()["lead_id"])))
    assert "\x00" not in stored


async def test_source_defaults_to_api_and_is_case_insensitive(text):
    async with _client() as c:
        r1 = await c.post("/api/ingest", json={"raw_text": text})
        r2 = await c.post("/api/ingest", json={"raw_text": text + " v2", "source": " EMAIL "})
    assert r1.status_code == r2.status_code == 201
    async with SessionLocal() as s:
        sources = {
            row.id: row.source
            for row in (
                await s.execute(
                    select(Lead.id, Lead.source).where(
                        Lead.id.in_([uuid.UUID(r1.json()["lead_id"]), uuid.UUID(r2.json()["lead_id"])])
                    )
                )
            )
        }
    assert sources[uuid.UUID(r1.json()["lead_id"])] == "api"
    assert sources[uuid.UUID(r2.json()["lead_id"])] == "email"