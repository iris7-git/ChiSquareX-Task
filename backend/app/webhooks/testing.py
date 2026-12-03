import uuid
from typing import Any

from app.webhooks.sender import SendOutcome
from app.webhooks.service import DeliveryResult, TestResult


def ok_outcome(status: int = 200) -> SendOutcome:
    return SendOutcome(True, status, None, "ok", 12, False)


def fail_outcome(code: str = "WEBHOOK_HTTP_5XX", status: int | None = 500, transient: bool = True) -> SendOutcome:
    return SendOutcome(False, status, code, "boom", 12, transient)


def static_url(url: str | None):
    async def _load() -> str | None:
        return url

    return _load


class ScriptedSender:
    """Plays back outcomes (default: success) and records every call."""

    def __init__(self, script: list[Any] | None = None):
        self._script = list(script or [])
        self.calls: list[dict[str, Any]] = []

    def push(self, *items: Any) -> None:
        self._script.extend(items)

    async def send(self, url: str, body: dict[str, Any], headers: dict[str, str], timeout_s: float) -> SendOutcome:
        self.calls.append({"url": url, "body": body, "headers": headers})
        if self._script:
            item = self._script.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item
        return ok_outcome()


class NullWebhooks:
    """Default for API/pipeline tests: records requested deliveries, touches no DB or network."""

    def __init__(self) -> None:
        self.calls: list[tuple[uuid.UUID, str, str]] = []

    async def deliver(self, lead_id: uuid.UUID, *, event: str, trigger: str) -> DeliveryResult:
        self.calls.append((lead_id, event, trigger))
        return DeliveryResult(True, False, 1, 200, None)

    async def send_test(self) -> TestResult | None:
        return None