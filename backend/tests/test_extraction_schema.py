import pytest
from pydantic import ValidationError

from app.extraction.schema import (
    GEMINI_RESPONSE_SCHEMA,
    ExtractedLead,
    parse_llm_output,
    safe_default,
)
from app.extraction.testing import valid_json, valid_payload


def test_valid_payload_parses_and_computes_missing_fields():
    lead = ExtractedLead.model_validate(valid_payload())
    assert lead.missing_fields == ["email", "company_domain", "budget"]


def test_llm_supplied_missing_fields_is_ignored():
    lead = ExtractedLead.model_validate(valid_payload(missing_fields=["bogus"]))
    assert lead.missing_fields == ["email", "company_domain", "budget"]


def test_enum_case_is_normalised():
    lead = ExtractedLead.model_validate(valid_payload(intent=" sales ", urgency="high"))
    assert (lead.intent, lead.urgency) == ("SALES", "HIGH")


@pytest.mark.parametrize("field,value", [("intent", "HOT_LEAD"), ("urgency", "URGENT")])
def test_unknown_enum_values_fail(field, value):
    with pytest.raises(ValidationError):
        ExtractedLead.model_validate(valid_payload(**{field: value}))


def test_extra_keys_are_rejected():
    with pytest.raises(ValidationError):
        ExtractedLead.model_validate(valid_payload(status="AUTO_QUALIFIED"))


@pytest.mark.parametrize("bad", [1.5, -0.1, "0.9", True, None, float("nan")])
def test_bad_confidence_fails(bad):
    with pytest.raises(ValidationError):
        ExtractedLead.model_validate(valid_payload(confidence_score=bad))


def test_integer_confidence_is_accepted():
    assert ExtractedLead.model_validate(valid_payload(confidence_score=1)).confidence_score == 1


@pytest.mark.parametrize("blank", ["", "   ", "null", "N/A", "None"])
def test_blank_like_strings_become_none(blank):
    lead = ExtractedLead.model_validate(valid_payload(email=blank, budget=blank))
    assert lead.email is None and lead.budget is None


@pytest.mark.parametrize("summary", ["", "   "])
def test_summary_must_not_be_empty(summary):
    with pytest.raises(ValidationError):
        ExtractedLead.model_validate(valid_payload(summary=summary))


def test_parse_accepts_markdown_fenced_json():
    lead = parse_llm_output("```json\n" + valid_json() + "\n```")
    assert lead.intent == "SALES"


@pytest.mark.parametrize("text", ["not json", "[1,2,3]", '"string"', "", "{"])
def test_parse_rejects_garbage(text):
    with pytest.raises(ValueError):
        parse_llm_output(text)


def test_safe_default_shape():
    d = safe_default()
    assert d.intent == "UNKNOWN" and d.confidence_score == 0.0
    assert d.missing_fields == ["contact_name", "email", "company_name", "company_domain", "budget"]


def test_gemini_schema_matches_pydantic_model():
    assert set(GEMINI_RESPONSE_SCHEMA["properties"]) == set(ExtractedLead.model_fields) - {"missing_fields"}
    assert set(GEMINI_RESPONSE_SCHEMA["required"]) == set(GEMINI_RESPONSE_SCHEMA["properties"])