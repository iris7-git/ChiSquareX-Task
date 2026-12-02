import dns.exception
import dns.resolver
import pytest

from app.enrichment.dns_check import check_domain_mail


class Rdata:
    def __init__(self, exchange="mx.example.com.", preference=10):
        self.exchange, self.preference = exchange, preference


class FakeResolver:
    def __init__(self, script):
        self.script, self.queries = script, []

    async def resolve(self, name, rdtype, lifetime=None, **kw):
        self.queries.append(rdtype)
        v = self.script[rdtype]
        if isinstance(v, Exception):
            raise v
        return v


NOANS = dns.resolver.NoAnswer()


async def test_mx_present_is_valid():
    r = FakeResolver({"MX": [Rdata("mx1.x.com."), Rdata("mx2.x.com.")]})
    res = await check_domain_mail("x.com", resolver=r)
    assert res.valid and res.error_code is None
    assert res.detail["mx_count"] == 2 and res.detail["used_a_fallback"] is False


async def test_null_mx_is_invalid():
    res = await check_domain_mail("x.com", resolver=FakeResolver({"MX": [Rdata(".", 0)]}))
    assert not res.valid and res.error_code == "DNS_NULL_MX"


async def test_no_mx_but_a_record_uses_implicit_mx_fallback():
    r = FakeResolver({"MX": NOANS, "A": ["1.2.3.4"]})
    res = await check_domain_mail("x.com", resolver=r)
    assert res.valid and res.detail["used_a_fallback"] is True and r.queries == ["MX", "A"]


async def test_no_mx_and_only_aaaa_still_valid():
    r = FakeResolver({"MX": NOANS, "A": NOANS, "AAAA": ["::1"]})
    assert (await check_domain_mail("x.com", resolver=r)).valid


async def test_no_records_at_all():
    r = FakeResolver({"MX": NOANS, "A": NOANS, "AAAA": NOANS})
    res = await check_domain_mail("x.com", resolver=r)
    assert not res.valid and res.error_code == "DNS_NO_RECORDS"


@pytest.mark.parametrize(
    "exc,code",
    [
        (dns.resolver.NXDOMAIN(), "DNS_NXDOMAIN"),
        (dns.exception.Timeout(), "DNS_TIMEOUT"),
        (dns.resolver.NoNameservers(), "DNS_ERROR"),
        (dns.exception.DNSException(), "DNS_ERROR"),
    ],
)
async def test_failures_are_classified(exc, code):
    res = await check_domain_mail("x.com", resolver=FakeResolver({"MX": exc}))
    assert not res.valid and res.error_code == code