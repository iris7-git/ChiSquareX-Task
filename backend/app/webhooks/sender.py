"""The only place that performs the outbound POST. All traffic goes through the SSRF guard."""

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.enrichment.ssrf import (
    DEFAULT_USER_AGENT,
    FetchError,
    FetchResult,
    Resolver,
    UnsafeTargetError,
    default_resolver,
    safe_request,
)

_KIND_TO_ERROR = {
    "timeout": ("WEBHOOK_TIMEOUT", True),
    "dns": ("WEBHOOK_DNS_ERROR", False),
    "connect": ("WEBHOOK_CONNECT_ERROR", True),
    "tls": ("WEBHOOK_TLS_ERROR", False),
    "too_many_redirects": ("WEBHOOK_REDIRECT", False),
    "other": ("WEBHOOK_ERROR", True),
}
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")


@dataclass(frozen=True)
class SendOutcome:
    ok: bool
    status_code: int | None
    error_code: str | None
    response_snippet: str | None
    duration_ms: int
    transient: bool  # worth an automatic retry


class WebhookSender(Protocol):
    async def send(
        self, url: str, body: dict[str, Any], headers: dict[str, str], timeout_s: float
    ) -> SendOutcome: ...


def _snippet(body: bytes) -> str | None:
    text = " ".join(_CONTROL_RE.sub(" ", body.decode("utf-8", errors="replace")).split())
    return text[:300] or None


def _classify(res: FetchResult, duration_ms: int) -> SendOutcome:
    code, snippet = res.status_code, _snippet(res.body)
    if 200 <= code < 300:
        return SendOutcome(True, code, None, snippet, duration_ms, False)
    if code == 429:
        return SendOutcome(False, code, "WEBHOOK_RATE_LIMITED", snippet, duration_ms, True)
    if code >= 500:
        return SendOutcome(False, code, "WEBHOOK_HTTP_5XX", snippet, duration_ms, True)
    if 300 <= code < 400:  # we deliberately do not follow redirects for a POST
        return SendOutcome(False, code, "WEBHOOK_REDIRECT", snippet, duration_ms, False)
    return SendOutcome(False, code, "WEBHOOK_HTTP_4XX", snippet, duration_ms, code == 408)


class HttpSender:
    def __init__(
        self,
        *,
        resolver: Resolver = default_resolver,
        transport: httpx.AsyncBaseTransport | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
    ):
        self._resolver = resolver
        self._transport = transport
        self._user_agent = user_agent

    async def send(
        self, url: str, body: dict[str, Any], headers: dict[str, str], timeout_s: float
    ) -> SendOutcome:
        started = time.monotonic()

        def ms() -> int:
            return int((time.monotonic() - started) * 1000)

        payload = json.dumps(body, ensure_ascii=False, separators=(",", ":"), default=str).encode()
        try:
            res = await safe_request(
                url,
                method="POST",
                headers={"Content-Type": "application/json", "Accept": "application/json", **headers},
                body=payload,
                timeout_s=timeout_s,
                max_bytes=2048,
                follow_redirects=False,
                resolver=self._resolver,
                transport=self._transport,
                user_agent=self._user_agent,
            )
        except UnsafeTargetError:
            return SendOutcome(False, None, "WEBHOOK_BLOCKED_UNSAFE_TARGET", None, ms(), False)
        except FetchError as exc:
            code, transient = _KIND_TO_ERROR.get(exc.kind, ("WEBHOOK_ERROR", True))
            return SendOutcome(False, None, code, None, ms(), transient)
        return _classify(res, ms())