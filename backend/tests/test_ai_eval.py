import pytest

from app.scripts import ai_eval
from app.scripts.ai_eval import CASES, run_eval, summarize
from app.services.ai_prompt import SYSTEM_PROMPT
from app.services.ai_provider import FakeProvider, ProviderError
from test_ai_explanations import ai_json


def evaluate(provider) -> dict:
    results = run_eval(provider, CASES, delay_seconds=0, timeout_seconds=5, min_confidence=0.6)
    return summarize(results)


def test_cases_are_synthetic_visible_and_varied() -> None:
    assert len(CASES) >= 8
    assert all(not case.facts.is_hidden for case in CASES)
    assert len({case.facts.verdict for case in CASES}) >= 4


def test_a_good_provider_scores_everything() -> None:
    summary = evaluate(FakeProvider())
    assert summary["outcomes"] == {"ok": len(CASES)} and summary["ok"] == summary["total"]


def test_garbage_answers_are_counted_as_malformed() -> None:
    assert evaluate(FakeProvider(response="nope"))["outcomes"] == {"malformed": len(CASES)}


def test_low_confidence_answers_are_counted() -> None:
    summary = evaluate(FakeProvider(response=ai_json(confidence=0.1)))
    assert summary["outcomes"] == {"low_confidence": len(CASES)}


def test_provider_failures_are_counted_with_their_detail() -> None:
    results = run_eval(
        FakeProvider(error=ProviderError("HTTP 429")), CASES[:2],
        delay_seconds=0, timeout_seconds=5, min_confidence=0.6,
    )
    assert [(r.outcome, r.detail) for r in results] == [("provider_error", "HTTP 429")] * 2


def test_the_eval_uses_the_same_prompts_as_the_app() -> None:
    provider = FakeProvider()
    evaluate(provider)
    assert len(provider.calls) == len(CASES)
    assert all(system == SYSTEM_PROMPT for system, _ in provider.calls)
    assert "print(a + b + 1)" in provider.calls[0][1]


def test_the_delay_is_applied_between_cases_only(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(ai_eval.time, "sleep", lambda seconds: sleeps.append(seconds))
    run_eval(FakeProvider(), CASES, delay_seconds=2, timeout_seconds=5, min_confidence=0.6)
    assert sleeps == [2] * (len(CASES) - 1)


def test_main_refuses_to_run_without_a_provider() -> None:
    with pytest.raises(SystemExit):
        ai_eval.main(["--delay", "0"])  # the test setup sets AI_PROVIDER=none