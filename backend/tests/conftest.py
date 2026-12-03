import uuid
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy import delete

from app.config import get_settings
from app.db import SessionLocal, engine
from app.dedup import dedup_hash
from app.enrichment.schema import EnrichmentResult
from app.enrichment.service import get_enricher
from app.enrichment.testing import ScriptedEnricher
from app.extraction.provider import get_llm_provider
from app.extraction.schema import ExtractedLead
from app.extraction.testing import AlwaysValidProvider, valid_payload
from app.main import app

# IMPORT Base here to access the global schema registration metadata collection
from app.models import Lead, PipelineEvent
from app.webhooks.service import WebhookService, get_webhook_service
from app.webhooks.testing import NullWebhooks, ScriptedSender, static_url

S6 = "Stage6 test lead"


# @pytest_asyncio.fixture(scope="session", autouse=True)
# async def setup_test_database_schema():
#     """Create all schema tables cleanly prior to executing any tests."""
#     async with engine.begin() as conn:
#         await conn.run_sync(Base.metadata.create_all)
#     yield
#     async with engine.begin() as conn:
#         await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture(autouse=True)
async def _db_lifecycle():
    """Ensure no pooled asyncpg connections leak across per-test event loops."""
    await engine.dispose()
    yield
    async with SessionLocal() as s:
        await s.execute(delete(Lead).where(Lead.raw_text.like(f"{S6}%")))
        await s.commit()
    await engine.dispose()


@pytest.fixture(autouse=True)
def _default_fakes():
    """API/DB tests never spend Gemini quota, touch the network or send webhooks.
    Tests that care override these."""
    app.dependency_overrides[get_llm_provider] = lambda: AlwaysValidProvider()
    app.dependency_overrides[get_enricher] = lambda: ScriptedEnricher()
    app.dependency_overrides[get_webhook_service] = lambda: NullWebhooks()
    yield
    for dep in (get_llm_provider, get_enricher, get_webhook_service):
        app.dependency_overrides.pop(dep, None)


@pytest.fixture
def hook():
    """A REAL WebhookService (DB logging, retries) with a scripted sender and a fixed URL."""
    sender = ScriptedSender()
    svc = WebhookService(sender, url_loader=static_url("https://example.test"), retry_delay_s=0)
    app.dependency_overrides[get_webhook_service] = lambda: svc
    return sender


@pytest.fixture
def seed_lead():
    async def _seed(
        *,
        status: str | None = "NEEDS_REVIEW",
        pipeline_state: str = "DONE",
        with_data: bool = True,
        reviewed_by: str | None = None,
        raw_extra: str = "",
        events: list[tuple[str, bool, dict]] | None = None,
    ) -> uuid.UUID:
        raw = f"{S6} {uuid.uuid4()} {raw_extra}".strip()
        extracted = (
            ExtractedLead.model_validate(
                valid_payload(email="neha@freightpulse.com", company_domain="freightpulse.com")
            ).model_dump(mode="json")
            if with_data else None
        )
        async with SessionLocal() as s:
            lead = Lead(
                source="email", raw_text=raw, dedup_hash=dedup_hash(raw), pipeline_state=pipeline_state,
                status=status, extracted=extracted,
                enrichment=EnrichmentResult(domain_valid=True).model_dump(mode="json") if with_data else None,
                confidence_score=0.9 if with_data else None,
                routing_reason="seeded" if status else None,
                reviewed_by=reviewed_by, reviewed_at=datetime.now(UTC) if reviewed_by else None,
            )
            s.add(lead)
            await s.flush()
            for stage, ok, detail in events or []:
                s.add(PipelineEvent(lead_id=lead.id, stage=stage, ok=ok, detail=detail))
            await s.commit()
            return lead.id

    return _seed

@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", False)
