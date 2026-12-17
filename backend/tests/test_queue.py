import asyncio
import json
import socket
import uuid
from urllib.parse import urlparse

import pf_worker #type: ignore 
import pytest
from arq import create_pool

from app.core.config import settings
from app.models.user import Role
from app.services import submission_runner
from app.services.queue import (
    JOB_NAME,
    QUEUE_NAME,
    QueueUnavailable,
    close_pool,
    deserialize,
    enqueue_submission,
    redis_settings,
    serialize,
)
from helpers import bearer, client, make_user
from test_submission_runner import fake_grader, load
from test_submissions import PROBLEMS, SUBMISSIONS, setup_problem


def _redis_up() -> bool:
    parsed = urlparse(settings.redis_url)
    try:
        socket.create_connection((parsed.hostname, parsed.port or 6379), timeout=1).close()
        return True
    except OSError:
        return False


needs_redis = pytest.mark.skipif(not _redis_up(), reason="Start Redis first: docker compose up -d")


@pytest.fixture
def queue_mode(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """Queue mode with a fake queue. Returns the list of submission ids that were enqueued."""
    monkeypatch.setattr(settings, "grading_mode", "queue")
    sent: list[uuid.UUID] = []
    monkeypatch.setattr("app.api.submissions.enqueue_submission", lambda sid: sent.append(sid))

    def forbidden(*args, **kwargs):
        raise AssertionError("the API must not grade in queue mode")

    monkeypatch.setattr("app.api.submissions.process_submission", forbidden)
    return sent


def post(user, problem_id: str, kind: str):
    return client.post(
        f"{PROBLEMS}/{problem_id}/{kind}", json={"code": "print(1)"}, headers=bearer(user.token)
    )


# ---------- API side ----------

@pytest.mark.parametrize("kind", ["run", "submit"])
def test_queue_mode_returns_queued_and_does_not_grade(queue_mode: list, kind: str) -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    response = post(student, setup_problem(instructor), kind)
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "QUEUED"
    assert body["final_verdict"] is None
    assert body["results"] == []
    assert body["attempts"] == 0
    assert queue_mode == [uuid.UUID(body["id"])]


def test_queue_down_is_503_and_not_a_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "grading_mode", "queue")

    def down(submission_id):
        raise QueueUnavailable("connection refused to the redis host")

    monkeypatch.setattr("app.api.submissions.enqueue_submission", down)
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    response = post(student, setup_problem(instructor), "submit")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "redis" not in response.text.lower()  # internals stay in the server log

    listed = client.get(SUBMISSIONS, headers=bearer(student.token)).json()
    assert listed["items"][0]["status"] == "FAILED_INTERNAL"
    assert listed["items"][0]["final_verdict"] is None


# ---------- worker side ----------

def test_worker_grades_a_queued_submission(queue_mode: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    post(student, setup_problem(instructor), "submit")
    sid = queue_mode[0]

    assert asyncio.run(pf_worker.grade_submission({}, str(sid))) == "DONE"
    detail = client.get(f"{SUBMISSIONS}/{sid}", headers=bearer(student.token)).json()
    assert detail["status"] == "DONE"
    assert detail["final_verdict"] == "ACCEPTED"
    assert len(detail["results"]) == 2


def test_duplicate_job_does_not_grade_twice(queue_mode: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    post(student, setup_problem(instructor), "submit")
    sid = queue_mode[0]
    asyncio.run(pf_worker.grade_submission({}, str(sid)))
    asyncio.run(pf_worker.grade_submission({}, str(sid)))
    submission, rows = load(sid)
    assert submission.attempts == 1
    assert rows == 2


@pytest.mark.parametrize(
    "job_argument,expected",
    [(str(uuid.uuid4()), "missing"), ("not-a-uuid", "invalid")],
    ids=["unknown-id", "garbage-id"],
)
def test_bad_jobs_are_harmless(job_argument: str, expected: str) -> None:
    assert asyncio.run(pf_worker.grade_submission({}, job_argument)) == expected


def test_worker_settings_are_bounded_and_use_json() -> None:
    ws = pf_worker.WorkerSettings
    assert ws.queue_name == QUEUE_NAME
    assert pf_worker.grade_submission in ws.functions
    assert 1 <= ws.max_jobs <= 8
    assert ws.job_timeout > settings.submission_total_timeout_seconds
    assert ws.keep_result == 0
    assert ws.max_tries == 3
    assert ws.job_serializer is serialize and ws.job_deserializer is deserialize
    assert deserialize(serialize({"f": "x", "a": [1, "two"]})) == {"f": "x", "a": [1, "two"]}


# ---------- real Redis ----------

@needs_redis
def test_real_redis_enqueue_is_json_and_deduplicated() -> None:
    queue = f"practiceforge:test-{uuid.uuid4().hex[:8]}"  # a private queue: no real worker sees it
    sid = uuid.uuid4()
    enqueue_submission(sid, queue_name=queue)
    enqueue_submission(sid, queue_name=queue)  # same submission again: ignored, no error

    async def inspect():
        pool = await create_pool(
            redis_settings(fast=True),
            default_queue_name=queue,
            job_serializer=serialize,
            job_deserializer=deserialize,
        )
        try:
            jobs = await pool.queued_jobs(queue_name=queue)
            raw = await pool.get(f"arq:job:submission-{sid}")
            await pool.delete(queue, f"arq:job:submission-{sid}")  # clean up
            return jobs, raw
        finally:
            await close_pool(pool)

    jobs, raw = asyncio.run(inspect())
    assert len(jobs) == 1
    assert jobs[0].function == JOB_NAME
    assert list(jobs[0].args) == [str(sid)]
    assert isinstance(json.loads(raw), dict)  # plain JSON, not pickle


def test_unreachable_redis_raises_queue_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "redis_url", "redis://127.0.0.1:1/0")  # nothing listens on port 1
    with pytest.raises(QueueUnavailable):
        enqueue_submission(uuid.uuid4())