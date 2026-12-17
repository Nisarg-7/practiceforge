"""Crash recovery tests. Redis and Docker are faked unless a test says needs_redis."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from arq import create_pool
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.case_result import CaseResult
from app.models.submission import Submission, SubmissionStatus, Verdict
from app.models.test_case import ProblemTestCase
from app.services import submission_runner
from app.services.grading import CaseOutcome
from app.services.queue import (
    QueueUnavailable,
    close_pool,
    deserialize,
    enqueue_submission,
    redis_settings,
    requeue_submission,
    serialize,
)
from app.services.recovery import recover_stuck_submissions
from app.services.submission_runner import MAX_ATTEMPTS
from test_queue import needs_redis
from test_submission_runner import fake_grader, load, make_submission, prepare, process


class Recorder:
    """Stands in for the queue: remembers which submissions were (re)queued."""

    def __init__(self) -> None:
        self.enqueued: list[uuid.UUID] = []
        self.requeued: list[uuid.UUID] = []

    def enqueue(self, submission_id: uuid.UUID) -> None:
        self.enqueued.append(submission_id)

    def requeue(self, submission_id: uuid.UUID) -> None:
        self.requeued.append(submission_id)


class DownQueue(Recorder):
    def requeue(self, submission_id: uuid.UUID) -> None:
        raise QueueUnavailable("redis is down")


def make(status: SubmissionStatus, *, attempts: int = 1, idle_seconds: int | None = None) -> uuid.UUID:
    """A submission whose last sign of life was `idle_seconds` ago (None = never)."""
    student_id, problem_id = prepare()
    activity = None if idle_seconds is None else datetime.now(timezone.utc) - timedelta(seconds=idle_seconds)
    return make_submission(
        student_id, problem_id, status=status, attempts=attempts, last_activity_at=activity
    )


def recover(recorder: Recorder):
    with SessionLocal() as db:
        return recover_stuck_submissions(
            db,
            stale_seconds=60,
            queued_grace_seconds=30,
            enqueue=recorder.enqueue,
            requeue=recorder.requeue,
        )


def add_partial_result(submission_id: uuid.UUID) -> None:
    with SessionLocal() as session:
        case_id = session.scalar(
            select(ProblemTestCase.id)
            .join(Submission, Submission.problem_id == ProblemTestCase.problem_id)
            .where(Submission.id == submission_id)
            .limit(1)
        )
        session.add(CaseResult(submission_id=submission_id, test_case_id=case_id, verdict=Verdict.ACCEPTED))
        session.commit()


# ---------- the recovery rules ----------

def test_stale_running_is_claimed_once_and_force_requeued() -> None:
    sid = make(SubmissionStatus.RUNNING, attempts=1, idle_seconds=300)
    first = Recorder()
    report = recover(first)
    assert sid in first.requeued and sid not in first.enqueued
    assert report.requeued_running >= 1
    assert load(sid)[0].status == SubmissionStatus.QUEUED

    second = Recorder()  # the claim is atomic and already taken
    recover(second)
    assert sid not in second.requeued and sid not in second.enqueued


def test_out_of_attempts_gives_up_without_a_verdict() -> None:
    sid = make(SubmissionStatus.RUNNING, attempts=MAX_ATTEMPTS, idle_seconds=300)
    add_partial_result(sid)
    recorder = Recorder()
    report = recover(recorder)
    submission, rows = load(sid)
    assert report.gave_up >= 1
    assert submission.status == SubmissionStatus.FAILED_INTERNAL
    assert submission.final_verdict is None
    assert submission.finished_at is not None
    assert rows == 0  # half-finished results are removed
    assert sid not in recorder.requeued and sid not in recorder.enqueued


def test_running_with_a_recent_sign_of_life_is_left_alone() -> None:
    sid = make(SubmissionStatus.RUNNING, idle_seconds=5)
    recorder = Recorder()
    recover(recorder)
    assert load(sid)[0].status == SubmissionStatus.RUNNING
    assert sid not in recorder.requeued


def test_old_queued_submission_gets_a_plain_enqueue_once() -> None:
    sid = make(SubmissionStatus.QUEUED, attempts=0, idle_seconds=100)
    first = Recorder()
    recover(first)
    assert sid in first.enqueued and sid not in first.requeued  # plain: a live job is not disturbed
    second = Recorder()
    recover(second)
    assert sid not in second.enqueued  # touched, so not retried until the next grace period


def test_fresh_queued_submission_is_left_alone() -> None:
    sid = make(SubmissionStatus.QUEUED, attempts=0, idle_seconds=5)
    recorder = Recorder()
    recover(recorder)
    assert sid not in recorder.enqueued and sid not in recorder.requeued


def test_finished_submissions_are_never_touched() -> None:
    done = make(SubmissionStatus.DONE, idle_seconds=99999)
    failed = make(SubmissionStatus.FAILED_INTERNAL, idle_seconds=99999)
    recorder = Recorder()
    recover(recorder)
    for sid in (done, failed):
        assert sid not in recorder.requeued and sid not in recorder.enqueued
    assert load(done)[0].status == SubmissionStatus.DONE
    assert load(failed)[0].status == SubmissionStatus.FAILED_INTERNAL


def test_queue_down_during_recovery_does_not_crash() -> None:
    sid = make(SubmissionStatus.RUNNING, attempts=1, idle_seconds=300)
    recover(DownQueue())  # must not raise
    assert load(sid)[0].status == SubmissionStatus.QUEUED  # retried by the QUEUED rule later


def test_full_recovery_with_a_simulated_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    sid = make(SubmissionStatus.RUNNING, attempts=1, idle_seconds=300)
    add_partial_result(sid)  # the dead worker finished one test before dying

    recorder = Recorder()
    recorder.requeue = lambda submission_id: process(submission_id) if submission_id == sid else None
    recover(recorder)

    submission, rows = load(sid)
    assert submission.status == SubmissionStatus.DONE
    assert submission.final_verdict == Verdict.ACCEPTED
    assert submission.attempts == 2
    assert rows == 2  # partial result replaced, not duplicated


# ---------- process_submission and the heartbeat ----------

def test_duplicate_job_is_skipped_while_another_worker_is_alive(monkeypatch: pytest.MonkeyPatch) -> None:
    def must_not_run(*args, **kwargs):
        raise AssertionError("a live worker already has this submission")

    monkeypatch.setattr(submission_runner, "grade_case", must_not_run)
    sid = make(SubmissionStatus.RUNNING, attempts=1, idle_seconds=5)
    process(sid)
    submission, _ = load(sid)
    assert submission.status == SubmissionStatus.RUNNING
    assert submission.attempts == 1


def test_activity_is_recorded_while_grading_and_cleared_when_done(monkeypatch: pytest.MonkeyPatch) -> None:
    student_id, problem_id = prepare()
    sid = make_submission(student_id, problem_id)
    seen: list = []

    def grade(code, case, *, time_limit_ms, memory_limit_mb) -> CaseOutcome:
        with SessionLocal() as session:
            seen.append(session.scalar(select(Submission.last_activity_at).where(Submission.id == sid)))
        return CaseOutcome(case.id, Verdict.ACCEPTED, "out", None, 5, 1000)

    monkeypatch.setattr(submission_runner, "grade_case", grade)
    process(sid)
    assert len(seen) == 2 and all(value is not None for value in seen)
    submission, _ = load(sid)
    assert submission.status == SubmissionStatus.DONE
    assert submission.last_activity_at is None


# ---------- real Redis ----------

@needs_redis
def test_requeue_clears_a_dead_workers_leftovers() -> None:
    queue = f"practiceforge:test-{uuid.uuid4().hex[:8]}"  # private queue: no real worker sees it
    sid = uuid.uuid4()
    job_id = f"submission-{sid}"
    enqueue_submission(sid, queue_name=queue)

    async def with_pool(action):
        pool = await create_pool(
            redis_settings(fast=True),
            default_queue_name=queue,
            job_serializer=serialize,
            job_deserializer=deserialize,
        )
        try:
            return await action(pool)
        finally:
            await close_pool(pool)

    async def pretend_a_worker_died(pool):
        await pool.set(f"arq:in-progress:{job_id}", b"1", ex=60)

    async def inspect_and_clean(pool):
        jobs = await pool.queued_jobs(queue_name=queue)
        in_progress = await pool.exists(f"arq:in-progress:{job_id}")
        await pool.delete(queue, f"arq:job:{job_id}")
        return len(jobs), in_progress

    asyncio.run(with_pool(pretend_a_worker_died))
    requeue_submission(sid, queue_name=queue)
    job_count, in_progress = asyncio.run(with_pool(inspect_and_clean))
    assert job_count == 1  # exactly one job, not zero (blocked) and not two
    assert in_progress == 0  # the dead worker's claim is gone