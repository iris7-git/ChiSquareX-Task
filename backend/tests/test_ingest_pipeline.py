import uuid

import httpx
import pytest_asyncio
from sqlalchemy import delete

from app.db import SessionLocal
from app.enrichment.schema import EnrichmentResult
from app.enrichment.service import get_enricher
from app.enrichment.testing import ScriptedEnricher
from app.extraction.provider import get_llm_provider
from app.extraction.testing import ScriptedProvider, valid_json
from app.main import app
from app.models import Lead

PREFIX = "Stage2 test lead"
SPEC_TOP = {"lead_id", "status", "extracted", "enrichment", "routing_reason"}
SPEC_EXTRACTED = {
    "contact_name", "email", "company_name", "company_domain", "intent", "urgency",
    "budget", "summary", "confidence_score", "missing_fields",
}
SPEC_ENRICHMENT = {
    "domain_valid", "is_free_email", "website_live", "website_status_code",
    "website_title", "enrichment_errors",
}


@pytest_asyncio.fixture(autouse=True)
async def _cleanup():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(Lead).where(Lead.raw_text.like(f"{PREFIX}%")))
        await s.commit()


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _use(provider, enricher=None):
    app.dependency_overrides[get_llm_provider] = lambda: provider
    if enricher is not None:
        app.dependency_overrides[get_enricher] = lambda: enricher


def _text(extra=""):
    return f"{PREFIX} {uuid.uuid4()} {extra}".strip()


async def test_response_matches_the_spec_body_for_an_auto_qualified_lead():
    _use(
        ScriptedProvider([valid_json(email="neha@freightpulse.com")]),
        ScriptedEnricher(EnrichmentResult(domain_valid=True, website_live=True,
                                          website_status_code=200, website_title="FreightPulse")),
    )
    async with _client() as c:
        r = await c.post("/api/ingest", json={"raw_text": _text("mail neha@freightpulse.com")})
    body = r.json()
    assert r.status_code == 201 and SPEC_TOP <= set(body)
    assert set(body["extracted"]) == SPEC_EXTRACTED
    assert set(body["enrichment"]) == SPEC_ENRICHMENT
    assert body["status"] == "AUTO_QUALIFIED" and body["routing_reason"].startswith("Auto-qualified")
    assert body["pipeline_state"] == "DONE"


async def test_spam_is_rejected():
    _use(ScriptedProvider([valid_json(intent="SPAM", confidence_score=0.95)]))
    async with _client() as c:
        r = await c.post("/api/ingest", json={"raw_text": _text()})
    assert r.json()["status"] == "REJECTED" and "spam" in r.json()["routing_reason"].lower()


async def test_free_email_inquiry_needs_review():
    _use(
        ScriptedProvider([valid_json(email="doc.rahul99@gmail.com", company_name=None)]),
        ScriptedEnricher(EnrichmentResult(domain_valid=True, is_free_email=True)),
    )
    async with _client() as c:
        r = await c.post("/api/ingest", json={"raw_text": _text("reach me at doc.rahul99@gmail.com")})
    body = r.json()
    assert body["status"] == "NEEDS_REVIEW" and "free email" in body["routing_reason"].lower()


async def test_duplicate_returns_the_original_leads_full_result_and_skips_the_llm():
    prov = ScriptedProvider([valid_json(email="neha@freightpulse.com"), valid_json()])
    _use(prov, ScriptedEnricher(EnrichmentResult(domain_valid=True)))
    text = _text("neha@freightpulse.com")
    async with _client() as c:
        first = await c.post("/api/ingest", json={"raw_text": text})
        second = await c.post("/api/ingest", json={"raw_text": text.upper()})
    a, b = first.json(), second.json()
    assert (first.status_code, second.status_code) == (201, 200) and b["duplicate"] is True
    for key in ("lead_id", "status", "extracted", "enrichment", "routing_reason"):
        assert a[key] == b[key]
    assert len(prov.calls) == 1


async def test_invalid_payload_never_reaches_the_llm():
    prov = ScriptedProvider([valid_json()])
    _use(prov)
    async with _client() as c:
        r = await c.post("/api/ingest", json={"raw_text": "   "})
    assert r.status_code == 400 and prov.calls == []


async def test_llm_outage_returns_201_and_needs_review_not_rejected():
    _use(ScriptedProvider([]))  # every call raises ProviderError(SERVER)
    async with _client() as c:
        r = await c.post("/api/ingest", json={"raw_text": _text()})
    body = r.json()
    assert r.status_code == 201 and body["pipeline_state"] == "DONE"
    assert body["status"] == "NEEDS_REVIEW" and "unavailable" in body["routing_reason"]
    assert body["extracted"]["confidence_score"] == 0.0