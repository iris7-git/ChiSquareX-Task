import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest_asyncio
from sqlalchemy import delete

from app.db import SessionLocal
from app.dedup import dedup_hash
from app.enrichment.schema import EnrichmentResult
from app.enrichment.service import get_enricher
from app.enrichment.testing import ScriptedEnricher
from app.extraction.provider import get_llm_provider
from app.extraction.testing import ScriptedProvider, valid_json
from app.main import app
from app.models import Lead

PREFIX = "Stage5 test lead"
FUTURE = datetime(2099, 1, 1, tzinfo=UTC)


@pytest_asyncio.fixture(autouse=True)
async def _cleanup():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(Lead).where(Lead.raw_text.like(f"{PREFIX}%")))
        await s.commit()


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def seed(status, *, created_at, pipeline_state="DONE") -> uuid.UUID:
    raw = f"{PREFIX} {uuid.uuid4()}"
    async with SessionLocal() as s:
        lead = Lead(
            source="email", raw_text=raw, dedup_hash=dedup_hash(raw), pipeline_state=pipeline_state,
            status=status, created_at=created_at,
            extracted={"intent": "SALES", "urgency": "LOW", "email": None, "contact_name": "Seed",
                       "company_name": None, "summary": "seeded"} if status else None,
            confidence_score=0.9 if status else None, routing_reason="seeded" if status else None,
        )
        s.add(lead)
        await s.commit()
        return lead.id


async def test_status_filter_returns_only_that_status():
    await seed("NEEDS_REVIEW", created_at=FUTURE)
    await seed("AUTO_QUALIFIED", created_at=FUTURE)
    async with _client() as c:
        r = await c.get("/api/leads", params={"status": "NEEDS_REVIEW", "limit": 100})
    items = r.json()["items"]
    assert r.status_code == 200 and items
    assert {i["status"] for i in items} == {"NEEDS_REVIEW"}


async def test_in_flight_rows_appear_only_under_all():
    qid = await seed(None, created_at=FUTURE + timedelta(days=10), pipeline_state="QUEUED")
    async with _client() as c:
        all_items = (await c.get("/api/leads", params={"status": "ALL", "limit": 5})).json()["items"]
        review = (await c.get("/api/leads", params={"status": "NEEDS_REVIEW", "limit": 100})).json()["items"]
    assert all_items[0]["id"] == str(qid) and all_items[0]["status"] is None
    assert all_items[0]["pipeline_state"] == "QUEUED"
    assert str(qid) not in {i["id"] for i in review}


async def test_counts_cover_every_tab_and_all_includes_in_flight():
    async with _client() as c:
        before = (await c.get("/api/leads")).json()["counts"]
        for st in ("AUTO_QUALIFIED", "AUTO_QUALIFIED", "NEEDS_REVIEW"):
            await seed(st, created_at=FUTURE)
        await seed(None, created_at=FUTURE, pipeline_state="PROCESSING")
        after = (await c.get("/api/leads")).json()["counts"]
    delta = {k: after[k] - before[k] for k in after}
    assert delta == {"ALL": 4, "AUTO_QUALIFIED": 2, "NEEDS_REVIEW": 1, "APPROVED": 0, "REJECTED": 0}


async def test_keyset_paging_has_no_duplicates_or_gaps():
    ids = [await seed("NEEDS_REVIEW", created_at=FUTURE + timedelta(seconds=i)) for i in range(5)]
    expected = [str(i) for i in reversed(ids)]  # newest first
    got, cursor = [], None
    async with _client() as c:
        for _ in range(3):
            params = {"limit": 2, **({"cursor": cursor} if cursor else {})}
            body = (await c.get("/api/leads", params=params)).json()
            got += [i["id"] for i in body["items"]]
            cursor = body["next_cursor"]
            # Fix: Only require a cursor if we haven't retrieved all expected items yet
            if len(got) < len(expected):
                assert cursor is not None
            else:
                assert cursor is None
    assert got[:5] == expected and len(set(got)) == len(got)


async def test_paging_is_stable_across_identical_timestamps():
    ts = FUTURE + timedelta(days=1)
    ids = [await seed("NEEDS_REVIEW", created_at=ts) for _ in range(3)]
    got, cursor = [], None
    async with _client() as c:
        for _ in range(3):
            params = {"limit": 1, **({"cursor": cursor} if cursor else {})}
            body = (await c.get("/api/leads", params=params)).json()
            got += [i["id"] for i in body["items"]]
            cursor = body["next_cursor"]
    assert got == [str(i) for i in sorted(ids, reverse=True)]  # tie-break is id DESC


async def test_bad_query_params_use_the_400_error_shape():
    async with _client() as c:
        for params in ({"status": "BOGUS"}, {"limit": 0}, {"limit": 101}, {"cursor": "not-a-cursor"}):
            r = await c.get("/api/leads", params=params)
            assert r.status_code == 400, params
            assert r.json()["error"] == "invalid_request" and r.json()["details"]


async def test_detail_404_and_malformed_id():
    async with _client() as c:
        missing = await c.get(f"/api/leads/{uuid.uuid4()}")
        bad = await c.get("/api/leads/not-a-uuid")
    assert missing.status_code == 404 and missing.json()["error"] == "not_found"
    assert bad.status_code == 400 and bad.json()["error"] == "invalid_request"


async def test_in_flight_detail_has_no_events_yet():
    lid = await seed(None, created_at=FUTURE, pipeline_state="QUEUED")
    async with _client() as c:
        d = (await c.get(f"/api/leads/{lid}")).json()
    assert d["status"] is None and d["events"] == [] and d["raw_text"].startswith(PREFIX)


async def test_ui_submit_then_detail_shows_ordered_trace_with_ui_channel():
    app.dependency_overrides[get_llm_provider] = lambda: ScriptedProvider(
        [valid_json(email="neha@freightpulse.com")]
    )
    app.dependency_overrides[get_enricher] = lambda: ScriptedEnricher(EnrichmentResult(domain_valid=True))
    text = f"{PREFIX} {uuid.uuid4()} neha@freightpulse.com"
    async with _client() as c:
        post = await c.post("/api/leads", json={"source": "form", "raw_text": text})
        lead_id = post.json()["lead_id"]
        detail = (await c.get(f"/api/leads/{lead_id}")).json()
        listing = (await c.get("/api/leads", params={"limit": 100})).json()["items"]
    assert post.status_code == 201 and post.json()["status"] == "AUTO_QUALIFIED"
    assert detail["raw_text"] == text and detail["status"] == "AUTO_QUALIFIED"
    assert [e["stage"] for e in detail["events"]] == [
        "INGESTED", "LLM_ATTEMPT", "VALIDATION", "EXTRACTION", "ENRICHMENT", "ROUTING",
    ]
    assert detail["events"][0]["detail"]["channel"] == "ui"
    row = next(i for i in listing if i["id"] == lead_id)
    assert row["email"] == "neha@freightpulse.com" and row["intent"] == "SALES"


async def test_ui_submit_validation_matches_ingest():
    async with _client() as c:
        r = await c.post("/api/leads", json={"raw_text": "   "})
    assert r.status_code == 400 and r.json()["details"][0]["field"] == "raw_text"