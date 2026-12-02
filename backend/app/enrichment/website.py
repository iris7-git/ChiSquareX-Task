import asyncio
import html
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.config import get_settings
from app.enrichment.schema import (
    WEBSITE_BLOCKED_UNSAFE_TARGET,
    WEBSITE_CONNECT_ERROR,
    WEBSITE_DNS_ERROR,
    WEBSITE_ERROR,
    WEBSITE_HTTP_4XX,
    WEBSITE_HTTP_5XX,
    WEBSITE_TIMEOUT,
    WEBSITE_TLS_ERROR,
    WEBSITE_TOO_MANY_REDIRECTS,
)
from app.enrichment.ssrf import FetchError, FetchResult, UnsafeTargetError, safe_request

MIN_ATTEMPT_S = 0.2
WEBSITE_MAX_BYTES = 64 * 1024
# A site that answers 401/403/429 is real, just guarded against bots.
LIVE_STATUSES_ABOVE_400 = frozenset({401, 403, 429})
_TITLE_RE = re.compile(rb"<title[^>]*>(.*?)</title\s*>", re.IGNORECASE | re.DOTALL)
_CODE_FOR_KIND = {
    "timeout": WEBSITE_TIMEOUT,
    "dns": WEBSITE_DNS_ERROR,
    "connect": WEBSITE_CONNECT_ERROR,
    "tls": WEBSITE_TLS_ERROR,
    "too_many_redirects": WEBSITE_TOO_MANY_REDIRECTS,
}

Fetch = Callable[..., Awaitable[FetchResult]]


@dataclass(frozen=True)
class WebsiteCheck:
    live: bool
    status_code: int | None
    title: str | None
    error_code: str | None
    detail: dict[str, Any] = field(default_factory=dict)


def extract_title(body: bytes, content_type: str | None) -> str | None:
    if content_type and not any(t in content_type.lower() for t in ("html", "xml")):
        return None
    m = _TITLE_RE.search(body)
    if not m:
        return None
    charset = "utf-8"
    if content_type and (cm := re.search(r"charset=([\w.-]+)", content_type, re.IGNORECASE)):
        charset = cm.group(1)
    try:
        text = m.group(1).decode(charset, errors="replace")
    except LookupError:
        text = m.group(1).decode("utf-8", errors="replace")
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", html.unescape(text))
    return " ".join(text.split())[:200] or None


def _candidate_urls(domain: str) -> list[str]:
    return [f"https://{domain}/", f"http://{domain}/", f"https://www.{domain}/"]


async def _default_fetch(url: str, *, timeout_s: float) -> FetchResult:
    return await safe_request(
        url,
        timeout_s=timeout_s,
        max_bytes=WEBSITE_MAX_BYTES,
        user_agent=get_settings().enrichment_user_agent,
    )


def _failure(code: str, attempts: list[dict[str, Any]]) -> WebsiteCheck:
    return WebsiteCheck(False, None, None, code, {"attempts": attempts})


async def check_website(
    domain: str, *, fetch: Fetch = _default_fetch, total_timeout_s: float = 5.0
) -> WebsiteCheck:
    """Live GET against the company domain. One wall-clock budget for all attempts."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + total_timeout_s
    attempts: list[dict[str, Any]] = []
    last_code = WEBSITE_TIMEOUT

    for url in _candidate_urls(domain):
        remaining = deadline - loop.time()
        if remaining < MIN_ATTEMPT_S:
            last_code = WEBSITE_TIMEOUT
            break
        try:
            async with asyncio.timeout(remaining):
                result = await fetch(url, timeout_s=remaining)
        except UnsafeTargetError as exc:
            attempts.append({"url": url, "outcome": "blocked", "reason": exc.reason})
            return _failure(WEBSITE_BLOCKED_UNSAFE_TARGET, attempts)  # never try variants
        except FetchError as exc:
            attempts.append({"url": url, "outcome": exc.kind})
            last_code = _CODE_FOR_KIND.get(exc.kind, WEBSITE_ERROR)
            if exc.kind == "too_many_redirects":
                break
            continue
        except TimeoutError:
            attempts.append({"url": url, "outcome": "timeout"})
            last_code = WEBSITE_TIMEOUT
            break

        status = result.status_code
        live = status < 400 or status in LIVE_STATUSES_ABOVE_400
        code = None if live else (WEBSITE_HTTP_4XX if status < 500 else WEBSITE_HTTP_5XX)
        attempts.append(
            {
                "url": url,
                "outcome": "response",
                "status": status,
                "hops": result.hops,
                "truncated": result.truncated,
                "final_url": result.final_url,
            }
        )
        return WebsiteCheck(
            live, status, extract_title(result.body, result.content_type), code,
            {"attempts": attempts},
        )

    return _failure(last_code, attempts)