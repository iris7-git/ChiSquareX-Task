import asyncio
import json
import socket

import httpx
import pytest

from app.webhooks.sender import HttpSender

URL = "https://hooks.example.test/x"
PUBLIC = "93.184.216.34"


def resolver_for(mapping):
    async def _r(host, port):
        if host not in mapping:
            raise socket.gaierror("unknown")
        return mapping[host]

    return _r


def make(handler, mapping=None):
    return HttpSender(
        resolver=resolver_for(mapping if mapping is not None else {"hooks.example.test": [PUBLIC]}),
        transport=httpx.MockTransport(handler),
    )


async def send(sender, url=URL, timeout=2.0):
    return await sender.send(url, {"hello": "wörld"}, {"X-Lead-Event": "lead.approved"}, timeout)


async def test_posts_json_with_custom_headers_and_reports_success():
    seen = {}

    def handler(req):
        seen.update(method=req.method, ctype=req.headers["content-type"], event=req.headers["x-lead-event"],
                    body=json.loads(req.content), host=req.url.host, header_host=req.headers["host"])
        return httpx.Response(200, text="ok")

    out = await send(make(handler))
    assert out.ok and out.status_code == 200 and out.error_code is None and out.response_snippet == "ok"
    assert seen == {"method": "POST", "ctype": "application/json", "event": "lead.approved",
                    "body": {"hello": "wörld"}, "host": PUBLIC, "header_host": "hooks.example.test"}


async def test_discord_style_204_is_success():
    assert (await send(make(lambda req: httpx.Response(204)))).ok


@pytest.mark.parametrize(
    "status,code,transient",
    [(500, "WEBHOOK_HTTP_5XX", True), (503, "WEBHOOK_HTTP_5XX", True), (429, "WEBHOOK_RATE_LIMITED", True),
     (408, "WEBHOOK_HTTP_4XX", True), (400, "WEBHOOK_HTTP_4XX", False), (401, "WEBHOOK_HTTP_4XX", False),
     (404, "WEBHOOK_HTTP_4XX", False)],
)
async def test_http_failures_are_classified(status, code, transient):
    out = await send(make(lambda req: httpx.Response(status, text="nope")))
    assert (out.ok, out.status_code, out.error_code, out.transient) == (False, status, code, transient)
    assert out.response_snippet == "nope"


async def test_redirects_are_not_followed_for_a_post():
    calls = []

    def handler(req):
        calls.append(req.url.host)
        return httpx.Response(302, headers={"location": "http://169.254.169.254/"})

    out = await send(make(handler))
    assert out.error_code == "WEBHOOK_REDIRECT" and not out.transient and len(calls) == 1


async def test_connect_error_is_transient():
    def handler(req):
        raise httpx.ConnectError("refused")

    out = await send(make(handler))
    assert out.error_code == "WEBHOOK_CONNECT_ERROR" and out.transient


async def test_timeout_is_transient():
    async def handler(req):
        await asyncio.sleep(2)
        return httpx.Response(200)

    out = await send(make(handler), timeout=0.2)
    assert out.error_code == "WEBHOOK_TIMEOUT" and out.transient


async def test_tls_failure_is_not_transient():
    def handler(req):
        raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")

    out = await send(make(handler))
    assert out.error_code == "WEBHOOK_TLS_ERROR" and not out.transient


async def test_unresolvable_host_is_not_transient():
    out = await send(make(lambda req: httpx.Response(200), mapping={}))
    assert out.error_code == "WEBHOOK_DNS_ERROR" and not out.transient


@pytest.mark.parametrize("url", ["http://127.0.0.1/hook", "http://localhost/hook", "ftp://hooks.example.test/x",
                                 "https://hooks.example.test:8443/x", "http://user:pw@hooks.example.test/x"])
async def test_unsafe_urls_are_blocked_without_any_request(url):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200)

    out = await send(make(handler), url=url)
    assert out.error_code == "WEBHOOK_BLOCKED_UNSAFE_TARGET" and not out.transient and calls == []


async def test_host_resolving_to_a_private_address_is_blocked():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200)

    out = await send(make(handler, mapping={"hooks.example.test": ["10.0.0.5"]}))
    assert out.error_code == "WEBHOOK_BLOCKED_UNSAFE_TARGET" and calls == []


async def test_response_snippet_is_plain_text_and_capped():
    out = await send(make(lambda req: httpx.Response(500, content=b"a\x00b\n\n   c" + b"z" * 5000)))
    assert "\x00" not in out.response_snippet and out.response_snippet.startswith("a b c")
    assert len(out.response_snippet) <= 300