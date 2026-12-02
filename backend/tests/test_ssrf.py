import asyncio
import socket

import httpx
import pytest

from app.enrichment.ssrf import (
    FetchError,
    UnsafeTargetError,
    is_public_ip,
    safe_request,
    validate_url,
)

PUBLIC = "93.184.216.34"


def resolver_for(mapping):
    async def _r(host, port):
        if host not in mapping:
            raise socket.gaierror("name or service not known")
        return mapping[host]

    return _r


def mock(handler):
    return httpx.MockTransport(handler)


HTML = httpx.Response(200, headers={"content-type": "text/html"}, content=b"<title>ok</title>")


@pytest.mark.parametrize(
    "ip", ["8.8.8.8", PUBLIC, "2606:4700:4700::1111", "::ffff:8.8.8.8"]
)
def test_public_ips_are_allowed(ip):
    assert is_public_ip(ip)


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254", "0.0.0.0",
        "100.64.0.1", "224.0.0.1", "255.255.255.255", "192.0.2.1", "::1", "::", "fe80::1",
        "fc00::1", "2001:db8::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1",
        "64:ff9b::7f00:1", "2002:7f00:1::", "not-an-ip",
    ],
)
def test_non_public_ips_are_blocked(ip):
    assert not is_public_ip(ip)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd", "ftp://example.com/", "gopher://example.com/", "javascript:alert(1)",
        "http://user:pw@example.com/", "http://example.com@127.0.0.1/", "http://example.com:8080/",
        "http://example.com:22/", "http://localhost/", "http://foo.localhost/", "http://x.internal/",
        "http://metadata.google.internal/", "http://intranet/", "http://2130706433/",
        "http://[::1]/", "http://127.0.0.1/", "http://127.0.0.1#@example.com/",
        "http://169.254.169.254/latest/meta-data/", "http://", "", "http://exa mple.com/",
    ],
)
def test_validate_url_blocks_unsafe_targets(url):
    with pytest.raises(UnsafeTargetError):
        validate_url(url)


def test_validate_url_accepts_normal_urls():
    t = validate_url("https://Example.com/path?q=1")
    assert (t.scheme, t.host, t.port, t.host_header) == ("https", "example.com", 443, "example.com")


async def test_hostname_resolving_to_private_ip_is_blocked():
    r = resolver_for({"evil.example": ["127.0.0.1"]})
    with pytest.raises(UnsafeTargetError):
        await safe_request("https://evil.example/", resolver=r, transport=mock(lambda req: HTML))


async def test_one_private_answer_poisons_mixed_records():
    r = resolver_for({"mixed.example": [PUBLIC, "10.0.0.5"]})
    with pytest.raises(UnsafeTargetError):
        await safe_request("https://mixed.example/", resolver=r, transport=mock(lambda req: HTML))


async def test_legacy_numeric_host_form_is_caught_after_resolution():
    # getaddrinfo would turn "0x7f.1" into 127.0.0.1; the post-resolution IP check blocks it.
    r = resolver_for({"0x7f.1": ["127.0.0.1"]})
    with pytest.raises(UnsafeTargetError):
        await safe_request("http://0x7f.1/", resolver=r, transport=mock(lambda req: HTML))


async def test_connection_is_pinned_to_validated_ip_with_real_host_and_sni():
    seen = {}

    def handler(req):
        seen.update(host=req.url.host, header=req.headers["host"], sni=req.extensions.get("sni_hostname"))
        return HTML

    await safe_request(
        "https://example.com/x", resolver=resolver_for({"example.com": [PUBLIC]}), transport=mock(handler)
    )
    assert seen == {"host": PUBLIC, "header": "example.com", "sni": "example.com"}


async def test_dns_rebinding_cannot_redirect_the_connection():
    answers = [[PUBLIC], ["127.0.0.1"]]  # a second lookup would return loopback
    calls = {"n": 0}

    async def rebinding(host, port):
        calls["n"] += 1
        return answers[min(calls["n"] - 1, 1)]

    hosts = []

    def handler(req):
        hosts.append(req.url.host)
        return HTML

    await safe_request("http://example.com/", resolver=rebinding, transport=mock(handler))
    assert calls["n"] == 1 and hosts == [PUBLIC]


async def test_ipv6_target_is_pinned():
    v6 = "2606:4700:4700::1111"
    seen = []

    def handler(req):
        seen.append(req.url.host)
        return HTML

    await safe_request("https://example.com/", resolver=resolver_for({"example.com": [v6]}), transport=mock(handler))
    assert seen == [v6]


async def test_redirect_to_metadata_ip_is_blocked():
    def handler(req):
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})

    with pytest.raises(UnsafeTargetError):
        await safe_request(
            "http://example.com/", resolver=resolver_for({"example.com": [PUBLIC]}), transport=mock(handler)
        )


async def test_redirect_to_hostname_resolving_private_is_blocked():
    def handler(req):
        return httpx.Response(302, headers={"location": "http://evil.example/"})

    r = resolver_for({"example.com": [PUBLIC], "evil.example": ["10.0.0.5"]})
    with pytest.raises(UnsafeTargetError):
        await safe_request("http://example.com/", resolver=r, transport=mock(handler))


@pytest.mark.parametrize("loc", ["file:///etc/passwd", "http://example.com:8080/", "ftp://example.com/"])
async def test_redirect_to_disallowed_scheme_or_port_is_blocked(loc):
    def handler(req):
        return httpx.Response(302, headers={"location": loc})

    with pytest.raises(UnsafeTargetError):
        await safe_request(
            "http://example.com/", resolver=resolver_for({"example.com": [PUBLIC]}), transport=mock(handler)
        )


async def test_relative_redirect_is_followed_and_hops_recorded():
    def handler(req):
        if req.url.path == "/a":
            return httpx.Response(301, headers={"location": "/b"})
        return HTML

    res = await safe_request(
        "http://example.com/a", resolver=resolver_for({"example.com": [PUBLIC]}), transport=mock(handler)
    )
    assert res.status_code == 200 and len(res.hops) == 2 and res.final_url.endswith("/b")


async def test_redirect_loop_raises_too_many_redirects():
    def handler(req):
        return httpx.Response(302, headers={"location": "/again"})

    with pytest.raises(FetchError) as ei:
        await safe_request(
            "http://example.com/", resolver=resolver_for({"example.com": [PUBLIC]}), transport=mock(handler)
        )
    assert ei.value.kind == "too_many_redirects"


async def test_response_body_is_capped():
    def handler(req):
        return httpx.Response(200, content=b"a" * 1_000_000)

    res = await safe_request(
        "http://example.com/", max_bytes=1000,
        resolver=resolver_for({"example.com": [PUBLIC]}), transport=mock(handler),
    )
    assert len(res.body) == 1000 and res.truncated


async def test_slow_server_hits_the_wall_clock_deadline():
    async def handler(req):
        await asyncio.sleep(2)
        return HTML

    with pytest.raises(FetchError) as ei:
        await safe_request(
            "http://example.com/", timeout_s=0.2,
            resolver=resolver_for({"example.com": [PUBLIC]}), transport=mock(handler),
        )
    assert ei.value.kind == "timeout"


async def test_connect_error_falls_through_to_next_validated_ip():
    ip1, ip2 = "93.184.216.34", "93.184.216.35"
    seen = []

    def handler(req):
        seen.append(req.url.host)
        if req.url.host == ip1:
            raise httpx.ConnectError("refused")
        return HTML

    res = await safe_request(
        "http://example.com/", resolver=resolver_for({"example.com": [ip1, ip2]}), transport=mock(handler)
    )
    assert res.status_code == 200 and seen == [ip1, ip2]


async def test_all_ips_refusing_gives_connect_error():
    def handler(req):
        raise httpx.ConnectError("refused")

    with pytest.raises(FetchError) as ei:
        await safe_request(
            "http://example.com/", resolver=resolver_for({"example.com": [PUBLIC]}), transport=mock(handler)
        )
    assert ei.value.kind == "connect"


async def test_unresolvable_name_gives_dns_error():
    with pytest.raises(FetchError) as ei:
        await safe_request("http://nope.example/", resolver=resolver_for({}), transport=mock(lambda r: HTML))
    assert ei.value.kind == "dns"


async def test_post_redirect_is_not_followed_when_disabled():
    def handler(req):
        return httpx.Response(302, headers={"location": "http://evil.example/"})

    res = await safe_request(
        "http://example.com/hook", method="POST", body=b"{}", follow_redirects=False,
        resolver=resolver_for({"example.com": [PUBLIC]}), transport=mock(handler),
    )
    assert res.status_code == 302


async def test_following_redirects_for_post_is_rejected():
    with pytest.raises(ValueError):
        await safe_request("http://example.com/", method="POST", transport=mock(lambda r: HTML))