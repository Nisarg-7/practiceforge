import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect

from app.db.session import SessionLocal
from app.db.session import engine
from app.models.submission import Submission, SubmissionKind, SubmissionStatus, Verdict
from app.models.user import Role
from app.services import progress as progress_service
from helpers import bearer, client, make_user
from test_mastery import BAD, OK, grade, make_problem, topic_name

PROGRESS = "/api/v1/analytics/progress"
BASE = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def add(
    student,
    problem_id: str,
    verdict: Verdict | None,
    when: datetime,
    *,
    kind: SubmissionKind = SubmissionKind.SUBMIT,
    status: SubmissionStatus = SubmissionStatus.DONE,
    finished: bool = True,
) -> None:
    with SessionLocal() as session:
        session.add(
            Submission(
                user_id=uuid.UUID(student.id),
                problem_id=uuid.UUID(problem_id),
                code="print(1)",
                kind=kind,
                status=status,
                final_verdict=verdict,
                attempts=1,
                created_at=when,
                finished_at=when if finished else None,
            )
        )
        session.commit()


def add_series(student, problem_id: str, verdicts: list[Verdict]) -> None:
    """One finished Submit per verdict, one minute apart, oldest first."""
    for index, verdict in enumerate(verdicts):
        add(student, problem_id, verdict, BASE + timedelta(minutes=index))


def get_progress(user, **params):
    return client.get(PROGRESS, params=params, headers=bearer(user.token))


def topic_row(body: dict, name: str) -> dict:
    return next(item for item in body["topics"] if item["topic"] == name)


def setup(verdicts: list[Verdict] | None = None, topics: int = 1):
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    names = [topic_name() for _ in range(topics)]
    problem_id = make_problem(instructor, names)
    if verdicts:
        add_series(student, problem_id, verdicts)
    return instructor, student, problem_id, names


# ---------- access ----------

def test_requires_login() -> None:
    assert client.get(PROGRESS).status_code == 401


def test_a_new_student_gets_an_empty_dashboard() -> None:
    body = get_progress(make_user()).json()
    assert body["summary"] == {
        "submits": 0, "accepted": 0, "acceptance_rate": None,
        "problems_attempted": 0, "problems_solved": 0,
    }
    assert body["trend"] == [] and body["daily"] == [] and body["topics"] == []
    assert body["days"] == 30 and body["trend_window"] == progress_service.TREND_WINDOW


def test_only_your_own_data_is_returned() -> None:
    instructor, student, problem_id, _ = setup([BAD, OK, OK])
    other = make_user()
    assert get_progress(student).json()["summary"]["submits"] == 3
    other_body = get_progress(other).json()
    assert other_body["summary"]["submits"] == 0 and other_body["trend"] == []
    assert student.id not in get_progress(student).text  # no user ids in the answer


# ---------- what counts ----------

def test_only_finished_submits_with_a_verdict_count() -> None:
    instructor, student, problem_a, _ = setup()
    problem_b = make_problem(instructor, [topic_name()])
    add(student, problem_a, BAD, BASE)
    add(student, problem_a, OK, BASE + timedelta(minutes=1))
    add(student, problem_b, BAD, BASE + timedelta(minutes=2))
    # None of these may count:
    add(student, problem_a, OK, BASE, kind=SubmissionKind.RUN)  # practice
    add(student, problem_b, None, BASE, status=SubmissionStatus.FAILED_INTERNAL)  # no verdict
    add(student, problem_b, None, BASE, status=SubmissionStatus.QUEUED, finished=False)

    summary = get_progress(student).json()["summary"]
    assert summary == {
        "submits": 3, "accepted": 1, "acceptance_rate": 0.333,
        "problems_attempted": 2, "problems_solved": 1,
    }


def test_a_graded_submit_shows_up_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, problem_id, names = setup()
    grade(monkeypatch, student, problem_id, OK)
    grade(monkeypatch, student, problem_id, BAD)
    body = get_progress(student).json()
    assert (body["summary"]["submits"], body["summary"]["accepted"]) == (2, 1)
    assert [point["rolling_rate"] for point in body["trend"]] == [1.0, 0.5]
    assert topic_row(body, names[0])["attempts"] == 2


# ---------- the rolling window ----------

def test_the_rolling_rate_looks_at_the_last_ten_submits() -> None:
    _, student, _, _ = setup([BAD, BAD] + [OK] * 10)
    trend = get_progress(student).json()["trend"]
    assert [point["n"] for point in trend] == list(range(1, 13))  # oldest first
    rate = {point["n"]: point["rolling_rate"] for point in trend}
    assert rate[1] == 0.0 and rate[2] == 0.0
    assert rate[3] == 0.333  # BAD, BAD, OK
    assert rate[10] == 0.8  # submits 1 to 10: 8 accepted
    assert rate[11] == 0.9  # submits 2 to 11: 9 accepted
    assert rate[12] == 1.0  # submits 3 to 12: all accepted


def test_the_window_is_computed_before_the_limit_is_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(progress_service, "TREND_LIMIT", 5)
    _, student, _, _ = setup([BAD, BAD] + [OK] * 10)
    trend = get_progress(student).json()["trend"]
    assert [point["n"] for point in trend] == [8, 9, 10, 11, 12]
    assert trend[0]["rolling_rate"] == 0.75  # submit 8 still sees submits 1 to 8: 6 accepted of 8


# ---------- daily activity ----------

def test_daily_activity_uses_the_window_but_the_summary_counts_everything() -> None:
    _, student, problem_id, _ = setup()
    today = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
    two_days_ago, forty_days_ago = today - timedelta(days=2), today - timedelta(days=40)
    add(student, problem_id, OK, today)
    add(student, problem_id, OK, today + timedelta(minutes=1))
    add(student, problem_id, BAD, today + timedelta(minutes=2))
    add(student, problem_id, BAD, two_days_ago)
    add(student, problem_id, OK, forty_days_ago)

    body = get_progress(student, days=30).json()
    assert body["daily"] == [
        {"day": two_days_ago.date().isoformat(), "submits": 1, "accepted": 0},
        {"day": today.date().isoformat(), "submits": 3, "accepted": 2},
    ]
    assert body["summary"]["submits"] == 5 and body["summary"]["accepted"] == 3

    wide = get_progress(student, days=90).json()
    assert len(wide["daily"]) == 3  # the 40-day-old submit now falls inside the window


@pytest.mark.parametrize("days", [0, 6, 366, -1])
def test_days_outside_the_allowed_range_are_rejected(days: int) -> None:
    assert get_progress(make_user(), days=days).status_code == 422


@pytest.mark.parametrize("days", [7, 365])
def test_the_edges_of_the_allowed_range_work(days: int) -> None:
    assert get_progress(make_user(), days=days).status_code == 200


# ---------- first results versus latest results, per topic ----------

TOPIC_CASES = {
    "improving": ([BAD, BAD, BAD, OK, BAD, OK, OK, OK], 0.0, 1.0, 1.0, "improving"),
    "declining": ([OK, OK, OK, BAD, OK, BAD, BAD, BAD], 1.0, 0.0, -1.0, "declining"),
    "steady": ([OK, BAD, OK, BAD, OK, BAD, OK, OK], 0.667, 0.667, 0.0, "steady"),
}


@pytest.mark.parametrize("verdicts,first,latest,change,status", TOPIC_CASES.values(), ids=TOPIC_CASES.keys())
def test_topic_progress_compares_first_and_latest_results(
    verdicts: list, first: float, latest: float, change: float, status: str
) -> None:
    _, student, _, names = setup(verdicts)
    row = topic_row(get_progress(student).json(), names[0])
    assert row["attempts"] == 8
    assert (row["first_rate"], row["latest_rate"], row["change"], row["status"]) == (first, latest, change, status)


def test_six_attempts_is_enough_for_a_comparison() -> None:
    _, student, _, names = setup([BAD, BAD, BAD, OK, OK, OK])
    row = topic_row(get_progress(student).json(), names[0])
    assert (row["first_rate"], row["latest_rate"], row["status"]) == (0.0, 1.0, "improving")


def test_fewer_than_six_attempts_is_not_judged() -> None:
    _, student, _, names = setup([BAD, BAD, BAD, OK, OK])
    row = topic_row(get_progress(student).json(), names[0])
    assert row["attempts"] == 5
    assert (row["first_rate"], row["latest_rate"], row["change"]) == (None, None, None)
    assert row["status"] == "not_enough_data"


def test_a_problem_with_two_topics_counts_for_both() -> None:
    _, student, _, names = setup([OK, BAD], topics=2)
    body = get_progress(student).json()
    assert [item["topic"] for item in body["topics"]] == sorted(names)  # sorted by name
    assert all(item["attempts"] == 2 for item in body["topics"])


# ---------- the database side ----------

def test_the_analytics_index_exists() -> None:
    indexes = {item["name"]: item["column_names"] for item in inspect(engine).get_indexes("submissions")}
    assert indexes["ix_submissions_user_kind_finished"] == ["user_id", "kind", "status", "finished_at"]