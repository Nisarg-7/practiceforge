import uuid

import pytest
from sqlalchemy import update
from starlette.websockets import WebSocketDisconnect

from app.api import ws as ws_module
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.submission import Submission, SubmissionStatus, Verdict
from app.services.events import publish_event
from helpers import bearer, client
from test_queue import needs_redis
from test_submission_runner import make_submission
from test_ws_tickets import prepare


def ws_url(submission_id, ticket: str) -> str:
    return f"/api/v1/ws/submissions/{submission_id}?ticket={ticket}"


def get_ticket(user, submission_id) -> str:
    response = client.post(f"/api/v1/submissions/{submission_id}/ws-ticket", headers=bearer(user.token))
    assert response.status_code == 200, response.text
    return response.json()["ticket"]


def make_finished(student, problem_id: str) -> uuid.UUID:
    return make_submission(
        student.id, problem_id, status=SubmissionStatus.DONE, final_verdict=Verdict.ACCEPTED, attempts=1
    )


def assert_rejected(url: str, **kwargs) -> None:
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(url, **kwargs):
            pass


@needs_redis
def test_live_events_flow_and_connection_closes_after_done() -> None:
    _, student, sid = prepare()
    with client.websocket_connect(ws_url(sid, get_ticket(student, sid))) as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot" and snapshot["status"] == "QUEUED" and snapshot["cases"] == []

        publish_event(sid, {"type": "evil"})  # unknown type: dropped
        publish_event(
            sid,
            {"type": "case", "position": 1, "is_hidden": False, "verdict": "ACCEPTED",
             "time_ms": 12, "actual_output": "SECRET-OUTPUT"},
        )
        case = ws.receive_json()
        assert case == {"type": "case", "position": 1, "is_hidden": False, "verdict": "ACCEPTED", "time_ms": 12}

        publish_event(sid, {"type": "done", "status": "DONE", "final_verdict": "ACCEPTED"})
        assert ws.receive_json() == {"type": "done", "status": "DONE", "final_verdict": "ACCEPTED"}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()  # the server closed the connection


@needs_redis
def test_finished_submission_gets_snapshot_then_done_and_close() -> None:
    instructor, student, _ = prepare()
    from test_submissions import setup_problem

    sid = make_finished(student, setup_problem(instructor))
    with client.websocket_connect(ws_url(sid, get_ticket(student, sid))) as ws:
        assert ws.receive_json()["type"] == "snapshot"
        done = ws.receive_json()
        assert done == {"type": "done", "status": "DONE", "final_verdict": "ACCEPTED"}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


@needs_redis
def test_a_ticket_works_only_once() -> None:
    instructor, student, _ = prepare()
    from test_submissions import setup_problem

    sid = make_finished(student, setup_problem(instructor))
    url = ws_url(sid, get_ticket(student, sid))
    with client.websocket_connect(url) as ws:
        ws.receive_json()
    assert_rejected(url)  # same ticket again


@needs_redis
def test_a_ticket_for_another_submission_is_rejected() -> None:
    instructor, student, first = prepare()
    from test_submissions import setup_problem

    second = make_finished(student, setup_problem(instructor))
    ticket = get_ticket(student, first)
    assert_rejected(ws_url(second, ticket))  # valid ticket, wrong submission


@pytest.mark.parametrize("ticket", ["", "short", "x" * 200], ids=["empty", "too-short", "too-long"])
def test_garbage_tickets_are_rejected(ticket: str) -> None:
    assert_rejected(ws_url(uuid.uuid4(), ticket))


def test_a_foreign_origin_is_rejected_even_before_the_ticket_is_read() -> None:
    assert_rejected(ws_url(uuid.uuid4(), "x" * 40), headers={"origin": "http://evil.example.com"})


def test_connection_cap_rejects_new_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ws_module, "MAX_CONNECTIONS", 0)
    assert_rejected(ws_url(uuid.uuid4(), "x" * 40))


@needs_redis
def test_the_allowed_origin_is_accepted() -> None:
    _, student, sid = prepare()
    origin = settings.cors_origin_list[0]
    with client.websocket_connect(ws_url(sid, get_ticket(student, sid)), headers={"origin": origin}) as ws:
        assert ws.receive_json()["type"] == "snapshot"
    # leaving the block closes the browser side; the server notices and cleans up


@needs_redis
def test_a_lost_event_is_caught_by_the_database_recheck(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ws_module, "RECHECK_SECONDS", 0.2)
    _, student, sid = prepare()
    with client.websocket_connect(ws_url(sid, get_ticket(student, sid))) as ws:
        assert ws.receive_json()["status"] == "QUEUED"
        # The submission finishes, but NO event is published (simulating a lost message).
        with SessionLocal() as session:
            session.execute(
                update(Submission)
                .where(Submission.id == sid)
                .values(status=SubmissionStatus.DONE, final_verdict=Verdict.WRONG_ANSWER)
            )
            session.commit()
        assert ws.receive_json() == {"type": "done", "status": "DONE", "final_verdict": "WRONG_ANSWER"}