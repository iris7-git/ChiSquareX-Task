import itertools

import pytest

from app.enrichment.schema import EnrichmentResult
from app.extraction.schema import ExtractedLead
from app.extraction.testing import valid_payload
from app.routing import AUTO_INTENTS, route

BIZ, FREE = "neha@acme.io", "doc@gmail.com"


def mk(intent="SALES", conf=0.9, email=BIZ, company_domain="acme.io", **enr):
    x = ExtractedLead.model_validate(
        valid_payload(intent=intent, confidence_score=conf, email=email, company_domain=company_domain)
    )
    return x, EnrichmentResult(**enr)


def decide(*a, failed=False, **k):
    x, e = mk(*a, **k)
    return route(x, e, extraction_failed=failed)


# ---- guard rails ----------------------------------------------------------------------
def test_llm_outage_is_not_mistaken_for_gibberish():
    # exactly what safe_default() produces: UNKNOWN, 0.0, no email
    d = decide(intent="UNKNOWN", conf=0.0, email=None, company_domain=None, failed=True)
    assert (d.status, d.rule) == ("NEEDS_REVIEW", "EXTRACTION_FAILED")


def test_same_input_without_the_failure_flag_is_gibberish():
    assert decide(intent="UNKNOWN", conf=0.0, email=None, company_domain=None).status == "REJECTED"


# ---- REJECTED -------------------------------------------------------------------------
@pytest.mark.parametrize("email,conf", [(None, 0.1), (BIZ, 0.99), (FREE, 0.5)])
def test_spam_is_always_rejected(email, conf):
    d = decide(intent="SPAM", conf=conf, email=email, domain_valid=True, website_live=True)
    assert (d.status, d.rule) == ("REJECTED", "SPAM")


def test_gibberish_boundary_is_strictly_below_point_three():
    assert decide(intent="UNKNOWN", conf=0.29, email=None).rule == "GIBBERISH"
    d = decide(intent="UNKNOWN", conf=0.30, email=None)
    assert (d.status, d.rule) == ("NEEDS_REVIEW", "REVIEW_INTENT_UNCLEAR")


def test_unknown_with_contact_details_is_reviewed_not_rejected():
    assert decide(intent="UNKNOWN", conf=0.1, email=BIZ).status == "NEEDS_REVIEW"


# ---- AUTO_QUALIFIED -------------------------------------------------------------------
@pytest.mark.parametrize("intent", ["SALES", "PARTNERSHIP"])
def test_business_email_with_valid_mail_records_auto_qualifies(intent):
    d = decide(intent=intent, domain_valid=True)
    assert (d.status, d.rule) == ("AUTO_QUALIFIED", "AUTO_EMAIL_VERIFIED")
    assert "Auto-qualified" in d.reason and BIZ in d.reason


def test_confidence_threshold_is_inclusive():
    assert decide(conf=0.75, domain_valid=True).status == "AUTO_QUALIFIED"
    d = decide(conf=0.7499, domain_valid=True)
    assert (d.status, d.rule) == ("NEEDS_REVIEW", "REVIEW_LOW_CONFIDENCE")


def test_live_website_on_matching_domain_qualifies_when_mx_check_failed():
    d = decide(domain_valid=False, website_live=True, website_status_code=200,
               enrichment_errors=["DNS_NULL_MX"])
    assert (d.status, d.rule) == ("AUTO_QUALIFIED", "AUTO_WEBSITE_VERIFIED")


def test_email_on_subdomain_of_company_domain_counts_as_matching():
    d = decide(email="a@mail.acme.io", website_live=True)
    assert d.rule == "AUTO_WEBSITE_VERIFIED"


# ---- NEEDS_REVIEW ---------------------------------------------------------------------
def test_free_email_never_auto_qualifies_even_with_live_website():
    d = decide(conf=0.95, email=FREE, company_domain="acme.io",
               domain_valid=True, is_free_email=True, website_live=True)
    assert (d.status, d.rule) == ("NEEDS_REVIEW", "REVIEW_FREE_EMAIL_PROVIDER")


def test_free_email_is_recognised_even_if_enrichment_degraded():
    # enrichment crashed -> is_free_email defaulted to False; router must still catch gmail
    d = decide(email=FREE, company_domain=None, is_free_email=False, domain_valid=True)
    assert d.rule == "REVIEW_FREE_EMAIL_PROVIDER"


def test_support_with_no_email_reports_support_first_and_lists_all_blockers():
    d = decide(intent="SUPPORT", conf=0.8, email=None, company_domain=None)
    assert d.rule == "REVIEW_SUPPORT_REQUEST"
    assert d.blockers == ("support_request", "no_contact_email")
    assert "Also: no_contact_email" in d.reason


def test_support_with_verified_business_email_is_still_reviewed():
    assert decide(intent="SUPPORT", domain_valid=True).status == "NEEDS_REVIEW"


def test_no_email_is_reviewed():
    d = decide(email=None, company_domain=None)
    assert (d.status, d.rule) == ("NEEDS_REVIEW", "REVIEW_NO_CONTACT_EMAIL")


def test_business_email_that_enrichment_could_not_verify_is_reviewed_with_error_codes():
    d = decide(domain_valid=False, website_live=False, enrichment_errors=["DNS_NXDOMAIN", "WEBSITE_DNS_ERROR"])
    assert d.rule == "REVIEW_BUSINESS_EMAIL_UNVERIFIED"
    assert "DNS_NXDOMAIN" in d.reason and "WEBSITE_DNS_ERROR" in d.reason


def test_live_website_on_a_different_domain_does_not_verify_the_email():
    d = decide(company_domain="other.com", domain_valid=False, website_live=True)
    assert d.rule == "REVIEW_BUSINESS_EMAIL_UNVERIFIED"


# ---- purity ---------------------------------------------------------------------------
def test_route_is_deterministic_and_does_not_mutate_inputs():
    x, e = mk(domain_valid=True)
    before = (x.model_dump(), e.model_dump())
    assert route(x, e) == route(x, e)
    assert (x.model_dump(), e.model_dump()) == before


# ---- exhaustive invariants against an independent oracle -------------------------------
def test_invariants_hold_over_the_whole_input_grid():
    intents = ["SALES", "PARTNERSHIP", "SUPPORT", "SPAM", "UNKNOWN"]
    confs = [0.0, 0.29, 0.30, 0.74, 0.75, 1.0]
    emails = [None, BIZ, FREE]
    doms = [None, "acme.io", "other.com"]
    seen = 0
    for intent, conf, email, dom, valid, live, failed in itertools.product(
        intents, confs, emails, doms, [True, False], [True, False], [True, False]
    ):
        d = decide(intent=intent, conf=conf, email=email, company_domain=dom,
                   domain_valid=valid, website_live=live, failed=failed)
        seen += 1
        assert d.status in {"AUTO_QUALIFIED", "NEEDS_REVIEW", "REJECTED"} and d.reason and d.rule

        if failed:
            assert d.status == "NEEDS_REVIEW"
        elif intent == "SPAM":
            assert d.status == "REJECTED"
        if d.status == "REJECTED":
            assert intent == "SPAM" or (intent == "UNKNOWN" and conf < 0.30 and email is None)
        if intent in AUTO_INTENTS and email == FREE:
            assert d.status != "AUTO_QUALIFIED"

        expected_auto = (
            not failed and intent in AUTO_INTENTS and conf >= 0.75 and email == BIZ
            and (valid or (live and dom == "acme.io"))
        )
        assert (d.status == "AUTO_QUALIFIED") == expected_auto
    assert seen == 2160