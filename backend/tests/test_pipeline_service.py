import uuid

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.background import drain
from app.db import SessionLocal
from app.enrichment.schema import EnrichmentResult
from app.enrichment.testing import ScriptedEnricher
from app.extraction.chain import ExtractionChain
from app.extraction.testing import ScriptedProvider, valid_json
from app.models import Lead, PipelineEvent
from app.services.deps import PipelineDeps
from app.services.ingest import ingest_lead
from app.services.pipeline import process_lead
from app.webhooks.testing import NullWebhooks

PREFIX = "Stage2 test lead"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(Lead).where(Lead.raw_text.like(f"{PREFIX}%")))
        await s.commit()


def make_deps(provider, enricher=None, webhooks=None) -> PipelineDeps:
    return PipelineDeps(provider, enricher or ScriptedEnricher(), webhooks or NullWebhooks())


async def _new_lead(extra: str = "") -> uuid.UUID:
    async with SessionLocal() as s:
        res = await ingest_lead(
            s, source="email", raw_text=f"{PREFIX} {uuid.uuid4()} {extra}".strip(), channel="api"
        )
    return res.lead_id


async def _load(lead_id):
    async with SessionLocal() as s:
        lead = await s.get(Lead, lead_id)
        events = (
            await s.scalars(
                select(PipelineEvent)
                .where(PipelineEvent.lead_id == lead_id)
                .order_by(PipelineEvent.created_at, PipelineEvent.id)
            )
        ).all()
    return lead, events


async def test_auto_qualified_lead_is_persisted_with_full_ordered_trace_and_requests_delivery():
    lead_id = await _new_lead("reach me at neha@freightpulse.com")
    hooks = NullWebhooks()
    result = await process_lead(
        lead_id,
        deps=make_deps(
            ScriptedProvider([valid_json(email="neha@freightpulse.com")]),
            ScriptedEnricher(EnrichmentResult(domain_valid=True)),
            hooks,
        ),
    )
    await drain()
    assert (result.pipeline_state, result.status) == ("DONE", "AUTO_QUALIFIED")
    lead, events = await _load(lead_id)
    assert lead.status == "AUTO_QUALIFIED" and lead.routing_reason.startswith("Auto-qualified")
    assert [e.stage for e in events] == [
        "INGESTED", "LLM_ATTEMPT", "VALIDATION", "EXTRACTION", "ENRICHMENT", "ROUTING",
    ]
    assert events[-1].detail["rule"] == "AUTO_EMAIL_VERIFIED"
    assert hooks.calls == [(lead_id, "lead.auto_qualified", "auto")]


async def test_needs_review_lead_does_not_trigger_a_webhook():
    lead_id = await _new_lead()
    hooks = NullWebhooks()
    result = await process_lead(lead_id, deps=make_deps(ScriptedProvider([valid_json()]), webhooks=hooks))
    await drain()
    assert result.status == "NEEDS_REVIEW" and hooks.calls == []
    lead, events = await _load(lead_id)
    assert "No contact email" in lead.routing_reason
    assert events[-1].detail["rule"] == "REVIEW_NO_CONTACT_EMAIL"


async def test_claim_is_idempotent_second_call_does_nothing():
    lead_id = await _new_lead()
    prov = ScriptedProvider([valid_json(), valid_json()])
    deps = make_deps(prov)
    first = await process_lead(lead_id, deps=deps)
    second = await process_lead(lead_id, deps=deps)
    assert first is not None and second is None
    assert len(prov.calls) == 1


async def test_llm_outage_routes_to_review_not_rejected():
    lead_id = await _new_lead()
    result = await process_lead(lead_id, deps=make_deps(ScriptedProvider(["bad", "bad", "bad"])))
    assert result.pipeline_state == "DONE" and result.used_safe_default
    assert result.status == "NEEDS_REVIEW"
    lead, events = await _load(lead_id)
    assert lead.extracted["intent"] == "UNKNOWN" and "unavailable" in lead.routing_reason
    assert events[-1].detail["rule"] == "EXTRACTION_FAILED"


async def test_enricher_crash_degrades_but_still_routes():
    lead_id = await _new_lead()
    result = await process_lead(
        lead_id,
        deps=make_deps(ScriptedProvider([valid_json()]), ScriptedEnricher(raises=RuntimeError("dns exploded"))),
    )
    assert result.pipeline_state == "DONE" and result.status == "NEEDS_REVIEW"
    lead, events = await _load(lead_id)
    assert lead.enrichment["enrichment_errors"] == ["ENRICHMENT_INTERNAL_ERROR"]
    assert events[-1].stage == "ROUTING"


async def test_unexpected_crash_marks_failed_but_still_gets_a_status():
    async def boom(self, raw_text):
        raise RuntimeError("kaboom")

    mp = pytest.MonkeyPatch()
    mp.setattr(ExtractionChain, "run", boom)
    try:
        lead_id = await _new_lead()
        result = await process_lead(lead_id, deps=make_deps(ScriptedProvider([])))
    finally:
        mp.undo()
    assert (result.pipeline_state, result.status) == ("FAILED", "NEEDS_REVIEW")
    lead, events = await _load(lead_id)
    assert lead.pipeline_state == "FAILED" and lead.status == "NEEDS_REVIEW"
    assert [e.stage for e in events] == ["INGESTED", "PIPELINE_ERROR", "ROUTING"]