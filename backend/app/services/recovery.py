"""Finds submissions a dead worker left behind and puts them back on the queue.

Two cases:
1. RUNNING but silent for submission_stale_seconds -> the worker died. If it already used
   all MAX_ATTEMPTS, give up (FAILED_INTERNAL, no verdict). Otherwise set it back to QUEUED
   and force-requeue the job.
2. QUEUED for longer than queued_grace_seconds -> the job may have been lost (Redis restart).
   Enqueue again. This is a no-op if the job still exists, because job ids are fixed.

Each claim is ONE atomic UPDATE ... RETURNING, so two recovery passes (or two workers)
can never claim the same submission twice. The database is the source of truth.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.case_result import CaseResult
from app.models.submission import Submission, SubmissionStatus
from app.services.queue import QueueUnavailable, enqueue_submission, requeue_submission
from app.services.submission_runner import MAX_ATTEMPTS

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RecoveryReport:
    gave_up: int
    requeued_running: int
    requeued_queued: int

    @property
    def total(self) -> int:
        return self.gave_up + self.requeued_running + self.requeued_queued


def _last_sign_of_life():
    # Old rows and fresh QUEUED rows have no activity yet, so fall back to created_at.
    return func.coalesce(Submission.last_activity_at, Submission.created_at)


def recover_stuck_submissions(
    db: Session,
    *,
    now: datetime | None = None,
    stale_seconds: int | None = None,
    queued_grace_seconds: int | None = None,
    enqueue: Callable[[uuid.UUID], None] = enqueue_submission,
    requeue: Callable[[uuid.UUID], None] = requeue_submission,
) -> RecoveryReport:
    now = now or datetime.now(timezone.utc)
    stale = timedelta(seconds=settings.submission_stale_seconds if stale_seconds is None else stale_seconds)
    grace = timedelta(
        seconds=settings.queued_grace_seconds if queued_grace_seconds is None else queued_grace_seconds
    )
    running_and_silent = (
        Submission.status == SubmissionStatus.RUNNING,
        _last_sign_of_life() < now - stale,
    )

    # 1a. Out of attempts: give up honestly (no verdict) and remove half-finished results.
    gave_up_ids = db.scalars(
        update(Submission)
        .where(*running_and_silent, Submission.attempts >= MAX_ATTEMPTS)
        .values(
            status=SubmissionStatus.FAILED_INTERNAL,
            final_verdict=None,
            finished_at=now,
            last_activity_at=None,
        )
        .returning(Submission.id)
        .execution_options(synchronize_session=False)
    ).all()
    if gave_up_ids:
        db.execute(delete(CaseResult).where(CaseResult.submission_id.in_(gave_up_ids)))
    db.commit()

    # 1b. Still has attempts left: back to QUEUED (the worker's restart will clear partial results).
    running_ids = db.scalars(
        update(Submission)
        .where(*running_and_silent, Submission.attempts < MAX_ATTEMPTS)
        .values(status=SubmissionStatus.QUEUED, last_activity_at=now)
        .returning(Submission.id)
        .execution_options(synchronize_session=False)
    ).all()
    db.commit()

    # 2. QUEUED for too long: the job may be lost. Touch the row so it is retried only
    #    once per grace period, not on every pass.
    queued_ids = db.scalars(
        update(Submission)
        .where(Submission.status == SubmissionStatus.QUEUED, _last_sign_of_life() < now - grace)
        .values(last_activity_at=now)
        .returning(Submission.id)
        .execution_options(synchronize_session=False)
    ).all()
    db.commit()

    requeued_running = 0
    for submission_id in running_ids:
        try:
            requeue(submission_id)
            requeued_running += 1
        except QueueUnavailable as exc:
            # It stays QUEUED, and rule 2 retries it after the grace period.
            logger.error("Recovery could not requeue %s: %s", submission_id, exc)

    requeued_queued = 0
    for submission_id in queued_ids:
        try:
            enqueue(submission_id)
            requeued_queued += 1
        except QueueUnavailable as exc:
            logger.error("Recovery could not enqueue %s: %s", submission_id, exc)

    report = RecoveryReport(len(gave_up_ids), requeued_running, requeued_queued)
    if report.total:
        logger.warning(
            "recovery: gave up on %s, requeued %s stuck RUNNING and %s old QUEUED submission(s)",
            report.gave_up, report.requeued_running, report.requeued_queued,
        )
    return report