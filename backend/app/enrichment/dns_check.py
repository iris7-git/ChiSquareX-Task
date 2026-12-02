import time
from dataclasses import dataclass, field
from typing import Any

import dns.asyncresolver
import dns.exception
import dns.resolver

from app.enrichment.schema import (
    DNS_ERROR,
    DNS_NO_RECORDS,
    DNS_NULL_MX,
    DNS_NXDOMAIN,
    DNS_TIMEOUT,
)


@dataclass(frozen=True)
class DnsCheck:
    valid: bool
    error_code: str | None
    detail: dict[str, Any] = field(default_factory=dict)


_resolver: dns.asyncresolver.Resolver | None = None


def _get_resolver() -> dns.asyncresolver.Resolver:
    global _resolver
    if _resolver is None:
        _resolver = dns.asyncresolver.Resolver()  # reads the OS resolver config
    return _resolver


async def check_domain_mail(domain: str, *, resolver: Any = None, lifetime: float = 3.0) -> DnsCheck:
    """valid = the domain can receive mail: MX present, or (RFC 5321 fallback) A/AAAA present.
    A null MX (RFC 7505, '0 .') means 'accepts no mail' and is NOT valid."""
    started = time.monotonic()

    def left() -> float:
        return max(lifetime - (time.monotonic() - started), 0.2)

    def done(valid: bool, code: str | None, **detail: Any) -> DnsCheck:
        detail["latency_ms"] = int((time.monotonic() - started) * 1000)
        return DnsCheck(valid, code, detail)

    try:
        res = resolver or _get_resolver()
    except Exception as exc:  # noqa: BLE001 # e.g. NoResolverConfiguration
        return done(False, DNS_ERROR, error=type(exc).__name__)

    try:
        try:
            answer = await res.resolve(domain, "MX", lifetime=lifetime)
        except dns.resolver.NoAnswer:
            answer = None

        if answer is not None:
            usable = [h for h in (str(r.exchange).rstrip(".") for r in answer) if h]
            if not usable:
                return done(False, DNS_NULL_MX, mx_count=0, used_a_fallback=False)
            return done(True, None, mx_count=len(usable), mx=usable[:5], used_a_fallback=False)

        for rtype in ("A", "AAAA"):
            try:
                addrs = await res.resolve(domain, rtype, lifetime=left())
            except dns.resolver.NoAnswer:
                continue
            if len(addrs):
                return done(True, None, mx_count=0, used_a_fallback=True, fallback_type=rtype)
        return done(False, DNS_NO_RECORDS, mx_count=0, used_a_fallback=False)
    except dns.resolver.NXDOMAIN:
        return done(False, DNS_NXDOMAIN)
    except dns.exception.Timeout:
        return done(False, DNS_TIMEOUT)
    except dns.resolver.NoNameservers:
        return done(False, DNS_ERROR, error="NoNameservers")  # SERVFAIL from every server
    except dns.exception.DNSException as exc:
        return done(False, DNS_ERROR, error=type(exc).__name__)