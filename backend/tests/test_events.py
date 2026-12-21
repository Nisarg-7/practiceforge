import json
import uuid

import pytest
import redis

from app.core.config import settings
from app.models.submission import SubmissionStatus
from app.services import submission_runner
from app.services.events import ALLOWED_KEYS, channel, publish_event, sanitize
from app.services.grading import GradingInfrastructureError
from test_queue import needs_redis
from test_submission_runner import fake_grader, make_submission, prepare, process


def record(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    events: list[dict] = []
    monkeypatch.setattr(submission_runner, "publish_event", lambda sid, event: events.append(event) or True)
    return events


def test_sanitize_drops_unknown_fields_and_types() -> None:
    assert sanitize({"type": "evil"}) is None
    assert sanitize("not a dict") is None
    assert sanitize(None) is None
    cleaned = sanitize({"type": "case", "position": 1, "verdict": "ACCEPTED", "actual_output": "SECRET", "code": "x"})
    assert cleaned == {"type": "case", "position": 1, "verdict": "ACCEPTED"}


def test_publish_never_raises_when_redis_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "redis_url", "redis://127.0.0.1:1/0")  # nothing listens on port 1
    assert publish_event(uuid.uuid4(), {"type": "done", "status": "DONE", "final_verdict": "ACCEPTED"}) is False


@needs_redis
def test_publish_reaches_a_subscriber() -> None:
    sid = uuid.uuid4()
    reader = redis.Redis.from_url(settings.redis_url)
    pubsub = reader.pubsub(ignore_subscribe_messages=True)
    try:
        pubsub.subscribe(channel(sid))
        pubsub.get_message(timeout=1)  # the subscribe confirmation
        assert publish_event(sid, {"type": "case", "position": 2, "verdict": "WRONG_ANSWER", "extra": 1})
        message = None
        for _ in range(5):
            message = pubsub.get_message(timeout=1)
            if message:
                break
        assert message is not None
        assert json.loads(message["data"]) == {"type": "case", "position": 2, "verdict": "WRONG_ANSWER"}
    finally:
        pubsub.close()
        reader.close()


def test_process_submission_publishes_events_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    events = record(monkeypatch)
    student_id, problem_id = prepare()  # 2 tests: position 1 visible, position 2 hidden
    process(make_submission(student_id, problem_id))

    assert [e["type"] for e in events] == ["status", "case", "case", "done"]
    assert events[0] == {"type": "status", "status": "RUNNING", "attempts": 1}
    assert (events[1]["position"], events[1]["is_hidden"], events[1]["verdict"]) == (1, False, "ACCEPTED")
    assert (events[2]["position"], events[2]["is_hidden"]) == (2, True)
    assert events[3] == {"type": "done", "status": "DONE", "final_verdict": "ACCEPTED"}
    for event in events:
        assert set(event) <= ALLOWED_KEYS  # no code, input or output ever travels


def test_infrastructure_failure_publishes_done_without_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args, **kwargs):
        raise GradingInfrastructureError("docker down")

    monkeypatch.setattr(submission_runner, "grade_case", broken)
    events = record(monkeypatch)
    student_id, problem_id = prepare()
    process(make_submission(student_id, problem_id))
    assert [e["type"] for e in events] == ["status", "done"]
    assert events[-1] == {"type": "done", "status": SubmissionStatus.FAILED_INTERNAL.value, "final_verdict": None}