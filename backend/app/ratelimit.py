import ipaddress
import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


@dataclass(frozen=True)
class Rule:
    name: str
    limit: int
    window_s: float


SUBMIT = Rule("submit", 20, 60)
BATCH = Rule("batch", 3, 600)
ACTION = Rule("action", 30, 60)
EXPORT = Rule("export", 10, 60)


def match_rule(method: str, path: str) -> Rule | None:
    path = path.rstrip("/")
    if method == "GET":
        return EXPORT if path == "/api/leads/export.csv" else None
    if method not in ("POST", "PUT", "PATCH"):
        return None
    if method == "POST" and path in ("/api/ingest", "/api/leads"):
        return SUBMIT
    if method == "POST" and path == "/api/batches":
        return BATCH
    if path.startswith(("/api/leads/", "/api/settings")):
        return ACTION
    return None


class RateLimiter:
    """Sliding-window log, in memory. No lock needed: hit() never awaits."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, max_keys: int = 10_000):
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[tuple[str, str], tuple[float, deque[float]]] = {}

    def hit(self, client: str, rule: Rule) -> int:
        """Record a request. Returns 0 if allowed, else seconds to wait."""
        now = self._clock()
        key = (client, rule.name)
        if key not in self._hits and len(self._hits) >= self._max_keys:
            self._evict(now)
        _, log = self._hits.get(key, (0.0, deque()))
        while log and log[0] <= now - rule.window_s:
            log.popleft()
        if len(log) >= rule.limit:
            return max(1, math.ceil(log[0] + rule.window_s - now))
        log.append(now)
        self._hits[key] = (now + rule.window_s, log)
        return 0

    def _evict(self, now: float) -> None:
        for key in [k for k, (expires, _) in self._hits.items() if expires <= now]:
            del self._hits[key]
        if len(self._hits) >= self._max_keys:  # still full: drop the oldest key
            del self._hits[next(iter(self._hits))]


def client_key(request: Request, trusted_header: str) -> str:
    raw = request.headers.get(trusted_header, "") if trusted_header else ""
    fallback = request.client.host if request.client else "unknown"
    try:
        ip = ipaddress.ip_address(raw.strip() or fallback)
    except ValueError:
        return fallback
    if ip.version == 6:  # one user usually controls a whole /64
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


class RateLimitMiddleware:
    def __init__(
        self, app: ASGIApp, *, limiter: RateLimiter, enabled: Callable[[], bool],
        client_ip_header: str = "",
    ):
        self.app = app
        self.limiter = limiter
        self.enabled = enabled
        self.header = client_ip_header

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and self.enabled():
            rule = match_rule(scope["method"], scope["path"])
            if rule:
                wait = self.limiter.hit(client_key(Request(scope), self.header), rule)
                if wait:
                    response = JSONResponse(
                        {"error": "rate_limited",
                         "message": f"Too many requests. Try again in {wait} seconds."},
                        status_code=429,
                        headers={"Retry-After": str(wait)},
                    )
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)