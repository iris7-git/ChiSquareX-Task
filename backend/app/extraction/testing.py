"""Test doubles for the LLM provider. Used to inject failures (bad JSON, timeouts, 429s)."""

import json
from typing import Any

from app.extraction.provider import ProviderError, ProviderErrorKind


def valid_payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "contact_name": "Neha",
        "email": None,
        "company_name": "FreightPulse",
        "company_domain": None,
        "intent": "SALES",
        "urgency": "MEDIUM",
        "budget": None,
        "summary": "Wants a call about automating manual WhatsApp orders.",
        "confidence_score": 0.9,
    }
    base.update(overrides)
    return base


def valid_json(**overrides: Any) -> str:
    return json.dumps(valid_payload(**overrides))


class ScriptedProvider:
    """Plays back a script: str -> returned, BaseException -> raised, callable -> called."""

    def __init__(self, script: list[Any]):
        self._script = list(script)
        self.calls: list[dict[str, Any]] = []

    async def generate(self, *, model: str, system: str, prompt: str, timeout_s: float) -> str:
        self.calls.append({"model": model, "prompt": prompt, "timeout_s": timeout_s})
        if not self._script:
            raise ProviderError(ProviderErrorKind.SERVER, "script exhausted")
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        if callable(item):
            return item()
        return item


class AlwaysValidProvider(ScriptedProvider):
    """Default for API/DB tests so they never spend Gemini quota."""

    def __init__(self) -> None:
        super().__init__([])

    async def generate(self, *, model: str, system: str, prompt: str, timeout_s: float) -> str:
        self.calls.append({"model": model, "prompt": prompt, "timeout_s": timeout_s})
        return valid_json()