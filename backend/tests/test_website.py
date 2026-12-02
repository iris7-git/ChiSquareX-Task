import asyncio
import time

import pytest

from app.enrichment.ssrf import FetchError, FetchResult, UnsafeTargetError
from app.enrichment.website import check_website, extract_title


def resp(status=200, body=b"<html><title>Hi</title></html>", ctype="text/html; charset=utf-8"):
    return FetchResult(status, "https://x/", ctype, body, False, [f"GET x -> {status}"], 5)


def fetcher(script):
    urls = []

    async def fetch(url, *, timeout_s):
        urls.append(url)
        item = script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    fetch.urls = urls
    return fetch


async def test_https_200_with_title_is_live():
    res = await check_website("x.com", fetch=fetcher([resp()]))
    assert res.live and res.status_code == 200 and res.title == "Hi" and res.error_code is None


async def test_tls_failure_falls_back_to_http():
    f = fetcher([FetchError("tls"), resp()])
    res = await check_website("x.com", fetch=f)
    assert res.live and f.urls == ["https://x.com/", "http://x.com/"]


async def test_www_variant_is_tried_last():
    f = fetcher([FetchError("connect"), FetchError("connect"), resp()])
    res = await check_website("x.com", fetch=f)
    assert res.live and f.urls[-1] == "https://www.x.com/"


async def test_404_is_not_live_but_status_and_title_are_recorded():
    res = await check_website("x.com", fetch=fetcher([resp(404, b"<title>Not found</title>")]))
    assert not res.live and res.status_code == 404 and res.error_code == "WEBSITE_HTTP_4XX"
    assert res.title == "Not found"


@pytest.mark.parametrize("status", [401, 403, 429])
async def test_bot_protected_sites_still_count_as_live(status):
    res = await check_website("x.com", fetch=fetcher([resp(status)]))
    assert res.live and res.status_code == status and res.error_code is None


async def test_5xx_is_not_live():
    res = await check_website("x.com", fetch=fetcher([resp(503)]))
    assert not res.live and res.error_code == "WEBSITE_HTTP_5XX"


async def test_response_stops_further_attempts():
    f = fetcher([resp(404), resp()])
    await check_website("x.com", fetch=f)
    assert len(f.urls) == 1


@pytest.mark.parametrize(
    "kind,code",
    [("dns", "WEBSITE_DNS_ERROR"), ("connect", "WEBSITE_CONNECT_ERROR"), ("tls", "WEBSITE_TLS_ERROR"),
     ("timeout", "WEBSITE_TIMEOUT"), ("other", "WEBSITE_ERROR")],
)
async def test_all_attempts_failing_reports_last_error_code(kind, code):
    res = await check_website("x.com", fetch=fetcher([FetchError(kind)] * 3))
    assert not res.live and res.error_code == code and res.status_code is None


async def test_unsafe_target_stops_immediately():
    f = fetcher([UnsafeTargetError("resolves_to_non_public_address"), resp()])
    res = await check_website("x.com", fetch=f)
    assert res.error_code == "WEBSITE_BLOCKED_UNSAFE_TARGET" and len(f.urls) == 1
    assert res.detail["attempts"][0]["reason"] == "resolves_to_non_public_address"


async def test_redirect_loop_stops():
    f = fetcher([FetchError("too_many_redirects"), resp()])
    res = await check_website("x.com", fetch=f)
    assert res.error_code == "WEBSITE_TOO_MANY_REDIRECTS" and len(f.urls) == 1


async def test_total_deadline_is_enforced_across_attempts():
    async def slow(url, *, timeout_s):
        await asyncio.sleep(5)

    t0 = time.monotonic()
    res = await check_website("x.com", fetch=slow, total_timeout_s=0.3)
    assert res.error_code == "WEBSITE_TIMEOUT" and time.monotonic() - t0 < 1.5


@pytest.mark.parametrize(
    "body,ctype,expected",
    [
        (b"<html><head><TITLE>  Hello \n World </TITLE>", "text/html", "Hello World"),
        (b"<title>A &amp; B</title>", "text/html", "A & B"),
        (b"<title>a\x00b\x07c</title>", "text/html", "a b c"),
        (b"<html>no title</html>", "text/html", None),
        (b"<title>unterminated", "text/html", None),
        (b"<title>x</title>", "application/json", None),
        (b"<title>" + b"y" * 500 + b"</title>", None, "y" * 200),
        ("<title>caf\u00e9</title>".encode("latin-1"), "text/html; charset=latin-1", "caf\u00e9"),
        (b"<title>x</title>", "text/html; charset=bogus-enc", "x"),
    ],
)
def test_extract_title(body, ctype, expected):
    assert extract_title(body, ctype) == expected