import os

import pytest

from app.enrichment.dns_check import check_domain_mail
from app.enrichment.service import LiveEnricher
from app.enrichment.website import check_website
from app.extraction.schema import ExtractedLead
from app.extraction.testing import valid_payload

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_NET") != "1", reason="live network tests: set RUN_LIVE_NET=1"
)


async def test_gmail_has_mx():
    r = await check_domain_mail("gmail.com")
    assert r.valid and r.detail["mx_count"] >= 1


async def test_nonexistent_domain_is_nxdomain():
    # NOTE: an ISP resolver that hijacks NXDOMAIN would break this; use a public resolver then.
    r = await check_domain_mail("no-such-domain-xyz123.invalid")
    assert not r.valid and r.error_code == "DNS_NXDOMAIN"


async def test_example_com_is_live_with_title():
    w = await check_website("example.com")
    assert w.live and w.status_code == 200 and w.title == "Example Domain"


async def test_dead_domain_degrades_without_crashing():
    w = await check_website("no-such-domain-xyz123.invalid")
    assert not w.live and w.error_code == "WEBSITE_DNS_ERROR"


async def test_ssrf_guard_blocks_a_real_name_that_resolves_to_loopback():
    # localtest.me is a public DNS name that really resolves to 127.0.0.1
    w = await check_website("localtest.me")
    assert w.error_code == "WEBSITE_BLOCKED_UNSAFE_TARGET", w.detail


async def test_end_to_end_enricher_and_sample_domains_smoke():
    e = LiveEnricher()
    for email, domain in [
        ("info@example.com", "example.com"),
        ("neha@freightpulse.com", "freightpulse.com"),
        ("aarav@northstar.ai", "northstar.ai"),
        ("doc.rahul99@gmail.com", None),
    ]:
        lead = ExtractedLead.model_validate(valid_payload(email=email, company_domain=domain))
        out = await e.enrich(lead)
        print("\n", email, "->", out.result.model_dump_json())  # printed, not asserted: real world
    assert out.result.is_free_email and out.result.domain_valid