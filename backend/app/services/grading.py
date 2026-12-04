"""STUB grader (Day 9). It never runs any code.

Fake rule, only so we can see different verdicts: a test is ACCEPTED when its expected
output text appears somewhere inside the submitted code, otherwise WRONG_ANSWER.
Example: code `print(3)` passes a test that expects `3`.

Phase 3 replaces `stub_grade_case` with the real Docker sandbox, and `final_verdict`
stays exactly as it is. Verdicts are always decided here, by deterministic code, and
never by AI.
"""

import uuid
from dataclasses import dataclass

from app.models.submission import Verdict
from app.models.test_case import ProblemTestCase


@dataclass(frozen=True)
class CaseOutcome:
    test_case_id: uuid.UUID
    verdict: Verdict
    actual_output: str | None
    error_output: str | None
    time_ms: int | None
    memory_kb: int | None


def stub_grade_case(code: str, case: ProblemTestCase) -> CaseOutcome:
    expected = case.expected_output.strip()
    if expected and expected in code:
        return CaseOutcome(case.id, Verdict.ACCEPTED, expected, None, 1, 1024)
    return CaseOutcome(case.id, Verdict.WRONG_ANSWER, "(stub grader: code was not executed)", None, 1, 1024)


def final_verdict(outcomes: list[CaseOutcome]) -> Verdict:
    """All tests accepted -> ACCEPTED. Otherwise the verdict of the first failing test (outcomes are in position order)."""
    for outcome in outcomes:
        if outcome.verdict != Verdict.ACCEPTED:
            return outcome.verdict
    return Verdict.ACCEPTED