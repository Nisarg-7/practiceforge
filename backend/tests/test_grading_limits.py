"""Grader tests for measured time and memory. No Docker needed."""

from app.models.submission import Verdict
from app.sandbox.runner import SandboxResult, SandboxStatus
from app.services.grading import outcome_from_result
from test_grading import make_case


def ok(stdout: str = "3\n", wall: int = 900, run: int | None = 40, memory: int | None = 9000):
    return SandboxResult(SandboxStatus.OK, stdout, "", 0, wall, run, memory)


def test_correct_but_too_slow_is_time_limit() -> None:
    outcome = outcome_from_result(make_case(), ok(run=2100), time_limit_ms=2000)
    assert outcome.verdict == Verdict.TIME_LIMIT
    assert outcome.error_output == "Time limit exceeded"


def test_within_limit_uses_run_time_and_records_memory() -> None:
    outcome = outcome_from_result(make_case(), ok(wall=900, run=40, memory=9000), time_limit_ms=2000)
    assert outcome.verdict == Verdict.ACCEPTED
    assert outcome.time_ms == 40  # run time, not the 900 ms wall time
    assert outcome.memory_kb == 9000


def test_missing_stats_fall_back_to_wall_time_and_skip_the_exact_check() -> None:
    outcome = outcome_from_result(make_case(), ok(wall=5000, run=None, memory=None), time_limit_ms=2000)
    assert outcome.verdict == Verdict.ACCEPTED  # the wall-clock kill already guards this case
    assert outcome.time_ms == 5000
    assert outcome.memory_kb is None


def test_no_limit_given_means_no_exact_check() -> None:
    assert outcome_from_result(make_case(), ok(run=99999)).verdict == Verdict.ACCEPTED