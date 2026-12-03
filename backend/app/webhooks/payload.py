"""Pure payload building and per-destination shaping. No I/O."""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

EVENT_BY_STATUS = {"AUTO_QUALIFIED": "lead.auto_qualified", "APPROVED": "lead.approved"}
_STATUS_WORDS = {"AUTO_QUALIFIED": "Auto-qualified", "APPROVED": "Approved"}
_CHAT_KEYS = ("lead_id", "status", "extracted", "enrichment", "routing_reason")


@dataclass(frozen=True)
class WebhookLead:
    id: uuid.UUID
    source: str
    status: str | None
    created_at: datetime
    extracted: dict[str, Any] | None
    enrichment: dict[str, Any] | None
    routing_reason: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None


def summary_text(lead: WebhookLead) -> str:
    ex = lead.extracted or {}
    conf = ex.get("confidence_score")
    pct = f"{round(conf * 100)}%" if isinstance(conf, int | float) else "n/a"
    label = _STATUS_WORDS.get(lead.status or "", lead.status or "Lead")
    text = (
        f"{label} lead: {ex.get('contact_name') or 'Unknown contact'} "
        f"({ex.get('company_name') or 'unknown company'}) · {ex.get('intent', '?')}, "
        f"{ex.get('urgency', '?')} urgency, confidence {pct} · {ex.get('email') or 'no email'}"
    )
    return text[:300]


def build_payload(lead: WebhookLead, *, event: str, delivery_id: uuid.UUID) -> dict[str, Any]:
    """The spec's structured lead JSON plus a small envelope. Keys are always present
    (null when unknown) so receivers can rely on a stable schema."""
    return {
        "event": event,
        "delivery_id": str(delivery_id),
        "lead_id": str(lead.id),
        "status": lead.status,
        "source": lead.source,
        "received_at": lead.created_at.isoformat(),
        "extracted": lead.extracted,
        "enrichment": lead.enrichment,
        "routing_reason": lead.routing_reason,
        "reviewed_by": lead.reviewed_by,
        "reviewed_at": lead.reviewed_at.isoformat() if lead.reviewed_at else None,
        "review_note": lead.review_note,
        "text": summary_text(lead),
    }


def _message(payload: dict[str, Any], limit: int) -> str:
    head = str(payload.get("text") or payload.get("event"))
    if "lead_id" not in payload:  # e.g. the test event: text only
        return head[:limit]
    blob = json.dumps({k: payload.get(k) for k in _CHAT_KEYS}, ensure_ascii=False, indent=2)
    full = f"{head}\n```json\n{blob.replace('```', chr(39) * 3)}\n```"  # data must not break the fence
    if len(full) <= limit:
        return full
    return f"{head}\n(Full lead JSON omitted: too long for chat. Open the dashboard.)"[:limit]


def _host_is(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def shape_for_host(host: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Chat services get a human message that embeds the lead JSON; everything else gets the
    full structured payload. Google Chat rejects unknown JSON fields, so it gets text only."""
    host = host.lower()
    if _host_is(host, "discord.com") or _host_is(host, "discordapp.com"):
        return {"content": _message(payload, 2000)}  # Discord's hard limit
    if _host_is(host, "slack.com"):
        return {"text": _message(payload, 3500)}
    if host == "chat.googleapis.com":
        return {"text": str(payload.get("text") or payload.get("event"))[:4000]}
    return payload


def build_test_payload(host: str) -> dict[str, Any]:
    base = {
        "event": "webhook.test",
        "text": "Test event from Lead Intake & Triage: your webhook is reachable.",
        "sent_at": datetime.now(UTC).isoformat(),
    }
    return shape_for_host(host, base)