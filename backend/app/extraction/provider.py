import asyncio
import logging
from contextlib import asynccontextmanager
from enum import StrEnum
from functools import lru_cache
from typing import Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import get_settings
from app.extraction.schema import GEMINI_RESPONSE_SCHEMA

logger = logging.getLogger(__name__)


class ProviderErrorKind(StrEnum):
    TIMEOUT = "TIMEOUT"
    RATE_LIMITED = "RATE_LIMITED"
    SERVER = "SERVER"
    NETWORK = "NETWORK"
    MODEL_NOT_FOUND = "MODEL_NOT_FOUND"  # per-model: the other model may still work
    AUTH_OR_CONFIG = "AUTH_OR_CONFIG"  # bad/missing key or bad request: retrying is pointless
    BLOCKED_OR_EMPTY = "BLOCKED_OR_EMPTY"
    UNKNOWN = "UNKNOWN"


class ProviderError(Exception):
    def __init__(self, kind: ProviderErrorKind, message: str = ""):
        super().__init__(f"{kind.value}: {message}")
        self.kind = kind
        self.message = message

    @property
    def fatal(self) -> bool:
        return self.kind is ProviderErrorKind.AUTH_OR_CONFIG


class LLMProvider(Protocol):
    async def generate(self, *, model: str, system: str, prompt: str, timeout_s: float) -> str:
        """Return raw model text or raise ProviderError. Never returns None."""
        ...


class CallGate:
    """Process-wide throttle: at most N calls in flight and at least `min_interval_s`
    between call starts. Protects the free-tier RPM across all channels."""

    def __init__(self, max_concurrency: int, min_interval_s: float):
        self._sem = asyncio.Semaphore(max_concurrency)
        self._lock = asyncio.Lock()
        self._interval = min_interval_s
        self._next_start = 0.0

    @asynccontextmanager
    async def slot(self):
        async with self._sem:
            async with self._lock:
                now = asyncio.get_running_loop().time()
                start_at = max(now, self._next_start)
                self._next_start = start_at + self._interval
            if start_at > now:
                await asyncio.sleep(start_at - now)
            yield


def _classify(exc: genai_errors.APIError, api_key: str) -> ProviderError:
    code = getattr(exc, "code", None)
    msg = str(getattr(exc, "message", "") or "")[:300]
    if api_key:
        msg = msg.replace(api_key, "***")  # belt and braces: the key must never reach the trace
    if code == 429:
        kind = ProviderErrorKind.RATE_LIMITED
    elif code in (408, 504):
        kind = ProviderErrorKind.TIMEOUT
    elif isinstance(code, int) and code >= 500:
        kind = ProviderErrorKind.SERVER
    elif code == 404:
        kind = ProviderErrorKind.MODEL_NOT_FOUND
    elif code in (400, 401, 403):  # Gemini reports an invalid API key as 400
        kind = ProviderErrorKind.AUTH_OR_CONFIG
    else:
        kind = ProviderErrorKind.UNKNOWN
    return ProviderError(kind, f"HTTP {code}: {msg}")


class GeminiProvider:
    def __init__(self, *, api_key: str, gate: CallGate, thinking_budget: int | None = None):
        self._api_key = api_key
        self._gate = gate
        self._thinking_budget = thinking_budget
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        if self._client is None:
            self._client = genai.Client(api_key=self._api_key)
        return self._client

    async def generate(self, *, model: str, system: str, prompt: str, timeout_s: float) -> str:
        if not self._api_key:
            raise ProviderError(ProviderErrorKind.AUTH_OR_CONFIG, "GEMINI_API_KEY is not configured")

        extra = {}
        if self._thinking_budget is not None:
            extra["thinking_config"] = types.ThinkingConfig(thinking_budget=self._thinking_budget)
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=GEMINI_RESPONSE_SCHEMA,
            temperature=0.0,
            max_output_tokens=4096,  # headroom: thinking tokens count against this on 2.5 models
            **extra,
        )

        async with self._gate.slot():
            try:
                resp = await asyncio.wait_for(
                    self._get_client().aio.models.generate_content(
                        model=model, contents=prompt, config=config
                    ),
                    timeout=timeout_s,
                )
            except TimeoutError:
                raise ProviderError(ProviderErrorKind.TIMEOUT, f"no response in {timeout_s:.0f}s") from None
            except genai_errors.APIError as exc:
                raise _classify(exc, self._api_key) from None
            except Exception as exc: # noqa: BLE001  # connection resets, DNS, SDK internals
                raise ProviderError(ProviderErrorKind.NETWORK, type(exc).__name__) from None

        try:
            text = resp.text
        except Exception: # noqa: BLE001
            text = None
        if not text or not text.strip():
            raise ProviderError(ProviderErrorKind.BLOCKED_OR_EMPTY, "model returned no text")
        return text


@lru_cache
def get_llm_provider() -> LLMProvider:
    """FastAPI dependency; tests override it via app.dependency_overrides."""
    s = get_settings()
    gate = CallGate(s.gemini_max_concurrency, s.gemini_min_interval_s)
    return GeminiProvider(
        api_key=s.gemini_api_key.get_secret_value(),
        gate=gate,
        thinking_budget=s.gemini_thinking_budget,
    )