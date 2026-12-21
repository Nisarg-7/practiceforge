import time
import uuid

import pytest
import redis

from app.core.config import settings
from app.models.audit_log import AuditOutcome
from app.models.user import Role
from app.services.ws_tickets import (
    TICKET_TTL_SECONDS,
    TicketStoreUnavailable,
    consume_ticket,
    issue_ticket,
    ticket_key,
)
from helpers import audit_rows, bearer, client, make_user
from test_queue import needs_redis
from test_submission_runner import make_submission
from test_submissions import setup_problem


def url(submission_id) -> str:
    return f"/api/v1/submissions/{submission_id}/ws-ticket"


def prepare():
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)
    return instructor, student, make_submission(student.id, problem_id)


def test_requires_login() -> None:
    assert client.post(url(uuid.uuid4())).status_code == 401


@needs_redis
def test_owner_gets_a_one_time_ticket() -> None:
    _, student, sid = prepare()
    response = client.post(url(sid), headers=bearer(student.token))
    assert response.status_code == 200
    body = response.json()
    assert body["expires_in"] == TICKET_TTL_SECONDS
    assert len(body["ticket"]) >= 40

    assert consume_ticket(body["ticket"]) == (sid, uuid.UUID(student.id))
    assert consume_ticket(body["ticket"]) is None  # used once, gone


@needs_redis
def test_ticket_is_stored_hashed_with_a_short_lifetime() -> None:
    _, student, sid = prepare()
    token = client.post(url(sid), headers=bearer(student.token)).json()["ticket"]
    reader = redis.Redis.from_url(settings.redis_url)
    try:
        assert reader.exists(f"practiceforge:wsticket:{token}") == 0  # the raw token is not a key
        assert 0 < reader.ttl(ticket_key(token)) <= TICKET_TTL_SECONDS #type: ignore 
        assert token.encode() not in (reader.get(ticket_key(token)) or b"")  # nor a value
    finally:
        reader.delete(ticket_key(token))
        reader.close()


@needs_redis
def test_only_the_owner_gets_a_ticket() -> None:
    instructor, student, sid = prepare()
    other = make_user()
    for stranger in (other, instructor):  # even the problem's author is not the owner
        assert client.post(url(sid), headers=bearer(stranger.token)).status_code == 404
    denied = {(r.action, r.outcome) for r in audit_rows(other.id)}
    assert ("submission.ws_ticket", AuditOutcome.DENIED) in denied


def test_unknown_and_malformed_ids() -> None:
    student = make_user()
    assert client.post(url(uuid.uuid4()), headers=bearer(student.token)).status_code == 404
    assert client.post(url("not-a-uuid"), headers=bearer(student.token)).status_code == 422


def test_garbage_tickets_are_rejected_without_touching_redis() -> None:
    for bad in ("", "short", "x" * 500, None, 12345):
        assert consume_ticket(bad) is None #type: ignore 


@needs_redis
def test_unknown_ticket_is_rejected() -> None:
    assert consume_ticket("a-well-formed-but-never-issued-ticket-1234567890") is None


@needs_redis
def test_expired_ticket_is_rejected() -> None:
    token = issue_ticket(uuid.uuid4(), uuid.uuid4(), ttl_seconds=1)
    time.sleep(1.5)
    assert consume_ticket(token) is None


@needs_redis
def test_ticket_endpoint_is_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "rate_limit_ws_tickets_per_minute", 2)
    _, student, sid = prepare()
    codes = [client.post(url(sid), headers=bearer(student.token)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_ticket_store_down_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(*args, **kwargs):
        raise TicketStoreUnavailable("connection refused to the redis host")

    monkeypatch.setattr("app.api.submissions.issue_ticket", down)
    _, student, sid = prepare()
    response = client.post(url(sid), headers=bearer(student.token))
    assert response.status_code == 503
    assert "redis" not in response.text.lower()