"""Unit tests for the template explainer and the draft schema. No Docker, no database."""

import pytest
from pydantic import ValidationError

from app.models.submission import Verdict
from app.schemas.explanation import ExplanationDraft
from app.services.explain_fallback import FailureFacts, build_fallback


def facts(verdict, *, hidden=False, expected="3", actual="4", error=None, input_data="1 2"):
    return FailureFacts(verdict, hidden, input_data, expected, actual, error)


def text(draft: ExplanationDraft) -> str:
    return draft.explanation + " " + draft.hint


# ---------- wrong answer ----------

def test_wrong_answer_names_the_first_differing_line() -> None:
    draft = build_fallback(facts(Verdict.WRONG_ANSWER, expected="1\n2\n3", actual="1\n5\n3"))
    assert "Line 2" in draft.explanation
    assert "`2`" in draft.explanation and "`5`" in draft.explanation


def test_case_only_difference_is_called_out() -> None:
    draft = build_fallback(facts(Verdict.WRONG_ANSWER, expected="YES", actual="yes"))
    assert "letter case" in draft.explanation


def test_spacing_only_difference_is_called_out() -> None:
    draft = build_fallback(facts(Verdict.WRONG_ANSWER, expected="3 4", actual="3  4"))
    assert "spacing" in draft.explanation


@pytest.mark.parametrize("actual", ["", None])
def test_empty_output_is_called_out(actual) -> None:
    draft = build_fallback(facts(Verdict.WRONG_ANSWER, actual=actual))
    assert "printed nothing" in draft.explanation


def test_extra_lines_are_counted() -> None:
    draft = build_fallback(facts(Verdict.WRONG_ANSWER, expected="1", actual="1\n2"))
    assert "2 line(s)" in draft.explanation and "1 line(s)" in draft.explanation


def test_hidden_wrong_answer_leaks_nothing() -> None:
    draft = build_fallback(
        facts(Verdict.WRONG_ANSWER, hidden=True, input_data="SECRET-IN", expected="SECRET-EXP", actual="SECRET-ACT")
    )
    for secret in ("SECRET-IN", "SECRET-EXP", "SECRET-ACT"):
        assert secret not in text(draft)
    assert "hidden" in draft.explanation.lower()


# ---------- other verdicts ----------

TRACEBACK = (
    "Traceback (most recent call last):\n"
    '  File "main.py", line 3, in <module>\n'
    "ZeroDivisionError: division by zero"
)


def test_runtime_error_shows_the_error_line_and_a_matching_hint() -> None:
    draft = build_fallback(facts(Verdict.RUNTIME_ERROR, error=TRACEBACK))
    assert "ZeroDivisionError: division by zero" in draft.explanation
    assert "line 3" in draft.explanation
    assert "zero" in draft.hint.lower()


def test_hidden_runtime_error_never_echoes_the_error_text() -> None:
    error = "ValueError: invalid literal for int(): 'SECRET-IN'"
    draft = build_fallback(facts(Verdict.RUNTIME_ERROR, hidden=True, error=error))
    assert "SECRET-IN" not in text(draft)
    assert "hidden" in draft.explanation.lower()


@pytest.mark.parametrize("hidden", [False, True])
def test_compile_error_is_shown_even_for_hidden_tests(hidden: bool) -> None:
    error = '  File "main.py", line 1\n    def broken(:\n               ^\nSyntaxError: invalid syntax'
    draft = build_fallback(facts(Verdict.COMPILE_ERROR, hidden=hidden, error=error))
    assert "SyntaxError: invalid syntax" in draft.explanation
    assert "near line 1" in draft.explanation


def test_time_limit_texts() -> None:
    assert "time limit" in build_fallback(facts(Verdict.TIME_LIMIT)).explanation.lower()
    assert "hidden" in build_fallback(facts(Verdict.TIME_LIMIT, hidden=True)).explanation.lower()


def test_memory_limit_text() -> None:
    assert "memory" in build_fallback(facts(Verdict.MEMORY_LIMIT)).explanation.lower()


def test_output_flood_text() -> None:
    draft = build_fallback(facts(Verdict.RUNTIME_ERROR, error="Output limit exceeded (64 KB)"))
    assert "too much output" in draft.explanation.lower()


# ---------- hostile and odd input ----------

def test_huge_outputs_stay_bounded() -> None:
    draft = build_fallback(facts(Verdict.WRONG_ANSWER, expected="y" * 100_000, actual="x" * 100_000))
    assert len(draft.explanation) <= 1200 and len(draft.hint) <= 400


def test_control_characters_are_removed() -> None:
    draft = build_fallback(facts(Verdict.WRONG_ANSWER, expected="ok", actual="a\x00b\x1b[31m\ud800"))
    assert "\x00" not in text(draft) and "\x1b" not in text(draft) and "\ud800" not in text(draft)


def test_every_failing_verdict_gives_a_valid_draft() -> None:
    for verdict in Verdict:
        if verdict == Verdict.ACCEPTED:
            continue
        for hidden in (False, True):
            draft = build_fallback(facts(verdict, hidden=hidden))
            assert isinstance(draft, ExplanationDraft)
            assert draft.confidence == 1.0


def test_accepted_needs_no_explanation() -> None:
    with pytest.raises(ValueError):
        build_fallback(facts(Verdict.ACCEPTED))


# ---------- the draft schema (also guards tomorrow's AI output) ----------

def test_draft_accepts_a_valid_value_and_strips_whitespace() -> None:
    draft = ExplanationDraft(explanation="  hi  ", hint="h", confidence=0.5)
    assert draft.explanation == "hi"


def test_draft_rejects_empty_text() -> None:
    with pytest.raises(ValidationError):
        ExplanationDraft(explanation="   ", hint="h", confidence=0.5)


def test_draft_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        ExplanationDraft(explanation="a", hint="b", confidence=0.5, verdict="ACCEPTED") #type: ignore 


@pytest.mark.parametrize("confidence", [-0.1, 1.5])
def test_draft_rejects_confidence_out_of_range(confidence: float) -> None:
    with pytest.raises(ValidationError):
        ExplanationDraft(explanation="a", hint="b", confidence=confidence)


@pytest.mark.parametrize("bad", ["a\x00b", "a\x1bb"])
def test_draft_rejects_control_characters(bad: str) -> None:
    with pytest.raises(ValidationError):
        ExplanationDraft(explanation=bad, hint="b", confidence=0.5)


@pytest.mark.parametrize("field,length", [("explanation", 1201), ("hint", 401)])
def test_draft_rejects_too_long_text(field: str, length: int) -> None:
    values = {"explanation": "a", "hint": "b", "confidence": 0.5, field: "x" * length}
    with pytest.raises(ValidationError):
        ExplanationDraft(**values)