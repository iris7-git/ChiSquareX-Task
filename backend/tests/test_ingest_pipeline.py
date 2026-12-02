import uuid

import httpx
import pytest_asyncio
from sqlalchemy import delete

from app.db import SessionLocal
from app.extraction.provider import get_llm_provider
from app.extraction.testing import ScriptedProvider, valid_json
from app.main import app
from app.models import Lead

PREFIX = "Stage2 test lead"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(Lead).where(Lead.raw_text.like(f"{PREFIX}%")))
        await s.commit()


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _use(provider):
    app.dependency_overrides[get_llm_provider] = lambda: provider


async def test_ingest_returns_extracted_object():
    _use(ScriptedProvider([valid_json(intent="PARTNERSHIP")]))
    async with _client() as c:
        r = await c.post("/api/ingest", json={"raw_text": f"{PREFIX} {uuid.uuid4()}"})
    body = r.json()
    assert r.status_code == 201 and body["pipeline_state"] == "DONE" and body["status"] is None
    assert body["extracted"]["intent"] == "PARTNERSHIP"
    assert "missing_fields" in body["extracted"]
    assert body["enrichment"]["domain_valid"] is False  # ScriptedEnricher default: nothing checked
    assert body["enrichment"]["enrichment_errors"] == []


async def test_duplicate_does_not_call_the_llm_again():
    prov = ScriptedProvider([valid_json(), valid_json()])
    _use(prov)
    text = f"{PREFIX} {uuid.uuid4()}"
    async with _client() as c:
        first = await c.post("/api/ingest", json={"raw_text": text})
        second = await c.post("/api/ingest", json={"raw_text": text})
    assert (first.status_code, second.status_code) == (201, 200)
    assert len(prov.calls) == 1


async def test_invalid_payload_never_reaches_the_llm():
    prov = ScriptedProvider([valid_json()])
    _use(prov)
    async with _client() as c:
        r = await c.post("/api/ingest", json={"raw_text": "   "})
    assert r.status_code == 400 and prov.calls == []


async def test_llm_outage_still_returns_201_with_safe_default():
    _use(ScriptedProvider([]))  # every call raises ProviderError(SERVER)
    async with _client() as c:
        r = await c.post("/api/ingest", json={"raw_text": f"{PREFIX} {uuid.uuid4()}"})
    body = r.json()
    assert r.status_code == 201 and body["pipeline_state"] == "DONE"
    assert body["extracted"]["confidence_score"] == 0.0 and body["extracted"]["intent"] == "UNKNOWN"