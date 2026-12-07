"""Unit tests for the grader. They need no Docker: sandbox reports are built by hand."""

import uuid

import pytest

from app.models.submission import Verdict
from app.models.test_case import ProblemTestCase
from app.sandbox.runner import SandboxResult, SandboxStatus
from app.services.grading import (
    CaseOutcome,
    GradingInfrastructureError,
    final_verdict,
    outcome_from_result,
    outputs_match,
)

MATCHING = [
    ("3\n", "3"),
    ("3  \n\n", "3"),
    ("1\r\n2\r\n", "1\n2"),
    ("1 \n2 ", "1\n2"),
    ("", ""),
    ("a\n\n\n", "a"),
]
DIFFERENT = [
    ("\n3", "3"),  # a leading blank line matters
    ("3 4", "3  4"),  # inner spaces matter
    ("a\nb", "a b"),
    ("Yes", "yes"),  # case matters
]


@pytest.mark.parametrize("actual,expected", MATCHING)
def test_outputs_that_should_match(actual: str, expected: str) -> None:
    assert outputs_match(actual, expected)


@pytest.mark.parametrize("actual,expected", DIFFERENT)
def test_outputs_that_should_differ(actual: str, expected: str) -> None:
    assert not outputs_match(actual, expected)


def make_case() -> ProblemTestCase:
    return ProblemTestCase(id=uuid.uuid4(), input_data="1", expected_output="3", position=1)


def report(status: SandboxStatus, stdout: str = "", stderr: str = "") -> SandboxResult:
    return SandboxResult(status, stdout, stderr, 0, 25)


MAPPING = [
    (report(SandboxStatus.OK, "3\n"), Verdict.ACCEPTED),
    (report(SandboxStatus.OK, "4\n"), Verdict.WRONG_ANSWER),
    (report(SandboxStatus.COMPILE_ERROR, stderr="SyntaxError"), Verdict.COMPILE_ERROR),
    (report(SandboxStatus.RUNTIME_ERROR, stderr="ZeroDivisionError"), Verdict.RUNTIME_ERROR),
    (report(SandboxStatus.TIME_LIMIT), Verdict.TIME_LIMIT),
    (report(SandboxStatus.MEMORY_LIMIT), Verdict.MEMORY_LIMIT),
    (report(SandboxStatus.OUTPUT_LIMIT), Verdict.RUNTIME_ERROR),
]


@pytest.mark.parametrize("sandbox_report,expected", MAPPING)
def test_sandbox_status_maps_to_verdict(sandbox_report: SandboxResult, expected: Verdict) -> None:
    assert outcome_from_result(make_case(), sandbox_report).verdict == expected


def test_internal_error_is_not_a_verdict() -> None:
    with pytest.raises(GradingInfrastructureError):
        outcome_from_result(make_case(), report(SandboxStatus.INTERNAL_ERROR, stderr="docker down"))


def test_final_verdict_is_first_failure_else_accepted() -> None:
    def outcome(verdict: Verdict) -> CaseOutcome:
        return CaseOutcome(uuid.uuid4(), verdict, None, None, 1, None)

    assert final_verdict([outcome(Verdict.ACCEPTED), outcome(Verdict.ACCEPTED)]) == Verdict.ACCEPTED
    mixed = [outcome(Verdict.ACCEPTED), outcome(Verdict.TIME_LIMIT), outcome(Verdict.WRONG_ANSWER)]
    assert final_verdict(mixed) == Verdict.TIME_LIMIT