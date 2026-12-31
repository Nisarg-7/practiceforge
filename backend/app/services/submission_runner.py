"""Grades one stored submission, test by test. The API calls it directly in inline mode;
the worker calls it for every queued job.

Safe to call again after a crash: old partial results are deleted first, a finished
submission is left alone, a submission another worker is actively grading is skipped,
and after MAX_ATTEMPTS the submission is marked failed.
Verdicts still come only from app.services.grading (deterministic code, never AI).

After every step a small status event is published for the live WebSocket (best effort).
After grading, a help explanation is created for the first failing test (best effort too:
a problem there can never change the verdict or fail the grading).
When a submission finishes, in the SAME transaction (each in a savepoint, so a problem there
can never change the verdict): a SUBMIT updates the student's topic mastery, and the student
gets a notification.
"""

import logging
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.case_result import CaseResult
from app.models.notification import NotificationType
from app.models.problem import Problem
from app.models.submission import Submission, SubmissionKind, SubmissionStatus, Verdict
from app.models.test_case import ProblemTestCase
from app.services.events import publish_event
from app.services.explanations import create_explanation
from app.services.grading import GradingInfrastructureError, final_verdict, grade_case
from app.services.mastery import apply_submission
from app.services.notifications import add_notification, failed_message, graded_message

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3


class _BudgetExceeded(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _update_mastery(db: Session, submission: Submission) -> None:
    """Best effort. The savepoint is rolled back if anything fails, and the verdict stays.
    `python -m app.scripts.rebuild_mastery` can repair the numbers later."""
    try:
        with db.begin_nested():
            apply_submission(db, submission)
    except Exception:
        logger.exception("Could not update mastery for submission %s", submission.id)


def _notify_student(
    db: Session, submission: Submission, status: SubmissionStatus, verdict: Verdict | None
) -> None:
    """Best effort, same transaction as the status change. Only SUBMIT notifies (a Run is
    shown live on screen). The dedupe key and the 'finished once' rule prevent duplicates."""
    if submission.kind != SubmissionKind.SUBMIT:
        return
    try:
        with db.begin_nested():
            title = db.scalar(select(Problem.title).where(Problem.id == submission.problem_id)) or ""
            link = f"/submissions/{submission.id}"
            if status == SubmissionStatus.DONE and verdict is not None:
                add_notification(
                    db,
                    user_id=submission.user_id,
                    type=NotificationType.SUBMISSION_GRADED,
                    message=graded_message(title, verdict),
                    link=link,
                    dedupe_key=f"graded:{submission.id}",
                )
            elif status == SubmissionStatus.FAILED_INTERNAL:
                add_notification(
                    db,
                    user_id=submission.user_id,
                    type=NotificationType.SUBMISSION_FAILED,
                    message=failed_message(title),
                    link=link,
                    dedupe_key=f"failed:{submission.id}",
                )
    except Exception:
        logger.exception("Could not create a notification for submission %s", submission.id)


def _finish(db: Session, submission: Submission, status: SubmissionStatus, verdict: Verdict | None) -> None:
    submission.status = status
    submission.final_verdict = verdict
    submission.finished_at = _now()
    submission.last_activity_at = None  # finished: nobody is working on it any more
    if status == SubmissionStatus.DONE:
        _update_mastery(db, submission)  # same transaction as the DONE status
    _notify_student(db, submission, status, verdict)  # same transaction as well
    db.commit()
    publish_event(
        submission.id,
        {
            "type": "done",
            "status": status.value,
            "final_verdict": verdict.value if verdict else None,
        },
    )


def _discard_partial_results(db: Session, submission_id: uuid.UUID) -> None:
    """Delete saved test results when no verdict can be given, so a failed
    submission never shows a half-finished result list."""
    db.rollback()
    db.execute(delete(CaseResult).where(CaseResult.submission_id == submission_id))
    db.commit()


def _explain(db: Session, submission_id: uuid.UUID) -> None:
    """Best effort. Explanations are help only: a failure here must not change the verdict."""
    try:
        create_explanation(db, submission_id)
    except Exception:
        logger.exception("Could not create an explanation for submission %s", submission_id)
        db.rollback()


def _graded_elsewhere(submission: Submission) -> bool:
    """True when another worker showed a sign of life recently (a duplicate job arrived)."""
    if submission.status != SubmissionStatus.RUNNING or submission.last_activity_at is None:
        return False
    age = (_now() - submission.last_activity_at).total_seconds()
    return age < settings.submission_stale_seconds


def process_submission(
    db: Session, submission_id: uuid.UUID, *, budget_seconds: float | None = None
) -> Submission | None:
    budget = settings.submission_total_timeout_seconds if budget_seconds is None else budget_seconds

    submission = db.get(Submission, submission_id)
    if submission is None:
        return None
    # Only unfinished work is processed: a duplicate job for a DONE submission does nothing.
    if submission.status not in (SubmissionStatus.QUEUED, SubmissionStatus.RUNNING):
        return submission
    if _graded_elsewhere(submission):
        logger.info("Submission %s is being graded by another worker; skipping", submission.id)
        return submission

    if submission.attempts >= MAX_ATTEMPTS:
        logger.error("Submission %s gave up after %s attempts", submission.id, submission.attempts)
        _discard_partial_results(db, submission.id)
        _finish(db, submission, SubmissionStatus.FAILED_INTERNAL, None)
        return submission

    problem = db.get(Problem, submission.problem_id)
    query = select(ProblemTestCase).where(ProblemTestCase.problem_id == submission.problem_id)
    if submission.kind == SubmissionKind.RUN:
        query = query.where(ProblemTestCase.is_hidden.is_(False))
    cases = db.scalars(query.order_by(ProblemTestCase.position)).all()
    if problem is None or not cases:
        # Never judge an empty test list: final_verdict([]) would wrongly say ACCEPTED.
        logger.error("Submission %s has no problem or no tests", submission.id)
        _finish(db, submission, SubmissionStatus.FAILED_INTERNAL, None)
        return submission

    # Start (or restart) the work: count the attempt and clear leftovers from a crashed run.
    # Deleting the results also deletes their explanations (ON DELETE CASCADE).
    submission.attempts += 1
    submission.status = SubmissionStatus.RUNNING
    submission.final_verdict = None
    submission.finished_at = None
    submission.last_activity_at = _now()
    db.execute(delete(CaseResult).where(CaseResult.submission_id == submission.id))
    db.commit()
    # A "status" event also tells the browser to clear any results from a crashed earlier attempt.
    publish_event(
        submission.id,
        {"type": "status", "status": "RUNNING", "attempts": submission.attempts},
    )

    started = time.monotonic()
    outcomes = []
    try:
        for case in cases:
            if time.monotonic() - started > budget:
                if any(o.verdict != Verdict.ACCEPTED for o in outcomes):
                    # The final verdict is the FIRST failure, so it is already decided.
                    logger.warning("Submission %s hit its time budget; skipping the remaining tests", submission.id)
                    break
                raise _BudgetExceeded
            outcome = grade_case(
                submission.code,
                case,
                time_limit_ms=problem.time_limit_ms,
                memory_limit_mb=problem.memory_limit_mb,
            )
            outcomes.append(outcome)
            db.add(
                CaseResult(
                    submission_id=submission.id,
                    test_case_id=outcome.test_case_id,
                    verdict=outcome.verdict,
                    actual_output=outcome.actual_output,
                    error_output=outcome.error_output,
                    time_ms=outcome.time_ms,
                    memory_kb=outcome.memory_kb,
                )
            )
            submission.last_activity_at = _now()  # sign of life
            db.commit()  # saved after every test: a crash keeps the progress
            publish_event(
                submission.id,
                {
                    "type": "case",
                    "position": case.position,
                    "is_hidden": case.is_hidden,
                    "verdict": outcome.verdict.value,
                    "time_ms": outcome.time_ms,
                },
            )
        # The explanation exists BEFORE the "done" event, so the browser can fetch it at once.
        _explain(db, submission.id)
        _finish(db, submission, SubmissionStatus.DONE, final_verdict(outcomes))
    except GradingInfrastructureError as exc:
        # Not the student's fault: no verdict. Details stay in the server log only.
        logger.error("Grading infrastructure failure for submission %s: %s", submission.id, exc)
        _discard_partial_results(db, submission.id)
        _finish(db, submission, SubmissionStatus.FAILED_INTERNAL, None)
    except _BudgetExceeded:
        logger.error("Submission %s exceeded its %ss budget with no verdict possible", submission.id, budget)
        _discard_partial_results(db, submission.id)
        _finish(db, submission, SubmissionStatus.FAILED_INTERNAL, None)
    except Exception:
        logger.exception("Unexpected error while grading submission %s", submission.id)
        _discard_partial_results(db, submission.id)
        _finish(db, submission, SubmissionStatus.FAILED_INTERNAL, None)
    return submission