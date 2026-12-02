import asyncio
import time

from app.enrichment.dns_check import DnsCheck
from app.enrichment.service import LiveEnricher
from app.enrichment.website import WebsiteCheck
from app.extraction.schema import ExtractedLead
from app.extraction.testing import valid_payload


def lead(**o):
    return ExtractedLead.model_validate(valid_payload(**o))


class Recorder:
    def __init__(self, value=None, delay=0.0, raises=None):
        self.value, self.delay, self.raises, self.calls = value, delay, raises, []

    async def __call__(self, domain):
        self.calls.append(domain)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.raises:
            raise self.raises
        return self.value


MAIL_OK = DnsCheck(True, None, {"mx_count": 1})
SITE_OK = WebsiteCheck(True, 200, "FreightPulse", None, {"attempts": []})


async def test_business_email_and_domain_populate_everything():
    mail, site = Recorder(MAIL_OK), Recorder(SITE_OK)
    out = await LiveEnricher(mail_check=mail, website_check=site).enrich(
        lead(email="neha@freightpulse.com", company_domain="freightpulse.com")
    )
    r = out.result
    assert (r.domain_valid, r.is_free_email, r.website_live) == (True, False, True)
    assert (r.website_status_code, r.website_title, r.enrichment_errors) == (200, "FreightPulse", [])
    assert mail.calls == ["freightpulse.com"] and site.calls == ["freightpulse.com"]
    assert out.events[0].stage == "ENRICHMENT" and out.events[0].ok


async def test_free_email_is_flagged_and_website_is_skipped():
    mail, site = Recorder(MAIL_OK), Recorder(SITE_OK)
    out = await LiveEnricher(mail_check=mail, website_check=site).enrich(lead(email="doc@gmail.com"))
    assert out.result.is_free_email and out.result.domain_valid and not out.result.website_live
    assert mail.calls == ["gmail.com"] and site.calls == []
    assert out.events[0].detail["website"]["skipped"] == "no_company_domain"


async def test_nothing_to_check_makes_no_lookups():
    mail, site = Recorder(MAIL_OK), Recorder(SITE_OK)
    out = await LiveEnricher(mail_check=mail, website_check=site).enrich(lead())
    assert mail.calls == [] and site.calls == []
    assert out.result.model_dump() == {
        "domain_valid": False, "is_free_email": False, "website_live": False,
        "website_status_code": None, "website_title": None, "enrichment_errors": [],
    }


async def test_company_domain_without_email_is_used_for_the_mail_check():
    mail = Recorder(MAIL_OK)
    await LiveEnricher(mail_check=mail, website_check=Recorder(SITE_OK)).enrich(
        lead(company_domain="acme.io")
    )
    assert mail.calls == ["acme.io"]


async def test_failures_become_error_codes_and_dedupe():
    bad_mail = DnsCheck(False, "DNS_NXDOMAIN", {})
    bad_site = WebsiteCheck(False, None, None, "WEBSITE_DNS_ERROR", {"attempts": []})
    out = await LiveEnricher(mail_check=Recorder(bad_mail), website_check=Recorder(bad_site)).enrich(
        lead(email="a@dead.example", company_domain="dead.example")
    )
    assert out.result.enrichment_errors == ["DNS_NXDOMAIN", "WEBSITE_DNS_ERROR"]
    assert not out.result.domain_valid and not out.events[0].ok


async def test_one_check_crashing_does_not_lose_the_other():
    out = await LiveEnricher(
        mail_check=Recorder(raises=RuntimeError("boom")), website_check=Recorder(SITE_OK)
    ).enrich(lead(email="a@x.com", company_domain="x.com"))
    assert out.result.enrichment_errors == ["ENRICHMENT_INTERNAL_ERROR"]
    assert out.result.website_live is True


async def test_checks_run_concurrently():
    mail, site = Recorder(MAIL_OK, delay=0.3), Recorder(SITE_OK, delay=0.3)
    t0 = time.monotonic()
    await LiveEnricher(mail_check=mail, website_check=site).enrich(
        lead(email="a@x.com", company_domain="x.com")
    )
    assert time.monotonic() - t0 < 0.5


async def test_repeat_domain_hits_the_cache():
    mail, site = Recorder(MAIL_OK), Recorder(SITE_OK)
    e = LiveEnricher(mail_check=mail, website_check=site)
    l1 = lead(email="a@x.com", company_domain="x.com")
    await e.enrich(l1)
    out = await e.enrich(l1)
    assert mail.calls == ["x.com"] and site.calls == ["x.com"]
    assert out.events[0].detail["mail"]["cached"] is True