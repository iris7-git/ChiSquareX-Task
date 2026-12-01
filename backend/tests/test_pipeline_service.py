import uuid

import pytest_asyncio
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.extraction.chain import ExtractionChain
from app.extraction.testing import ScriptedProvider, valid_json
from app.models import Lead, PipelineEvent
from app.services.ingest import ingest_lead
from app.services.pipeline import process_lead

PREFIX = "Stage2 test lead"


@pytest_asyncio.fixture(autouse=True)
async def _cleanup():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(Lead).where(Lead.raw_text.like(f"{PREFIX}%")))
        await s.commit()


async def _new_lead() -> uuid.UUID:
    async with SessionLocal() as s:
        res = await ingest_lead(s, source="email", raw_text=f"{PREFIX} {uuid.uuid4()}", channel="api")
    return res.lead_id


async def _load(lead_id):
    async with SessionLocal() as s:
        lead = await s.get(Lead, lead_id)
        stages = (
            await s.scalars(
                select(PipelineEvent.stage)
                .where(PipelineEvent.lead_id == lead_id)
                .order_by(PipelineEvent.created_at, PipelineEvent.id)
            )
        ).all()
    return lead, list(stages)


async def test_success_persists_extraction_and_ordered_trace():
    lead_id = await _new_lead()
    result = await process_lead(lead_id, provider=ScriptedProvider([valid_json(confidence_score=0.9)]))
    assert result.pipeline_state == "DONE"
    lead, stages = await _load(lead_id)
    assert lead.pipeline_state == "DONE" and lead.status is None
    assert lead.extracted["intent"] == "SALES" and lead.confidence_score == 0.9
    assert stages == ["INGESTED", "LLM_ATTEMPT", "VALIDATION", "EXTRACTION"]


async def test_claim_is_idempotent_second_call_does_nothing():
    lead_id = await _new_lead()
    prov = ScriptedProvider([valid_json(), valid_json()])
    first = await process_lead(lead_id, provider=prov)
    second = await process_lead(lead_id, provider=prov)
    assert first is not None and second is None
    assert len(prov.calls) == 1


async def test_total_llm_failure_persists_safe_default_and_lead_is_kept():
    lead_id = await _new_lead()
    result = await process_lead(lead_id, provider=ScriptedProvider(["bad", "bad", "bad"]))
    assert result.pipeline_state == "DONE" and result.used_safe_default
    lead, stages = await _load(lead_id)
    assert lead.extracted["intent"] == "UNKNOWN" and lead.confidence_score == 0.0
    assert stages[-1] == "EXTRACTION"


async def test_unexpected_crash_marks_failed_without_raising(monkeypatch):
    async def boom(self, raw_text):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(ExtractionChain, "run", boom)
    lead_id = await _new_lead()
    result = await process_lead(lead_id, provider=ScriptedProvider([]))
    assert result.pipeline_state == "FAILED"
    lead, stages = await _load(lead_id)
    assert lead.pipeline_state == "FAILED"
    assert stages == ["INGESTED", "PIPELINE_ERROR"]