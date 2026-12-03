"""SSRF-safe outbound HTTP. Used for website enrichment now and the webhook POST in Stage 6.

Defences, in order:
 1. URL policy: http/https only, ports 80/443 only, no userinfo, no localhost-ish names.
 2. Resolve with getaddrinfo and require EVERY returned IP to be globally routable.
 3. Pin: connect to the validated IP literal (Host header + TLS SNI carry the real name),
    so a second DNS answer (rebinding) can never redirect the connection.
 4. Redirects are followed manually; each hop repeats 1-3.
 5. One wall-clock deadline for the whole call; response bytes are capped.
"""

import asyncio
import ipaddress
import socket
import ssl
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

ALLOWED_SCHEMES = frozenset({"http", "https"})
ALLOWED_PORTS = frozenset({80, 443})
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 3
DEFAULT_MAX_BYTES = 64 * 1024
MAX_IP_ATTEMPTS = 3
DEFAULT_USER_AGENT = "LeadTriageBot/1.0 (inbound lead website verification)"
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".lan", ".home.arpa")

_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_V6_BLOCKED = tuple(
    ipaddress.ip_network(n) for n in ("2002::/16", "2001::/32", "64:ff9b:1::/48", "100::/64")
)

Resolver = Callable[[str, int], Awaitable[list[str]]]


class UnsafeTargetError(Exception):
    """The destination is not allowed. Never retried, never partially fetched."""

    def __init__(self, reason: str, message: str = ""):
        super().__init__(f"{reason}: {message}" if message else reason)
        self.reason = reason


class FetchError(Exception):
    """kind: timeout | dns | connect | tls | too_many_redirects | other"""

    def __init__(self, kind: str, message: str = ""):
        super().__init__(f"{kind}: {message}" if message else kind)
        self.kind = kind


@dataclass(frozen=True)
class Target:
    url: str
    scheme: str
    host: str
    port: int
    host_header: str
    ip_literal: bool


@dataclass(frozen=True)
class FetchResult:
    status_code: int
    final_url: str
    content_type: str | None
    body: bytes
    truncated: bool
    hops: list[str]
    elapsed_ms: int


@dataclass(frozen=True)
class _Raw:
    status_code: int
    headers: httpx.Headers
    body: bytes
    truncated: bool


def is_public_ip(value: str) -> bool:
    """True only for globally routable unicast addresses. IPv6 forms that embed an IPv4
    address (v4-mapped, NAT64) are unwrapped and judged as that IPv4."""
    try:
        addr = ipaddress.ip_address(value.split("%")[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        elif addr in _NAT64:
            addr = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
        elif any(addr in net for net in _V6_BLOCKED):
            return False
    return addr.is_global and not addr.is_multicast


def _try_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def validate_url(url: str, *, allowed_ports: frozenset[int] = ALLOWED_PORTS) -> Target:
    if not url or len(url) > 2048 or any(ord(c) < 33 or ord(c) == 127 for c in url.strip()):
        raise UnsafeTargetError("invalid_url")
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        raise UnsafeTargetError("invalid_url") from None

    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise UnsafeTargetError("scheme_not_allowed", scheme)
    if "@" in parts.netloc or parts.username is not None or parts.password is not None:
        raise UnsafeTargetError("userinfo_not_allowed")

    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise UnsafeTargetError("missing_host")
    port = port or (80 if scheme == "http" else 443)
    if port not in allowed_ports:
        raise UnsafeTargetError("port_not_allowed", str(port))

    ip_literal = _try_ip(host)
    if ip_literal:
        if not is_public_ip(host):
            raise UnsafeTargetError("non_public_ip", host)
    else:
        if host == "localhost" or host.endswith(_BLOCKED_SUFFIXES) or "." not in host:
            raise UnsafeTargetError("blocked_hostname", host)
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            raise UnsafeTargetError("invalid_host") from None

    default_port = 80 if scheme == "http" else 443
    shown = f"[{host}]" if ip_literal and ":" in host else host
    host_header = shown if port == default_port else f"{shown}:{port}"
    return Target(url.strip(), scheme, host, port, host_header, ip_literal)


async def default_resolver(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for *_, sockaddr in infos:
        ip = str(sockaddr[0]).split("%")[0]
        if ip not in ips:
            ips.append(ip)
    return ips


async def _resolve_public(target: Target, resolver: Resolver) -> list[str]:
    if target.ip_literal:
        return [target.host]
    try:
        ips = await resolver(target.host, target.port)
    except OSError as exc:  # socket.gaierror is an OSError
        raise FetchError("dns", type(exc).__name__) from None
    if not ips:
        raise FetchError("dns", "no addresses")
    # Strict: ONE non-public answer poisons the whole name (blocks mixed-record tricks).
    for ip in ips:
        if not is_public_ip(ip):
            raise UnsafeTargetError("resolves_to_non_public_address", f"{target.host} -> {ip}")
    return sorted(ips, key=lambda i: ":" in i)  # IPv4 first; many hosts lack IPv6 egress


def _is_tls_error(exc: BaseException) -> bool:
    cur: BaseException | None = exc
    for _ in range(5):
        if cur is None:
            break
        if isinstance(cur, ssl.SSLError):
            return True
        cur = cur.__cause__ or cur.__context__
    text = str(exc).upper()
    return "SSL" in text or "CERTIFICATE" in text


async def _fetch_once(
    *,
    method: str,
    target: Target,
    ips: list[str],
    headers: dict[str, str] | None,
    body: bytes | None,
    max_bytes: int,
    timeout_s: float,
    user_agent: str,
    transport: httpx.AsyncBaseTransport | None,
) -> _Raw:
    h = httpx.Headers(
        {
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
            "Accept-Encoding": "identity",  # no compressed bodies: simpler size accounting
        }
    )
    h.update({k: v for k, v in (headers or {}).items() if k.lower() != "host"})
    h["Host"] = target.host_header
    ext: dict[str, str] = {}
    if target.scheme == "https" and not target.ip_literal:
        ext["sni_hostname"] = target.host  # TLS verifies the cert against the REAL name

    base = httpx.URL(target.url)
    last_exc: Exception | None = None
    async with httpx.AsyncClient(
        transport=transport, trust_env=False, follow_redirects=False, timeout=timeout_s
    ) as client:
        for ip in ips[:MAX_IP_ATTEMPTS]:
            pinned = base.copy_with(host=ip)  # connect to the IP we validated
            try:
                async with client.stream(
                    method, pinned, headers=h, content=body, extensions=ext
                ) as resp:
                    chunks: list[bytes] = []
                    total = 0
                    truncated = False
                    async for chunk in resp.aiter_bytes():
                        if total >= max_bytes:
                            truncated = True
                            break
                        take = chunk[: max_bytes - total]
                        if len(take) < len(chunk):
                            truncated = True
                        chunks.append(take)
                        total += len(take)
                    return _Raw(resp.status_code, resp.headers, b"".join(chunks), truncated)
            except httpx.ConnectError as exc:
                if _is_tls_error(exc):
                    raise FetchError("tls", type(exc).__name__) from None
                last_exc = exc  # try the next validated IP
            except httpx.TimeoutException:
                raise FetchError("timeout", "request timed out") from None
            except httpx.HTTPError as exc:
                raise FetchError("other", type(exc).__name__) from None
    raise FetchError("connect", type(last_exc).__name__ if last_exc else "no_address")


async def safe_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout_s: float = 5.0,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_redirects: int = MAX_REDIRECTS,
    follow_redirects: bool = True,
    resolver: Resolver = default_resolver,
    transport: httpx.AsyncBaseTransport | None = None,
    user_agent: str = DEFAULT_USER_AGENT,
) -> FetchResult:
    """Raises UnsafeTargetError or FetchError; never returns data from a non-public host."""
    if follow_redirects and method not in ("GET", "HEAD"):
        raise ValueError("redirects are only followed for GET/HEAD")

    loop = asyncio.get_running_loop()
    started = loop.time()
    hops: list[str] = []
    try:
        async with asyncio.timeout(timeout_s):  # one wall-clock budget for DNS+connect+body+hops
            current = url
            for hop in range(max_redirects + 1):
                target = validate_url(current)
                ips = await _resolve_public(target, resolver)
                raw = await _fetch_once(
                    method=method,
                    target=target,
                    ips=ips,
                    headers=headers,
                    body=body,
                    max_bytes=max_bytes,
                    timeout_s=timeout_s,
                    user_agent=user_agent,
                    transport=transport,
                )
                hops.append(f"{method} {target.host} -> {raw.status_code}")
                location = raw.headers.get("location")
                if follow_redirects and raw.status_code in REDIRECT_STATUSES and location:
                    if hop == max_redirects:
                        raise FetchError("too_many_redirects", f">{max_redirects}")
                    current = urljoin(current, location)
                    continue
                return FetchResult(
                    status_code=raw.status_code,
                    final_url=current,
                    content_type=raw.headers.get("content-type"),
                    body=raw.body,
                    truncated=raw.truncated,
                    hops=hops,
                    elapsed_ms=int((loop.time() - started) * 1000),
                )
    except TimeoutError:
        raise FetchError("timeout", f"exceeded {timeout_s:.1f}s") from None
    raise FetchError("other", "unreachable")  # pragma: no cover

async def preflight(url: str, *, resolver: Resolver = default_resolver) -> Target:
    """Policy + DNS check without connecting (used when saving the webhook URL).
    Raises UnsafeTargetError, or FetchError('dns') if the host does not resolve right now."""
    target = validate_url(url)
    await _resolve_public(target, resolver)
    return target