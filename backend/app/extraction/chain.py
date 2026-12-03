import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import ValidationError

from app.extraction.grounding import ground
from app.extraction.prompt import (
    SYSTEM_INSTRUCTION,
    build_repair_prompt,
    build_user_prompt,
)
from app.extraction.provider import LLMProvider, ProviderError, ProviderErrorKind
from app.extraction.schema import ExtractedLead, parse_llm_output, safe_default
from app.trace import TraceEvent

logger = logging.getLogger(__name__)

MIN_CALL_BUDGET_S = 3.0  # don't start an attempt with less than this left in the budget
EXCERPT_CHARS = 2000
RETRYABLE_KINDS = frozenset({ProviderErrorKind.RATE_LIMITED, ProviderErrorKind.SERVER})


@dataclass(frozen=True)
class ExtractionOutcome:
    extracted: ExtractedLead
    events: list[TraceEvent]
    used_safe_default: bool
    model_used: str | None
    attempts: int


@dataclass
class _Step:
    lead: ExtractedLead | None = None
    raw_output: str | None = None
    validation_errors: list[dict[str, str]] | None = None
    error: ProviderError | None = None

    @property
    def fatal(self) -> bool:
        return self.error is not None and self.error.fatal

    @property
    def reason(self) -> str:
        return self.error.kind.value if self.error else "validation_failed"


def _summarize(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {"field": ".".join(str(p) for p in e["loc"]) or "body", "message": e["msg"], "type": e["type"]}
        for e in exc.errors(include_input=False, include_url=False)[:10]
    ]


class ExtractionChain:
    """primary(initial) -> primary(repair, only after a *validation* failure)
    -> fallback model -> safe default. Never raises for provider/model problems."""

    def __init__(
        self,
        provider: LLMProvider,
        *,
        primary_model: str,
        fallback_model: str | None,
        call_timeout_s: float = 15.0,
        total_budget_s: float = 40.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._provider = provider
        self._primary = primary_model
        self._fallback = fallback_model
        self._call_timeout_s = call_timeout_s
        self._total_budget_s = total_budget_s
        self._clock = clock

    async def run(self, raw_text: str) -> ExtractionOutcome:
        started = self._clock()
        events: list[TraceEvent] = []
        attempts = 0
        prompt = build_user_prompt(raw_text)

        def remaining() -> float:
            return self._total_budget_s - (self._clock() - started)

        async def attempt(model: str, kind: str, attempt_prompt: str) -> _Step:
            nonlocal attempts
            attempts += 1
            timeout = min(self._call_timeout_s, max(remaining(), 0.1))
            return await self._call_and_validate(model, kind, attempt_prompt, raw_text, timeout, events)

        def finish_ok(lead: ExtractedLead, model: str) -> ExtractionOutcome:
            events.append(
                TraceEvent(
                    "EXTRACTION",
                    True,
                    {
                        "outcome": "extracted",
                        "model_used": model,
                        "used_fallback_model": model != self._primary,
                        "attempts": attempts,
                        "confidence_score": lead.confidence_score,
                    },
                )
            )
            return ExtractionOutcome(lead, events, False, model, attempts)

        def finish_default(reason: str) -> ExtractionOutcome:
            logger.warning("extraction fell back to safe default: %s", reason)
            events.append(
                TraceEvent(
                    "EXTRACTION",
                    False,
                    {"outcome": "safe_default", "reason": reason, "attempts": attempts},
                )
            )
            return ExtractionOutcome(safe_default(), events, True, None, attempts)

        # 1. primary, structured output
        step = await attempt(self._primary, "initial", prompt)
        if step.lead:
            return finish_ok(step.lead, self._primary)
        reason = step.reason
        if step.fatal:
            return finish_default(reason)

        # 1b. one same-model retry for transient overload (429/5xx). The call gate already
        #     spaces calls, so no extra sleep. Timeouts are NOT retried: they already cost 15 s.
        if step.error is not None and step.error.kind in RETRYABLE_KINDS and remaining() >= MIN_CALL_BUDGET_S:
            step = await attempt(self._primary, "retry", prompt)
            if step.lead:
                return finish_ok(step.lead, self._primary)
            reason = step.reason
            if step.fatal:
                return finish_default(reason)

        # 2. repair, only if the model answered but the answer was invalid
        if step.validation_errors is not None:
            if remaining() >= MIN_CALL_BUDGET_S:
                repair = build_repair_prompt(raw_text, step.raw_output or "", step.validation_errors)
                step = await attempt(self._primary, "repair", repair)
                if step.lead:
                    return finish_ok(step.lead, self._primary)
                reason = step.reason
                if step.fatal:
                    return finish_default(reason)
            else:
                reason = "budget_exhausted"

        # 3. fallback model (separate quota)
        if self._fallback and self._fallback != self._primary:
            if remaining() >= MIN_CALL_BUDGET_S:
                step = await attempt(self._fallback, "fallback", prompt)
                if step.lead:
                    return finish_ok(step.lead, self._fallback)
                reason = step.reason
            else:
                reason = "budget_exhausted"

        # 4. safe default
        return finish_default(reason)

    async def _call_and_validate(
        self,
        model: str,
        kind: str,
        prompt: str,
        raw_text: str,
        timeout_s: float,
        events: list[TraceEvent],
    ) -> _Step:
        t0 = self._clock()
        error: ProviderError | None = None
        output = ""
        try:
            output = await self._provider.generate(
                model=model, system=SYSTEM_INSTRUCTION, prompt=prompt, timeout_s=timeout_s
            )
        except ProviderError as exc:
            error = exc
        except Exception as exc: # noqa: BLE001  # a misbehaving provider must not break the chain
            error = ProviderError(ProviderErrorKind.UNKNOWN, type(exc).__name__)
        latency_ms = int((self._clock() - t0) * 1000)

        base = {"model": model, "kind": kind, "latency_ms": latency_ms}
        if error is not None:
            events.append(
                TraceEvent("LLM_ATTEMPT", False, {**base, "error_kind": error.kind.value, "error": error.message})
            )
            return _Step(error=error)

        events.append(
            TraceEvent(
                "LLM_ATTEMPT",
                True,
                {**base, "output_chars": len(output), "output_excerpt": output[:EXCERPT_CHARS]},
            )
        )

        try:
            lead = parse_llm_output(output)
        except ValidationError as exc:
            errors = _summarize(exc)
        except ValueError as exc:  # JSONDecodeError and "not an object"
            errors = [{"field": "body", "message": f"not a valid JSON object: {exc}"[:200], "type": "json"}]
        else:
            grounded = ground(lead, raw_text)
            events.append(
                TraceEvent(
                    "VALIDATION",
                    True,
                    {"model": model, "kind": kind, "errors": [], "grounding_fired": grounded.fired},
                )
            )
            return _Step(lead=grounded.lead)

        events.append(
            TraceEvent(
                "VALIDATION",
                False,
                {"model": model, "kind": kind, "errors": errors, "grounding_fired": []},
            )
        )
        return _Step(raw_output=output, validation_errors=errors)