import uuid
from datetime import UTC, datetime

import pytest

from app.webhooks.payload import (
    WebhookLead,
    build_payload,
    build_test_payload,
    shape_for_host,
    summary_text,
)

LID = uuid.UUID("11111111-1111-1111-1111-111111111111")
DID = uuid.UUID("22222222-2222-2222-2222-222222222222")


def lead(**o):
    base = {
        "id": LID, "source": "email", "status": "AUTO_QUALIFIED",
        "created_at": datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
        "extracted": {"contact_name": "Neha", "email": "neha@freightpulse.com", "company_name": "FreightPulse",
                   "intent": "SALES", "urgency": "HIGH", "confidence_score": 0.92, "summary": "wants a call"},
        "enrichment": {"domain_valid": True}, "routing_reason": "Auto-qualified: ...",
        "reviewed_by": None, "reviewed_at": None, "review_note": None,
    }
    base.update(o)
    return WebhookLead(**base)


def payload(**o):
    return build_payload(lead(**o), event="lead.auto_qualified", delivery_id=DID)


def test_payload_has_the_spec_data_plus_envelope_with_stable_keys():
    p = payload()
    assert set(p) == {
        "event", "delivery_id", "lead_id", "status", "source", "received_at", "extracted", "enrichment",
        "routing_reason", "reviewed_by", "reviewed_at", "review_note", "text",
    }
    assert p["event"] == "lead.auto_qualified" and p["delivery_id"] == str(DID) and p["lead_id"] == str(LID)
    assert p["extracted"]["email"] == "neha@freightpulse.com" and p["reviewed_by"] is None


def test_review_fields_flow_into_the_payload():
    p = payload(status="APPROVED", reviewed_by="Asha", reviewed_at=datetime(2026, 12, 3, 11, tzinfo=UTC), review_note="ok")
    assert (p["reviewed_by"], p["review_note"], p["status"]) == ("Asha", "ok", "APPROVED")
    assert p["reviewed_at"].startswith("2026-12-03T11")


def test_summary_is_human_readable_and_survives_missing_data():
    assert "Neha" in summary_text(lead()) and "92%" in summary_text(lead())
    assert "Unknown contact" in summary_text(lead(extracted=None))


def test_generic_hosts_get_the_full_structured_payload():
    p = payload()
    assert shape_for_host("webhook.site", p) is p


@pytest.mark.parametrize("host", ["discord.com", "canary.discord.com", "discordapp.com"])
def test_discord_gets_content_with_embedded_json_within_the_limit(host):
    body = shape_for_host(host, payload())
    assert set(body) == {"content"} and len(body["content"]) <= 2000
    assert "```json" in body["content"] and str(LID) in body["content"]


def test_slack_gets_text_and_google_chat_gets_plain_text_only():
    assert set(shape_for_host("hooks.slack.com", payload())) == {"text"}
    gchat = shape_for_host("chat.googleapis.com", payload())
    assert set(gchat) == {"text"} and "```" not in gchat["text"]


def test_lookalike_hosts_are_not_treated_as_chat_services():
    p = payload()
    assert shape_for_host("evil-discord.com.attacker.io", p) is p
    assert shape_for_host("notslack.com", p) is p


def test_oversized_json_falls_back_to_a_note_within_the_limit():
    big = lead(extracted={**lead().extracted, "junk": "a" * 5000})
    body = shape_for_host("discord.com", build_payload(big, event="lead.auto_qualified", delivery_id=DID))
    assert len(body["content"]) <= 2000 and "omitted" in body["content"] and "```json" not in body["content"]


def test_backticks_in_lead_data_cannot_break_the_code_fence():
    evil = lead(extracted={**lead().extracted, "summary": "```evil``` @everyone"})
    content = shape_for_host("discord.com", build_payload(evil, event="e", delivery_id=DID))["content"]
    assert content.count("```") == 2


def test_test_event_is_shaped_per_destination():
    assert build_test_payload("webhook.site")["event"] == "webhook.test"
    assert "content" in build_test_payload("discord.com") and "lead_id" not in build_test_payload("discord.com")["content"]
    assert set(build_test_payload("hooks.slack.com")) == {"text"}