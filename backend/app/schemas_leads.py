from datetime import datetime
from typing import Any

from pydantic import BaseModel


class LeadListItem(BaseModel):
    id: str
    created_at: datetime
    source: str
    status: str | None
    pipeline_state: str
    intent: str | None = None
    urgency: str | None = None
    confidence_score: float | None = None
    contact_name: str | None = None
    email: str | None = None
    company_name: str | None = None
    summary: str | None = None
    routing_reason: str | None = None


class LeadList(BaseModel):
    items: list[LeadListItem]
    next_cursor: str | None
    counts: dict[str, int]  # ALL + one per status; independent of the active filter


class TraceEventOut(BaseModel):
    id: int
    stage: str
    ok: bool
    detail: dict[str, Any] | None
    created_at: datetime

class DeliveryOut(BaseModel):
    id: int
    delivery_id: str
    event: str
    trigger: str
    attempt: int
    url_display: str
    status: str
    status_code: int | None
    error_code: str | None
    response_snippet: str | None
    duration_ms: int
    created_at: datetime

class LeadDetail(BaseModel):
    id: str
    created_at: datetime
    updated_at: datetime
    source: str
    external_id: str | None
    raw_text: str
    status: str | None
    pipeline_state: str
    extracted: dict[str, Any] | None
    enrichment: dict[str, Any] | None
    confidence_score: float | None
    routing_reason: str | None
    # add inside LeadDetail (before `events`):
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None
    deliveries: list[DeliveryOut]
    events: list[TraceEventOut]

