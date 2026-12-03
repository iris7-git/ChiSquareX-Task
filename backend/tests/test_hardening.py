import httpx
from fastapi import FastAPI, Request

from app.hardening import BodyLimitMiddleware
from app.ratelimit import SUBMIT, RateLimiter, RateLimitMiddleware, Rule, match_rule


def _app() -> FastAPI:
    app = FastAPI()

    @app.post("/api/ingest")
    async def echo(request: Request):
        return {"size": len(await request.body())}

    return app


def _client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def test_window_slides_and_clients_are_independent():
    now = [0.0]
    limiter, rule = RateLimiter(clock=lambda: now[0]), Rule("t", 2, 10)
    assert [limiter.hit("a", rule) for _ in range(3)] == [0, 0, 10]
    assert limiter.hit("b", rule) == 0
    now[0] = 10.0
    assert limiter.hit("a", rule) == 0


def test_rule_matching():
    assert match_rule("POST", "/api/ingest/") == SUBMIT
    assert match_rule("GET", "/api/leads") is None
    assert match_rule("POST", "/api/leads/abc/rerun").name == "action"


async def test_429_shape_and_spoofed_forwarded_for_is_ignored():
    app = _app()
    app.add_middleware(
        RateLimitMiddleware, limiter=RateLimiter(), enabled=lambda: True,
        client_ip_header="true-client-ip",
    )
    async with _client(app) as c:
        for i in range(SUBMIT.limit):
            r = await c.post("/api/ingest", headers={"X-Forwarded-For": f"1.1.1.{i}"})
            assert r.status_code == 200
        blocked = await c.post("/api/ingest", headers={"X-Forwarded-For": "9.9.9.9"})
        other = await c.post("/api/ingest", headers={"True-Client-IP": "8.8.8.8"})
    assert blocked.status_code == 429 and blocked.json()["error"] == "rate_limited"
    assert int(blocked.headers["retry-after"]) > 0 and other.status_code == 200


async def test_body_limit_covers_declared_and_chunked_bodies():
    app = _app()
    app.add_middleware(BodyLimitMiddleware, json_limit=10, upload_limit=100)

    async def chunks():
        for _ in range(3):
            yield b"12345"

    async with _client(app) as c:
        ok = await c.post("/api/ingest", content=b"1234567890")
        big = await c.post("/api/ingest", content=b"x" * 11)
        streamed = await c.post("/api/ingest", content=chunks())
    assert ok.json() == {"size": 10}
    assert big.status_code == 413 and streamed.status_code == 413