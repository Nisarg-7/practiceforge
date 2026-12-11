"""process_submission tests. Grading is faked, so no Docker is needed."""

import time
import uuid

import pytest
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models.case_result import CaseResult
from app.models.submission import Submission, SubmissionKind, SubmissionStatus, Verdict
from app.models.user import Role
from app.services import submission_runner
from app.services.grading import CaseOutcome
from app.services.submission_runner import MAX_ATTEMPTS, process_submission
from helpers import bearer, client, make_user
from test_submissions import PROBLEMS, setup_problem


def fake_grader(verdict: Verdict = Verdict.ACCEPTED, delay: float = 0.0):
    def grade(code, case, *, time_limit_ms, memory_limit_mb) -> CaseOutcome:
        time.sleep(delay)
        return CaseOutcome(case.id, verdict, "out", None, 5, 1000)

    return grade


def make_submission(student_id: str, problem_id: str, **fields) -> uuid.UUID:
    with SessionLocal() as session:
        submission = Submission(
            user_id=uuid.UUID(student_id),
            problem_id=uuid.UUID(problem_id),
            code="print(1)",
            kind=fields.pop("kind", SubmissionKind.SUBMIT),
            **fields,
        )
        session.add(submission)
        session.commit()
        return submission.id


def process(submission_id: uuid.UUID, **kwargs) -> None:
    with SessionLocal() as db:
        process_submission(db, submission_id, **kwargs)


def load(submission_id: uuid.UUID) -> tuple[Submission, int]:
    with SessionLocal() as session:
        submission = session.get(Submission, submission_id)
        rows = session.scalar(
            select(func.count()).select_from(CaseResult).where(CaseResult.submission_id == submission_id)
        )
        return submission, rows or 0 #type: ignore 


def prepare() -> tuple[str, str]:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    return student.id, setup_problem(instructor)  # 2 tests: one visible, one hidden


def test_happy_path_counts_one_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    student_id, problem_id = prepare()
    sid = make_submission(student_id, problem_id)
    process(sid)
    submission, rows = load(sid)
    assert submission.status == SubmissionStatus.DONE
    assert submission.final_verdict == Verdict.ACCEPTED
    assert submission.attempts == 1
    assert rows == 2
    assert submission.finished_at is not None


def test_retry_after_a_crash_replaces_partial_results(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    student_id, problem_id = prepare()
    sid = make_submission(student_id, problem_id)
    process(sid)
    # Simulate a worker that died: the submission looks unfinished again, results still exist.
    with SessionLocal() as session:
        session.get(Submission, sid).status = SubmissionStatus.RUNNING #type: ignore 
        session.commit()
    process(sid)
    submission, rows = load(sid)
    assert submission.status == SubmissionStatus.DONE
    assert submission.attempts == 2
    assert rows == 2  # replaced, not duplicated (the unique constraint would have failed)


def test_finished_submission_is_never_graded_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    student_id, problem_id = prepare()
    sid = make_submission(student_id, problem_id)
    process(sid)
    process(sid)
    submission, _ = load(sid)
    assert submission.attempts == 1


def test_attempt_limit_gives_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    student_id, problem_id = prepare()
    sid = make_submission(
        student_id, problem_id, status=SubmissionStatus.RUNNING, attempts=MAX_ATTEMPTS
    )
    process(sid)
    submission, rows = load(sid)
    assert submission.status == SubmissionStatus.FAILED_INTERNAL
    assert submission.final_verdict is None
    assert rows == 0


def test_budget_exceeded_while_everything_passed_is_not_a_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.ACCEPTED, delay=0.1))
    student_id, problem_id = prepare()
    sid = make_submission(student_id, problem_id)
    process(sid, budget_seconds=0.05)
    submission, rows = load(sid)
    assert submission.status == SubmissionStatus.FAILED_INTERNAL
    assert submission.final_verdict is None
    assert rows == 0  # the unfinished work is discarded, never half-reported


def test_budget_exceeded_after_a_failure_keeps_the_decided_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER, delay=0.1))
    student_id, problem_id = prepare()
    sid = make_submission(student_id, problem_id)
    process(sid, budget_seconds=0.05)
    submission, rows = load(sid)
    assert submission.status == SubmissionStatus.DONE
    assert submission.final_verdict == Verdict.WRONG_ANSWER  # the first failure decides it
    assert rows == 1  # the second test was skipped


def test_unexpected_crash_marks_failed_internal(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(submission_runner, "grade_case", explode)
    student_id, problem_id = prepare()
    sid = make_submission(student_id, problem_id)
    process(sid)
    submission, _ = load(sid)
    assert submission.status == SubmissionStatus.FAILED_INTERNAL
    assert submission.final_verdict is None


def test_api_reports_attempts_and_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)
    response = client.post(
        f"{PROBLEMS}/{problem_id}/submit", json={"code": "print(1)"}, headers=bearer(student.token)
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "DONE"
    assert body["attempts"] == 1
    assert len(body["results"]) == 2