import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, func, select

from app.core.config import Settings, settings
from app.db.session import SessionLocal
from app.models.audit_log import AuditLog
from app.services import rate_limit
from app.services.rate_limit import RateLimiterUnavailable
from helpers import PASSWORD, client, new_email

LOGIN = "/api/v1/auth/login"
REGISTER = "/api/v1/auth/register"
FIXED_NOW = 1_000_030.0  # 10 s into a minute window, so 50 s remain
BASE_SETTINGS = {"database_url": "postgresql://x", "jwt_secret_key": "x" * 32}
EMAIL_LIMIT = "rate_limit_login_per_email_per_minute"
IP_LIMIT = "rate_limit_login_per_ip_per_minute"


@pytest.fixture(autouse=True)
def fixed_clock_and_cleanup(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(rate_limit, "_now", lambda: FIXED_NOW)
    yield
    # Anonymous audit rows have no user, so the shared test cleanup cannot find them.
    with SessionLocal() as session:
        session.execute(
            delete(AuditLog).where(
                AuditLog.action == "auth.login_rate_limited",
                AuditLog.user_id.is_(None),
                AuditLog.ip_address == "testclient",
            )
        )
        session.commit()


def attempt(email: str, password: str = "wrong-password-1"):
    return client.post(LOGIN, json={"email": email, "password": password})


def registered() -> str:
    email = new_email()
    assert client.post(REGISTER, json={"email": email, "password": PASSWORD}).status_code == 201
    return email


def count_limited() -> int:
    with SessionLocal() as session:
        return session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.action == "auth.login_rate_limited",
                AuditLog.user_id.is_(None),
                AuditLog.ip_address == "testclient",
            )
        ) or 0


def test_too_many_attempts_for_one_email_are_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, EMAIL_LIMIT, 3)
    email = registered()
    assert [attempt(email).status_code for _ in range(3)] == [401, 401, 401]
    blocked = attempt(email)
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "50"
    error = blocked.json()["error"]
    assert error["code"] == "RATE_LIMITED"
    assert "Too many login attempts" in error["message"] and "50 seconds" in error["message"]


def test_the_correct_password_is_also_blocked_while_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, EMAIL_LIMIT, 2)
    email = registered()
    attempt(email)
    attempt(email)
    assert attempt(email, PASSWORD).status_code == 429  # an attacker who guesses right is blocked too


def test_an_unknown_email_is_limited_exactly_like_a_real_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, EMAIL_LIMIT, 2)
    real, ghost = registered(), f"nobody-{uuid.uuid4().hex[:8]}@pytest.example.com"
    for email in (real, ghost):
        assert [attempt(email).status_code for _ in range(2)] == [401, 401]
    blocked_real, blocked_ghost = attempt(real), attempt(ghost)
    assert blocked_real.status_code == blocked_ghost.status_code == 429
    assert blocked_real.json() == blocked_ghost.json()  # nothing reveals which account exists
    assert blocked_real.headers["Retry-After"] == blocked_ghost.headers["Retry-After"]


def test_one_blocked_email_does_not_block_another(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, EMAIL_LIMIT, 2)
    one, two = registered(), registered()
    attempt(one)
    attempt(one)
    assert attempt(one).status_code == 429
    assert attempt(two, PASSWORD).status_code == 200


def test_one_ip_address_cannot_try_unlimited_accounts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, IP_LIMIT, 3)
    codes = [attempt(f"x{i}-{uuid.uuid4().hex[:6]}@pytest.example.com").status_code for i in range(5)]
    assert codes == [401, 401, 401, 429, 429]


def test_a_broken_limiter_fails_closed_with_503(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(key: str, ttl_seconds: int) -> int:
        raise RateLimiterUnavailable("connection refused to the redis host")

    monkeypatch.setattr(rate_limit, "_incr", broken)
    response = attempt(new_email(), PASSWORD)
    assert response.status_code == 503
    assert "redis" not in response.text.lower()  # internals stay in the server log


def test_the_budget_returns_in_the_next_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, EMAIL_LIMIT, 1)
    email = registered()
    assert attempt(email).status_code == 401
    assert attempt(email).status_code == 429
    monkeypatch.setattr(rate_limit, "_now", lambda: FIXED_NOW + 60)
    assert attempt(email).status_code == 401  # a new minute, a fresh budget


def test_successful_logins_count_as_attempts_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, EMAIL_LIMIT, 2)
    email = registered()
    assert [attempt(email, PASSWORD).status_code for _ in range(2)] == [200, 200]
    assert attempt(email, PASSWORD).status_code == 429


def test_the_first_denial_of_a_window_is_audited_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, EMAIL_LIMIT, 2)
    email = registered()
    before = count_limited()
    for _ in range(5):  # attempts 3, 4 and 5 are denied
        attempt(email)
    assert count_limited() == before + 1  # one row for the window, not three


@pytest.mark.parametrize("field", [EMAIL_LIMIT, IP_LIMIT])
def test_the_limits_must_be_sensible(field: str) -> None:
    with pytest.raises(ValidationError):
        Settings(**BASE_SETTINGS, **{field: 0}) #type: ignore 


def test_only_a_hash_of_the_email_reaches_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    keys: list[str] = []

    def record(key: str, ttl_seconds: int) -> int:
        keys.append(key)
        return 1

    monkeypatch.setattr(rate_limit, "_incr", record)
    email = new_email()
    assert attempt(email).status_code == 401
    assert any(":login_ip:" in key for key in keys) and any(":login_email:" in key for key in keys)
    assert all(email not in key for key in keys)