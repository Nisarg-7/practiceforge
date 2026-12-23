from collections.abc import Generator

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.audit_log import AuditLog
from app.models.problem import Problem
from app.models.topic import Topic
from app.models.user import User
from app.services import rate_limit

TEST_EMAIL_PATTERN = "%@pytest.example.com"
TEST_TOPIC_PATTERN = "pt-%"


@pytest.fixture
def db() -> Generator[Session, None, None]:
    """A DB session that is always rolled back, so tests leave no data behind."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture(autouse=True)
def cleanup_test_data() -> Generator[None, None, None]:
    """After every test, remove everything created by test users (order matters: FKs)."""
    yield
    with SessionLocal() as session:
        test_user_ids = select(User.id).where(User.email.like(TEST_EMAIL_PATTERN))
        session.execute(delete(AuditLog).where(AuditLog.user_id.in_(test_user_ids)))
        # Deleting problems also cascades to their test cases, topics links and submissions.
        session.execute(delete(Problem).where(Problem.author_id.in_(test_user_ids)))
        session.execute(delete(Topic).where(Topic.name.like(TEST_TOPIC_PATTERN)))
        session.execute(delete(User).where(User.email.like(TEST_EMAIL_PATTERN)))
        session.commit()


@pytest.fixture(autouse=True)
def inline_grading(monkeypatch: pytest.MonkeyPatch) -> None:
    """The older tests expect grading to finish inside the request.
    Queue tests switch back with settings.grading_mode = "queue"."""
    monkeypatch.setattr(settings, "grading_mode", "inline")


@pytest.fixture(autouse=True)
def memory_rate_limiter(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test gets a fresh in-memory counter, so tests never share a rate-limit budget
    and never depend on leftover Redis keys. The real Redis counter has its own test."""
    counters: dict[str, int] = {}

    def incr(key: str, ttl_seconds: int) -> int:
        counters[key] = counters.get(key, 0) + 1
        return counters[key]

    monkeypatch.setattr(rate_limit, "_incr", incr)


@pytest.fixture(autouse=True)
def quiet_live_events(monkeypatch: pytest.MonkeyPatch) -> None:
    """Grading tests must not broadcast on the real Redis (a running worker page might
    be listening). Event tests install their own recorder or use the real function."""
    monkeypatch.setattr("app.services.submission_runner.publish_event", lambda *args, **kwargs: True)


@pytest.fixture(autouse=True)
def no_ai_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never call a model, even if your .env sets AI_PROVIDER. AI tests install
    their own provider."""
    monkeypatch.setattr(settings, "ai_provider", "none")