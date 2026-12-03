import pytest

from app.extraction.chain import ExtractionChain
from app.extraction.prompt import REPAIR_MARKER
from app.extraction.provider import ProviderError, ProviderErrorKind
from app.extraction.testing import ScriptedProvider, valid_json

P, F = "primary-m", "fallback-m"
TEXT = "Hi, Neha from FreightPulse here"


def _chain(provider, **kw):
    return ExtractionChain(provider, primary_model=P, fallback_model=F, **kw)


def _stages(outcome):
    return [e.stage for e in outcome.events]


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, s):
        self.now += s


async def test_happy_path_single_call():
    prov = ScriptedProvider([valid_json()])
    out = await _chain(prov).run(TEXT)
    assert not out.used_safe_default and out.model_used == P and out.attempts == 1
    assert len(prov.calls) == 1
    assert _stages(out) == ["LLM_ATTEMPT", "VALIDATION", "EXTRACTION"]


async def test_malformed_json_triggers_repair_on_same_model():
    prov = ScriptedProvider(["{not json", valid_json()])
    out = await _chain(prov).run(TEXT)
    assert [c["model"] for c in prov.calls] == [P, P]
    assert REPAIR_MARKER in prov.calls[1]["prompt"]
    assert out.model_used == P and not out.used_safe_default


async def test_unknown_enum_is_a_validation_failure_then_repaired():
    prov = ScriptedProvider([valid_json(intent="HOT_LEAD"), valid_json()])
    out = await _chain(prov).run(TEXT)
    first_validation = next(e for e in out.events if e.stage == "VALIDATION")
    assert first_validation.ok is False
    assert first_validation.detail["errors"][0]["field"] == "intent"
    assert len(prov.calls) == 2 and not out.used_safe_default


async def test_failed_repair_falls_back_to_second_model():
    prov = ScriptedProvider(["bad", "still bad", valid_json()])
    out = await _chain(prov).run(TEXT)
    assert [c["model"] for c in prov.calls] == [P, P, F]
    assert out.model_used == F and not out.used_safe_default


# @pytest.mark.parametrize(
#     "kind",
#     [
#         ProviderErrorKind.TIMEOUT,
#         ProviderErrorKind.RATE_LIMITED,
#         ProviderErrorKind.SERVER,
#         ProviderErrorKind.NETWORK,
#         ProviderErrorKind.BLOCKED_OR_EMPTY,
#         ProviderErrorKind.MODEL_NOT_FOUND,
#     ],
# )
@pytest.mark.parametrize(
    "kind",
    [
        ProviderErrorKind.TIMEOUT,
        ProviderErrorKind.NETWORK,
        ProviderErrorKind.BLOCKED_OR_EMPTY,
        ProviderErrorKind.MODEL_NOT_FOUND,
    ],
)
async def test_other_transport_failures_skip_repair_and_retry_and_use_fallback(kind):
    prov = ScriptedProvider([ProviderError(kind, "x"), valid_json()])
    out = await _chain(prov).run(TEXT)
    assert [c["model"] for c in prov.calls] == [P, F]
    assert out.model_used == F


@pytest.mark.parametrize("kind", [ProviderErrorKind.RATE_LIMITED, ProviderErrorKind.SERVER])
async def test_overload_gets_one_same_model_retry_before_the_fallback(kind):
    prov = ScriptedProvider([ProviderError(kind, "x"), valid_json()])
    out = await _chain(prov).run(TEXT)
    assert [c["model"] for c in prov.calls] == [P, P]
    assert out.model_used == P and out.attempts == 2 and not out.used_safe_default
    kinds = [e.detail["kind"] for e in out.events if e.stage == "LLM_ATTEMPT"]
    assert kinds == ["initial", "retry"]


async def test_overload_twice_then_the_fallback_model():
    err = ProviderError(ProviderErrorKind.RATE_LIMITED, "x")
    prov = ScriptedProvider([err, err, valid_json()])
    out = await _chain(prov).run(TEXT)
    assert [c["model"] for c in prov.calls] == [P, P, F] and out.model_used == F


async def test_retry_is_skipped_when_the_budget_is_nearly_gone():
    clock = FakeClock()

    def slow_overload():
        clock.advance(38)
        raise ProviderError(ProviderErrorKind.SERVER, "overloaded")

    prov = ScriptedProvider([slow_overload, valid_json(), valid_json()])
    out = await _chain(prov, total_budget_s=40, clock=clock).run(TEXT)
    assert len(prov.calls) == 1 and out.used_safe_default
    assert out.events[-1].detail["reason"] == "budget_exhausted"


async def test_unexpected_exception_from_provider_is_contained():
    prov = ScriptedProvider([RuntimeError("boom"), valid_json()])
    out = await _chain(prov).run(TEXT)
    assert out.model_used == F


async def test_fatal_auth_error_stops_immediately_with_safe_default():
    prov = ScriptedProvider([ProviderError(ProviderErrorKind.AUTH_OR_CONFIG, "bad key"), valid_json()])
    out = await _chain(prov).run(TEXT)
    assert len(prov.calls) == 1
    assert out.used_safe_default and out.extracted.confidence_score == 0.0
    last = out.events[-1]
    assert last.stage == "EXTRACTION" and last.detail["reason"] == "AUTH_OR_CONFIG"


async def test_everything_fails_returns_safe_default():
    prov = ScriptedProvider(["bad", "bad", "bad"])
    out = await _chain(prov).run(TEXT)
    assert len(prov.calls) == 3
    assert out.used_safe_default and out.extracted.intent == "UNKNOWN"
    assert len(out.extracted.missing_fields) == 5


async def test_budget_exhaustion_skips_repair_and_fallback():
    clock = FakeClock()

    def slow_bad():
        clock.advance(38)
        return "bad"

    prov = ScriptedProvider([slow_bad, valid_json(), valid_json()])
    out = await _chain(prov, total_budget_s=40, clock=clock).run(TEXT)
    assert len(prov.calls) == 1
    assert out.used_safe_default and out.events[-1].detail["reason"] == "budget_exhausted"


async def test_per_call_timeout_never_exceeds_remaining_budget():
    prov = ScriptedProvider([valid_json()])
    await _chain(prov, call_timeout_s=15, total_budget_s=10).run(TEXT)
    assert prov.calls[0]["timeout_s"] <= 10


async def test_hallucinated_email_is_nulled_and_recorded_in_trace():
    prov = ScriptedProvider([valid_json(email="ceo@fake.io")])
    out = await _chain(prov).run(TEXT)
    assert out.extracted.email is None
    validation = next(e for e in out.events if e.stage == "VALIDATION")
    assert "email_not_in_text" in validation.detail["grounding_fired"]


async def test_same_model_for_primary_and_fallback_is_not_retried_twice():
    prov = ScriptedProvider([ProviderError(ProviderErrorKind.TIMEOUT, "x"), valid_json()])
    chain = ExtractionChain(prov, primary_model=P, fallback_model=P)
    out = await chain.run(TEXT)
    assert len(prov.calls) == 1 and out.used_safe_default