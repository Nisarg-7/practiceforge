import uuid

import pytest
import redis

from app.core.config import settings
from app.models.audit_log import AuditOutcome
from app.models.user import Role
from app.services import rate_limit, submission_runner
from app.services.rate_limit import RateLimiterUnavailable
from helpers import audit_rows, bearer, client, make_user
from test_queue import needs_redis
from test_submission_runner import fake_grader, make_submission
from test_submissions import PROBLEMS, setup_problem

FIXED_NOW = 1_000_030.0  # 10 s into a minute window, so 50 s remain


@pytest.fixture
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rate_limit, "_now", lambda: FIXED_NOW)


def post(user, problem_id, kind: str = "submit", **extra):
    return client.post(
        f"{PROBLEMS}/{problem_id}/{kind}", json={"code": "print(1)", **extra}, headers=bearer(user.token)
    )


# ---------- the counter itself ----------

def test_allows_up_to_the_limit_then_denies(fixed_clock: None) -> None:
    user = uuid.uuid4()
    results = [rate_limit.check("t", user, 2) for _ in range(4)]
    assert [r.allowed for r in results] == [True, True, False, False]
    assert [r.count for r in results] == [1, 2, 3, 4]


def test_retry_after_counts_down_to_the_next_window(fixed_clock: None) -> None:
    assert rate_limit.check("t", uuid.uuid4(), 1).retry_after == 50


def test_a_new_window_resets_the_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    user = uuid.uuid4()
    monkeypatch.setattr(rate_limit, "_now", lambda: FIXED_NOW)
    assert rate_limit.check("t", user, 1).allowed
    assert not rate_limit.check("t", user, 1).allowed
    monkeypatch.setattr(rate_limit, "_now", lambda: FIXED_NOW + 60)
    assert rate_limit.check("t", user, 1).allowed


def test_users_and_scopes_are_independent(fixed_clock: None) -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    assert rate_limit.check("submissions", a, 1).allowed
    assert not rate_limit.check("submissions", a, 1).allowed
    assert rate_limit.check("submissions", b, 1).allowed  # another user
    assert rate_limit.check("ai", a, 1).allowed  # another scope


# ---------- through the API ----------

def test_api_returns_429_with_retry_after_and_audits_once(
    monkeypatch: pytest.MonkeyPatch, fixed_clock: None
) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    monkeypatch.setattr(settings, "rate_limit_submissions_per_minute", 2)
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)

    assert post(student, problem_id).status_code == 202
    assert post(student, problem_id).status_code == 202
    third = post(student, problem_id)
    fourth = post(student, problem_id)

    for response in (third, fourth):
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "50"
        assert response.json()["error"]["code"] == "RATE_LIMITED"
        assert "50 seconds" in response.json()["error"]["message"]
    denied = [r for r in audit_rows(student.id) if r.action == "rate_limit.exceeded"]
    assert len(denied) == 1  # one row per window, not one per request
    assert denied[0].outcome == AuditOutcome.DENIED


def test_run_and_submit_share_one_budget(monkeypatch: pytest.MonkeyPatch, fixed_clock: None) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    monkeypatch.setattr(settings, "rate_limit_submissions_per_minute", 2)
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)
    assert post(student, problem_id, "run").status_code == 202
    assert post(student, problem_id, "submit").status_code == 202
    assert post(student, problem_id, "run").status_code == 429


def test_other_users_are_not_affected(monkeypatch: pytest.MonkeyPatch, fixed_clock: None) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    monkeypatch.setattr(settings, "rate_limit_submissions_per_minute", 1)
    instructor = make_user(Role.INSTRUCTOR)
    one, two = make_user(), make_user()
    problem_id = setup_problem(instructor)
    assert post(one, problem_id).status_code == 202
    assert post(one, problem_id).status_code == 429
    assert post(two, problem_id).status_code == 202


def test_invalid_and_hidden_requests_do_not_use_the_budget(
    monkeypatch: pytest.MonkeyPatch, fixed_clock: None
) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    monkeypatch.setattr(settings, "rate_limit_submissions_per_minute", 1)
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)

    assert post(student, str(uuid.uuid4())).status_code == 404  # unknown problem
    assert post(student, problem_id, user_id="x").status_code == 422  # invalid body
    assert post(student, problem_id).status_code == 202  # the one allowed request is still there
    assert post(student, problem_id).status_code == 429


def test_limiter_down_fails_closed_with_503(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(key: str, ttl_seconds: int) -> int:
        raise RateLimiterUnavailable("connection refused to the redis host")

    monkeypatch.setattr(rate_limit, "_incr", broken)
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)
    response = post(student, problem_id)
    assert response.status_code == 503
    assert "redis" not in response.text.lower()  # internals stay in the server log
    listed = client.get("/api/v1/submissions", headers=bearer(student.token)).json()
    assert listed["total"] == 0  # nothing was stored or graded


# ---------- real Redis ----------

@needs_redis
def test_real_redis_counter_counts_and_expires() -> None:
    key = f"practiceforge:rl:test:{uuid.uuid4().hex}"
    try:
        assert [rate_limit._redis_incr(key, 5) for _ in range(3)] == [1, 2, 3]
        reader = redis.Redis.from_url(settings.redis_url)
        ttl = reader.ttl(key)
        assert 0 < ttl <= 5  #type: ignore 
        reader.close()
    finally:
        cleaner = redis.Redis.from_url(settings.redis_url)
        cleaner.delete(key)
        cleaner.close()