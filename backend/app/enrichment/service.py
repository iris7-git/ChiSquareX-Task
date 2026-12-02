import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import lru_cache, partial
from typing import Any, Protocol

from app.config import get_settings
from app.domains import email_domain, is_free_email_domain
from app.enrichment.dns_check import DnsCheck, check_domain_mail
from app.enrichment.schema import ENRICHMENT_INTERNAL_ERROR, EnrichmentResult
from app.enrichment.website import WebsiteCheck, check_website
from app.extraction.schema import ExtractedLead
from app.trace import TraceEvent

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EnrichmentOutcome:
    result: EnrichmentResult
    events: list[TraceEvent]


class Enricher(Protocol):
    async def enrich(self, extracted: ExtractedLead) -> EnrichmentOutcome: ...


def degraded_outcome(code: str = ENRICHMENT_INTERNAL_ERROR) -> EnrichmentOutcome:
    result = EnrichmentResult(enrichment_errors=[code])
    return EnrichmentOutcome(result, [TraceEvent("ENRICHMENT", False, {"errors": [code]})])


class _TTLCache:
    def __init__(self, max_size: int = 1000):
        self._data: dict[tuple[str, str], tuple[float, Any]] = {}
        self._max = max_size

    def get(self, key: tuple[str, str]) -> Any | None:
        hit = self._data.get(key)
        if hit is None or hit[0] < time.monotonic():
            self._data.pop(key, None)
            return None
        return hit[1]

    def put(self, key: tuple[str, str], value: Any, ttl: float) -> None:
        if len(self._data) >= self._max:
            self._data.pop(next(iter(self._data)))  # evict oldest
        self._data[key] = (time.monotonic() + ttl, value)


@dataclass(frozen=True)
class _Run:
    value: Any | None
    cached: bool
    crashed: bool


class LiveEnricher:
    """Real DNS + HTTP lookups. Never raises (except cancellation): any failure becomes an
    error code in the result. Per-process TTL cache + semaphore protect outbound resources."""

    def __init__(
        self,
        *,
        mail_check: Callable[[str], Awaitable[DnsCheck]] | None = None,
        website_check: Callable[[str], Awaitable[WebsiteCheck]] | None = None,
        max_concurrency: int = 5,
        cache_ttl_s: float = 600.0,
        failure_ttl_s: float = 60.0,
    ):
        self._mail_check = mail_check or check_domain_mail
        self._website_check = website_check or check_website
        self._sem = asyncio.Semaphore(max_concurrency)
        self._cache = _TTLCache()
        self._ttl = cache_ttl_s
        self._failure_ttl = failure_ttl_s

    async def _guarded(self, kind: str, domain: str, fn: Callable[[str], Awaitable[Any]]) -> _Run:
        key = (kind, domain)
        hit = self._cache.get(key)
        if hit is not None:
            return _Run(hit, True, False)
        try:
            async with self._sem:
                value = await fn(domain)
        except Exception:
            logger.exception("enrichment %s check crashed for %s", kind, domain)
            return _Run(None, False, True)
        self._cache.put(key, value, self._failure_ttl if value.error_code else self._ttl)
        return _Run(value, False, False)

    async def enrich(self, extracted: ExtractedLead) -> EnrichmentOutcome:
        try:
            return await self._enrich(extracted)
        except Exception:
            logger.exception("enrichment crashed")
            return degraded_outcome()

    async def _enrich(self, extracted: ExtractedLead) -> EnrichmentOutcome:
        e_domain = email_domain(extracted.email) if extracted.email else None
        mail_domain = e_domain or extracted.company_domain
        site_domain = extracted.company_domain
        is_free = bool(e_domain and is_free_email_domain(e_domain))

        async def skip() -> None:
            return None

        mail_run, site_run = await asyncio.gather(
            self._guarded("mail", mail_domain, self._mail_check) if mail_domain else skip(),
            self._guarded("site", site_domain, self._website_check) if site_domain else skip(),
        )

        errors: list[str] = []
        result = EnrichmentResult(is_free_email=is_free)
        mail_detail: dict[str, Any] = {"domain": mail_domain, "skipped": None}
        site_detail: dict[str, Any] = {"domain": site_domain, "skipped": None}

        if mail_run is None:
            mail_detail["skipped"] = "no_email_or_domain"
        elif mail_run.crashed:
            errors.append(ENRICHMENT_INTERNAL_ERROR)
            mail_detail["crashed"] = True
        else:
            m: DnsCheck = mail_run.value
            result.domain_valid = m.valid
            if m.error_code:
                errors.append(m.error_code)
            mail_detail.update(m.detail, valid=m.valid, error_code=m.error_code, cached=mail_run.cached)

        if site_run is None:
            site_detail["skipped"] = "no_company_domain"
        elif site_run.crashed:
            errors.append(ENRICHMENT_INTERNAL_ERROR)
            site_detail["crashed"] = True
        else:
            w: WebsiteCheck = site_run.value
            result.website_live = w.live
            result.website_status_code = w.status_code
            result.website_title = w.title
            if w.error_code:
                errors.append(w.error_code)
            site_detail.update(w.detail, live=w.live, error_code=w.error_code, cached=site_run.cached)

        result.enrichment_errors = list(dict.fromkeys(errors))
        event = TraceEvent(
            "ENRICHMENT",
            not result.enrichment_errors,
            {
                "is_free_email": is_free,
                "mail": mail_detail,
                "website": site_detail,
                "errors": result.enrichment_errors,
            },
        )
        return EnrichmentOutcome(result, [event])


@lru_cache
def get_enricher() -> Enricher:
    """FastAPI dependency; tests override it via app.dependency_overrides."""
    s = get_settings()
    return LiveEnricher(
        mail_check=partial(check_domain_mail, lifetime=s.enrichment_dns_timeout_s),
        website_check=partial(check_website, total_timeout_s=s.enrichment_website_timeout_s),
        max_concurrency=s.enrichment_max_concurrency,
        cache_ttl_s=s.enrichment_cache_ttl_s,
    )