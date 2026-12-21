import asyncio
import uuid

import pytest
import redis
import redis.asyncio as aioredis

from app.core.config import settings
from app.models.submission import SubmissionStatus
from app.models.user import Role
from app.services import worker_status
from app.services.queue import close_pool
from app.services.worker_status import WorkerStatus, read_worker_status, write_heartbeat
from helpers import bearer, client, make_user
from test_queue import needs_redis
from test_recovery import make

URL = "/api/v1/admin/worker/status"
FIELDS = {
    "redis_ok", "worker_alive", "seconds_since_heartbeat",
    "queue_depth", "stale_after_seconds", "submissions",
}
COUNT_FIELDS = {"queued", "running", "failed_internal", "stale_running"}


def fake_status(monkeypatch: pytest.MonkeyPatch, status: WorkerStatus) -> None:
    monkeypatch.setattr("app.api.admin_worker.read_worker_status", lambda: status)


def test_requires_login() -> None:
    assert client.get(URL).status_code == 401


def test_student_and_instructor_are_forbidden() -> None:
    for user in (make_user(), make_user(Role.INSTRUCTOR)):
        assert client.get(URL, headers=bearer(user.token)).status_code == 403


def test_admin_sees_status(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_status(monkeypatch, WorkerStatus(True, True, 4, 2))
    admin = make_user(Role.ADMIN)
    body = client.get(URL, headers=bearer(admin.token)).json()
    assert set(body) == FIELDS
    assert set(body["submissions"]) == COUNT_FIELDS
    assert body["worker_alive"] is True
    assert body["seconds_since_heartbeat"] == 4
    assert body["queue_depth"] == 2
    assert body["stale_after_seconds"] == settings.submission_stale_seconds


def test_admin_sees_a_dead_worker_and_redis_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_status(monkeypatch, WorkerStatus(False, False, None, None))
    admin = make_user(Role.ADMIN)
    response = client.get(URL, headers=bearer(admin.token))
    assert response.status_code == 200
    body = response.json()
    assert body["redis_ok"] is False and body["worker_alive"] is False
    assert body["queue_depth"] is None


def test_counts_include_stale_running_submissions(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_status(monkeypatch, WorkerStatus(True, False, None, 0))
    make(SubmissionStatus.RUNNING, idle_seconds=999999)
    admin = make_user(Role.ADMIN)
    counts = client.get(URL, headers=bearer(admin.token)).json()["submissions"]
    assert counts["running"] >= 1
    assert counts["stale_running"] >= 1


def test_unreachable_redis_is_reported_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "redis_url", "redis://127.0.0.1:1/0")  # nothing listens on port 1
    status = read_worker_status()
    assert status.redis_ok is False and status.worker_alive is False


@needs_redis
def test_heartbeat_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    key = f"practiceforge:test-heartbeat-{uuid.uuid4().hex[:8]}"  # not the real worker's key
    monkeypatch.setattr(worker_status, "HEARTBEAT_KEY", key)

    before = read_worker_status()
    assert before.redis_ok is True and before.worker_alive is False

    async def beat() -> None:
        connection = aioredis.Redis.from_url(settings.redis_url)
        try:
            await write_heartbeat(connection)
        finally:
            await close_pool(connection)

    try:
        asyncio.run(beat())
        after = read_worker_status()
        assert after.worker_alive is True
        assert 0 <= after.seconds_since_heartbeat <= 5 #type: ignore 
    finally:
        cleaner = redis.Redis.from_url(settings.redis_url)
        cleaner.delete(key)
        cleaner.close()