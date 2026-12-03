import httpx
import pytest
import pytest_asyncio

from app.db import SessionLocal
from app.enrichment.ssrf import FetchError, UnsafeTargetError, validate_url
from app.main import app
from app.routers.settings import get_preflight
from app.services.settings import load_webhook_url, save_webhook_url
from app.webhooks.service import WebhookService, get_webhook_service
from app.webhooks.testing import ScriptedSender, fail_outcome, static_url


@pytest_asyncio.fixture(autouse=True)
async def _restore_webhook_url():
    """Settings is one shared row in the shared Neon DB: put the original value back."""
    original = await load_webhook_url()
    yield
    async with SessionLocal() as s:
        await save_webhook_url(s, original)
        await s.commit()
    app.dependency_overrides.pop(get_preflight, None)


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def offline_preflight():
    async def fake(url):  # real URL policy, no DNS
        return validate_url(url)

    app.dependency_overrides[get_preflight] = lambda: fake


async def test_save_trims_and_round_trips():
    offline_preflight()
    async with _client() as c:
        put = await c.put("/api/settings", json={"webhook_url": "  https://hooks.example.test/x  "})
        got = await c.get("/api/settings")
    assert put.status_code == 200 and put.json() == {"webhook_url": "https://hooks.example.test/x", "warning": None}
    assert got.json()["webhook_url"] == "https://hooks.example.test/x"


@pytest.mark.parametrize("value", [None, "", "   "])
async def test_blank_clears_the_url(value):
    offline_preflight()
    async with _client() as c:
        await c.put("/api/settings", json={"webhook_url": "https://hooks.example.test/x"})
        r = await c.put("/api/settings", json={"webhook_url": value})
        got = await c.get("/api/settings")
    assert r.status_code == 200 and got.json()["webhook_url"] is None


@pytest.mark.parametrize(
    "url",
    ["ftp://hooks.example.test/x", "http://user:pw@hooks.example.test/x", "http://localhost/hook",
     "http://127.0.0.1/hook", "http://169.254.169.254/latest", "https://hooks.example.test:8443/x",
     "not a url", "https://hooks.example.test/" + "a" * 2100],
)
async def test_unsafe_or_malformed_urls_are_rejected_and_nothing_is_saved(url):
    offline_preflight()
    async with _client() as c:
        await c.put("/api/settings", json={"webhook_url": "https://safe.example.test/x"})
        r = await c.put("/api/settings", json={"webhook_url": url})
        got = await c.get("/api/settings")
    assert r.status_code == 400 and r.json()["details"][0]["field"] == "webhook_url"
    assert got.json()["webhook_url"] == "https://safe.example.test/x"


async def test_non_string_url_is_rejected():
    async with _client() as c:
        r = await c.put("/api/settings", json={"webhook_url": 123})
    assert r.status_code == 400


async def test_host_resolving_to_a_private_address_is_rejected():
    async def private(url):
        validate_url(url)
        raise UnsafeTargetError("resolves_to_non_public_address")

    app.dependency_overrides[get_preflight] = lambda: private
    async with _client() as c:
        r = await c.put("/api/settings", json={"webhook_url": "https://rebind.example.test/x"})
    assert r.status_code == 400 and "non-public" in r.json()["details"][0]["message"]


async def test_unresolvable_host_is_saved_with_a_warning():
    async def unresolvable(url):
        validate_url(url)
        raise FetchError("dns")

    app.dependency_overrides[get_preflight] = lambda: unresolvable
    async with _client() as c:
        r = await c.put("/api/settings", json={"webhook_url": "https://later.example.test/x"})
    assert r.status_code == 200 and r.json()["warning"]
    assert (await load_webhook_url()) == "https://later.example.test/x"


async def test_test_endpoint_requires_a_url():
    async with _client() as c:  # default NullWebhooks.send_test() -> None
        r = await c.post("/api/settings/webhook/test")
    assert r.status_code == 409 and r.json()["error"] == "no_webhook"


async def test_test_endpoint_reports_success_and_failure(hook):
    async with _client() as c:
        ok = await c.post("/api/settings/webhook/test")
        hook.push(fail_outcome(code="WEBHOOK_HTTP_4XX", status=404, transient=False))
        bad = await c.post("/api/settings/webhook/test")
    assert ok.json()["ok"] is True and ok.json()["target"] == "https://hooks.example.test"
    assert bad.status_code == 200 and bad.json()["ok"] is False and bad.json()["error_code"] == "WEBHOOK_HTTP_4XX"
    assert hook.calls[0]["body"]["event"] == "webhook.test"