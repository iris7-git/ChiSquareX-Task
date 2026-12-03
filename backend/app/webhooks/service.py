import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol
from urllib.parse import urlsplit

from app.config import get_settings
from app.db import SessionLocal
from app.models import Lead, PipelineEvent, WebhookDelivery
from app.services.settings import load_webhook_url
from app.webhooks.payload import (
    WebhookLead,
    build_payload,
    build_test_payload,
    shape_for_host,
)
from app.webhooks.sender import HttpSender, SendOutcome, WebhookSender

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 2  # one automatic retry, for transient failures only


@dataclass(frozen=True)
class DeliveryResult:
    ok: bool
    skipped: bool
    attempts: int
    status_code: int | None
    error_code: str | None


@dataclass(frozen=True)
class TestResult:
    ok: bool
    status_code: int | None
    error_code: str | None
    response_snippet: str | None
    duration_ms: int
    target: str


class Webhooks(Protocol):
    async def deliver(self, lead_id: uuid.UUID, *, event: str, trigger: str) -> DeliveryResult: ...
    async def send_test(self) -> TestResult | None: ...


def display_url(url: str) -> str:
    """Scheme + host only. Discord/Slack URLs carry a secret token in the path: never store it."""
    p = urlsplit(url)
    return f"{p.scheme}://{p.hostname or ''}"[:255]


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


class WebhookService:
    def __init__(
        self,
        sender: WebhookSender,
        *,
        url_loader: Callable[[], Awaitable[str | None]] = load_webhook_url,
        timeout_s: float = 8.0,
        retry_delay_s: float = 2.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._sender = sender
        self._url_loader = url_loader
        self._timeout_s = timeout_s
        self._retry_delay_s = retry_delay_s
        self._sleep = sleep

    async def deliver(self, lead_id: uuid.UUID, *, event: str, trigger: str) -> DeliveryResult:
        """Never raises (except cancellation). Every attempt is logged; failures are visible."""
        try:
            return await self._deliver(lead_id, event=event, trigger=trigger)
        except Exception:
            logger.exception("webhook delivery crashed for lead %s", lead_id)
            try:
                await self._trace(lead_id, False, {"outcome": "internal_error", "event": event, "trigger": trigger})
            except Exception:
                logger.exception("could not record webhook crash for lead %s", lead_id)
            return DeliveryResult(False, False, 0, None, "WEBHOOK_INTERNAL_ERROR")

    async def _deliver(self, lead_id: uuid.UUID, *, event: str, trigger: str) -> DeliveryResult:
        url = await self._url_loader()
        if not url:
            await self._trace(
                lead_id, False,
                {"outcome": "skipped", "reason": "no_webhook_url_configured", "event": event, "trigger": trigger},
            )
            return DeliveryResult(False, True, 0, None, "NO_WEBHOOK_URL")
        lead = await self._load_lead(lead_id)
        if lead is None:
            return DeliveryResult(False, True, 0, None, "LEAD_NOT_FOUND")

        delivery_id = uuid.uuid4()
        body = shape_for_host(_host(url), build_payload(lead, event=event, delivery_id=delivery_id))
        headers = {"X-Lead-Event": event, "X-Delivery-Id": str(delivery_id)}
        target = display_url(url)

        attempt = 1
        while True:
            outcome = await self._sender.send(url, body, headers, self._timeout_s)
            await self._record(lead_id, delivery_id, event, trigger, attempt, target, outcome)
            if outcome.ok or not outcome.transient or attempt >= MAX_ATTEMPTS:
                break
            attempt += 1
            await self._sleep(self._retry_delay_s)

        await self._trace(
            lead_id, outcome.ok,
            {
                "outcome": "delivered" if outcome.ok else "failed",
                "event": event, "trigger": trigger, "attempts": attempt,
                "status_code": outcome.status_code, "error_code": outcome.error_code,
                "target": target, "delivery_id": str(delivery_id),
            },
        )
        return DeliveryResult(outcome.ok, False, attempt, outcome.status_code, outcome.error_code)

    async def send_test(self) -> TestResult | None:
        url = await self._url_loader()
        if not url:
            return None
        target = display_url(url)
        try:
            outcome = await self._sender.send(
                url, build_test_payload(_host(url)), {"X-Lead-Event": "webhook.test"}, self._timeout_s
            )
        except Exception:
            logger.exception("webhook test crashed")
            return TestResult(False, None, "WEBHOOK_INTERNAL_ERROR", None, 0, target)
        return TestResult(
            outcome.ok, outcome.status_code, outcome.error_code, outcome.response_snippet,
            outcome.duration_ms, target,
        )

    async def _load_lead(self, lead_id: uuid.UUID) -> WebhookLead | None:
        async with SessionLocal() as s:  # fresh session: never a stale identity-map row
            lead = await s.get(Lead, lead_id)
            if lead is None:
                return None
            return WebhookLead(
                id=lead.id, source=lead.source, status=lead.status, created_at=lead.created_at,
                extracted=lead.extracted, enrichment=lead.enrichment, routing_reason=lead.routing_reason,
                reviewed_by=lead.reviewed_by, reviewed_at=lead.reviewed_at, review_note=lead.review_note,
            )

    async def _record(
        self, lead_id: uuid.UUID, delivery_id: uuid.UUID, event: str, trigger: str,
        attempt: int, target: str, outcome: SendOutcome,
    ) -> None:
        async with SessionLocal() as s:  # committed per attempt, so the log survives a later crash
            s.add(
                WebhookDelivery(
                    lead_id=lead_id, delivery_id=delivery_id, event=event, trigger=trigger,
                    attempt=attempt, url_display=target,
                    status="SUCCESS" if outcome.ok else "FAILED",
                    status_code=outcome.status_code, error_code=outcome.error_code,
                    response_snippet=outcome.response_snippet, duration_ms=outcome.duration_ms,
                )
            )
            await s.commit()

    async def _trace(self, lead_id: uuid.UUID, ok: bool, detail: dict) -> None:
        async with SessionLocal() as s:
            s.add(PipelineEvent(lead_id=lead_id, stage="WEBHOOK", ok=ok, detail=detail))
            await s.commit()


@lru_cache
def get_webhook_service() -> Webhooks:
    """FastAPI dependency; tests override it via app.dependency_overrides."""
    s = get_settings()
    return WebhookService(
        HttpSender(user_agent=s.enrichment_user_agent),
        timeout_s=s.webhook_timeout_s,
        retry_delay_s=s.webhook_retry_delay_s,
    )