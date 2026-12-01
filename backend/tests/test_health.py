import httpx
import pytest

from app.db import get_session
from app.main import app


class _BrokenSession:
    async def execute(self, *_args, **_kwargs):
        raise ConnectionError("db down")


async def _broken_session():
    yield _BrokenSession()


async def test_health_ok_with_real_db():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["db"] == "ok"


async def test_health_reports_degraded_when_db_fails():
    app.dependency_overrides[get_session] = _broken_session
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.get("/api/health")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503
    assert r.json() == {"status": "degraded", "db": "error", "version": "0.1.0"}