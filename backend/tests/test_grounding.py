from app.extraction.grounding import ground
from app.extraction.schema import ExtractedLead
from app.extraction.testing import valid_payload


def _lead(**o):
    return ExtractedLead.model_validate(valid_payload(**o))


def test_email_present_in_text_is_kept_and_lowercased():
    r = ground(_lead(email="Neha@FreightPulse.com"), "reach me: Neha@FreightPulse.com")
    assert r.lead.email == "neha@freightpulse.com"
    assert "email_not_in_text" not in r.fired


def test_hallucinated_email_is_dropped_and_listed_as_missing():
    r = ground(_lead(email="ceo@fake.io"), "hello there, no contact details")
    assert r.lead.email is None
    assert "email_not_in_text" in r.fired
    assert "email" in r.lead.missing_fields


def test_trailing_punctuation_on_email_is_trimmed():
    r = ground(_lead(email="a@b.com."), "mail a@b.com.")
    assert r.lead.email == "a@b.com"


def test_malformed_email_is_dropped():
    r = ground(_lead(email="not-an-email"), "not-an-email")
    assert r.lead.email is None and "email_malformed" in r.fired


def test_domain_is_normalised_and_kept_when_in_text():
    r = ground(_lead(company_domain="https://www.FreightPulse.com/about"), "we are freightpulse.com")
    assert r.lead.company_domain == "freightpulse.com"


def test_domain_not_in_text_is_dropped():
    r = ground(_lead(company_domain="invented.com"), "no website mentioned")
    assert r.lead.company_domain is None and "domain_not_in_text" in r.fired


def test_free_provider_is_never_a_company_domain():
    r = ground(_lead(company_domain="gmail.com"), "me at gmail.com")
    assert r.lead.company_domain is None and "domain_is_free_provider" in r.fired


def test_domain_derived_from_business_email():
    r = ground(_lead(email="neha@freightpulse.com"), "contact neha@freightpulse.com")
    assert r.lead.company_domain == "freightpulse.com"
    assert "domain_derived_from_email" in r.fired


def test_domain_not_derived_from_free_email():
    r = ground(_lead(email="doc.rahul99@gmail.com"), "reach me at doc.rahul99@gmail.com")
    assert r.lead.company_domain is None


def test_clean_input_fires_no_rules():
    r = ground(_lead(), "just text")
    assert r.fired == []