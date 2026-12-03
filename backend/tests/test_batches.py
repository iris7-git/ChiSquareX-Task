import asyncio
import csv
import io
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest_asyncio
from sqlalchemy import delete, select, update

from app.background import drain
from app.config import get_settings
from app.db import SessionLocal
from app.enrichment.testing import ScriptedEnricher
from app.extraction.testing import AlwaysValidProvider
from app.main import app
from app.models import Batch, Lead, PipelineEvent
from app.services import batch_runner
from app.services.deps import PipelineDeps
from app.services.recovery import recover_stuck_leads
from app.webhooks.testing import NullWebhooks

S6 = "Stage6 test lead"  # conftest cleans leads with this prefix
FILE_PREFIX = "s7test"


@pytest_asyncio.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


@pytest_asyncio.fixture(autouse=True)
async def _cleanup_batches():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(Batch).where(Batch.filename.like(f"{FILE_PREFIX}%")))
        await s.commit()


def make_csv(rows, header=("source", "raw_text")) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue().encode()


async def upload(client, data: bytes):
    name = f"{FILE_PREFIX}-{uuid.uuid4().hex[:6]}.csv"
    return await client.post("/api/batches", files={"file": (name, data, "text/csv")})


def deps() -> PipelineDeps:
    return PipelineDeps(AlwaysValidProvider(), ScriptedEnricher(), NullWebhooks())


async def test_mixed_batch_isolates_bad_rows_and_finishes(client):
    tag = uuid.uuid4()
    a, b = f"{S6} {tag} row a", f"{S6} {tag} row b"
    data = make_csv(
        [("email", a), ("dm", b), ("fax", f"{S6} {tag} bad"), ("form", ""), ("email", a)]
    )
    r = await upload(client, data)
    assert r.status_code == 202
    body = r.json()
    c = body["counts"]
    assert body["total"] == 5
    assert (c["accepted"], c["invalid"], c["duplicates"]) == (2, 2, 1)

    await drain(30)
    final = (await client.get(f"/api/batches/{body['id']}")).json()
    assert final["done"] is True and final["counts"]["in_flight"] == 0
    got = {x["row_number"]: (x["outcome"], x["state"]) for x in final["rows"]}
    assert got == {
        1: ("ACCEPTED", "DONE"), 2: ("ACCEPTED", "DONE"), 3: ("INVALID", None),
        4: ("INVALID", None), 5: ("DUPLICATE", "DONE"),
    }


async def test_file_level_rejections(client):
    r = await upload(client, make_csv([("email", "x")], header=("source", "text")))
    assert r.status_code == 400 and r.json()["error"] == "invalid_csv"
    assert "raw_text" in r.json()["details"][0]["message"]
    assert (await upload(client, b"")).status_code == 400
    assert (await upload(client, b"source,raw_text\n")).status_code == 400
    assert (await upload(client, b"a" * 1_000_001)).status_code == 413
    assert (await client.post("/api/batches")).status_code == 400  # no file part


async def test_unknown_batch_is_404(client):
    r = await client.get(f"/api/batches/{uuid.uuid4()}")
    assert r.status_code == 404 and r.json()["error"] == "not_found"


async def test_run_leads_bounds_concurrency_and_isolates_failures(monkeypatch):
    ids = [uuid.uuid4() for _ in range(10)]
    bad = ids[3]
    active = peak = 0
    done: list[uuid.UUID] = []

    async def fake(lead_id, *, deps):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.02)
        active -= 1
        if lead_id == bad:
            raise RuntimeError("boom")
        done.append(lead_id)

    monkeypatch.setattr(batch_runner, "process_lead", fake)
    await batch_runner.run_leads(ids, deps=None)  # type: ignore[arg-type]
    limit = get_settings().pipeline_max_concurrency
    assert len(done) == 9 and bad not in done
    assert peak == min(limit, len(ids))


async def _states(ids):
    async with SessionLocal() as s:
        rows = await s.execute(select(Lead.id, Lead.pipeline_state).where(Lead.id.in_(ids)))
        return dict(rows.all())


async def test_recovery_requeues_stale_and_leaves_fresh_alone(seed_lead):
    queued = await seed_lead(status=None, pipeline_state="QUEUED", with_data=False)
    stale = await seed_lead(status=None, pipeline_state="PROCESSING", with_data=False)
    fresh = await seed_lead(status=None, pipeline_state="PROCESSING", with_data=False)
    async with SessionLocal() as s:  # explicit updated_at overrides the onupdate default
        await s.execute(
            update(Lead).where(Lead.id == stale)
            .values(updated_at=datetime.now(UTC) - timedelta(hours=1))
        )
        await s.commit()

    n = await recover_stuck_leads(deps(), startup=True, only_ids=[queued, stale, fresh])

    assert n == 2
    states = await _states([queued, stale, fresh])
    assert states[queued] == "DONE" and states[stale] == "DONE"
    assert states[fresh] == "PROCESSING"
    async with SessionLocal() as s:
        stages = (
            await s.execute(select(PipelineEvent.stage).where(PipelineEvent.lead_id == stale))
        ).scalars().all()
    assert "RECOVERY" in stages


async def test_sweep_skips_recently_queued(seed_lead):
    lead = await seed_lead(status=None, pipeline_state="QUEUED", with_data=False)
    assert await recover_stuck_leads(deps(), startup=False, only_ids=[lead]) == 0
    assert (await _states([lead]))[lead] == "QUEUED"