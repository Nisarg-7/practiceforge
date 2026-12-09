"""The deterministic grader. Verdicts come from this code and nowhere else (never AI).

grade_case runs one test in a fresh sandbox container, then outcome_from_result turns the
sandbox report into one of the six verdicts.
"""

import uuid
from dataclasses import dataclass

from app.models.submission import Verdict
from app.models.test_case import ProblemTestCase
from app.sandbox.runner import SandboxResult, SandboxStatus, run_python

MAX_STORED_OUTPUT = 10_000  # characters kept in the database per test
MAX_STORED_ERROR = 4_000


class GradingInfrastructureError(Exception):
    """Our infrastructure failed (Docker down, image missing). It is never the user's fault."""


@dataclass(frozen=True)
class CaseOutcome:
    test_case_id: uuid.UUID
    verdict: Verdict
    actual_output: str | None
    error_output: str | None
    time_ms: int | None
    memory_kb: int | None


def normalize_output(text: str) -> str:
    """Unify line endings, drop trailing spaces on every line and trailing blank lines."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def outputs_match(actual: str, expected: str) -> bool:
    return normalize_output(actual) == normalize_output(expected)


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "\n...[truncated]"


# Sandbox status -> (verdict, message stored as error_output when stderr is empty)
_FAILURE_MAP: dict[SandboxStatus, tuple[Verdict, str]] = {
    SandboxStatus.COMPILE_ERROR: (Verdict.COMPILE_ERROR, "Syntax error"),
    SandboxStatus.RUNTIME_ERROR: (Verdict.RUNTIME_ERROR, "The program crashed"),
    SandboxStatus.TIME_LIMIT: (Verdict.TIME_LIMIT, "Time limit exceeded"),
    SandboxStatus.MEMORY_LIMIT: (Verdict.MEMORY_LIMIT, "Memory limit exceeded"),
    SandboxStatus.OUTPUT_LIMIT: (Verdict.RUNTIME_ERROR, "Output limit exceeded (64 KB)"),
}


def outcome_from_result(
    case: ProblemTestCase, result: SandboxResult, *, time_limit_ms: int | None = None
) -> CaseOutcome:
    if result.status == SandboxStatus.INTERNAL_ERROR:
        raise GradingInfrastructureError(result.stderr[:500])

    stdout = _clip(result.stdout, MAX_STORED_OUTPUT)
    stderr = _clip(result.stderr, MAX_STORED_ERROR)
    # Prefer the time measured around the user's code; fall back to wall time.
    time_ms = result.run_ms if result.run_ms is not None else result.time_ms

    if result.status == SandboxStatus.OK:
        # Exact time limit: a correct answer that took too long is still Time Limit.
        if time_limit_ms is not None and result.run_ms is not None and result.run_ms > time_limit_ms:
            return CaseOutcome(
                case.id, Verdict.TIME_LIMIT, stdout, stderr or "Time limit exceeded",
                time_ms, result.memory_kb,
            )
        verdict = (
            Verdict.ACCEPTED
            if outputs_match(result.stdout, case.expected_output)
            else Verdict.WRONG_ANSWER
        )
        return CaseOutcome(case.id, verdict, stdout, stderr or None, time_ms, result.memory_kb)

    verdict, message = _FAILURE_MAP[result.status]
    return CaseOutcome(case.id, verdict, stdout, stderr or message, time_ms, result.memory_kb)


def grade_case(
    code: str, case: ProblemTestCase, *, time_limit_ms: int, memory_limit_mb: int
) -> CaseOutcome:
    result = run_python(
        code,
        case.input_data,
        time_limit_ms=time_limit_ms,
        memory_limit_mb=memory_limit_mb,
    )
    return outcome_from_result(case, result, time_limit_ms=time_limit_ms)


def final_verdict(outcomes: list[CaseOutcome]) -> Verdict:
    """All tests accepted -> ACCEPTED. Otherwise the verdict of the first failing test."""
    for outcome in outcomes:
        if outcome.verdict != Verdict.ACCEPTED:
            return outcome.verdict
    return Verdict.ACCEPTED