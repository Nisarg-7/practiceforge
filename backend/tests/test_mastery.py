import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.session import SessionLocal
from app.models.submission import SubmissionKind, SubmissionStatus, Verdict
from app.models.topic import ProblemTopic, Topic
from app.models.topic_mastery import START_SCORE, TopicMastery
from app.models.user import Role
from app.services import mastery as mastery_service
from app.services import submission_runner
from app.services.grading import GradingInfrastructureError
from helpers import bearer, client, make_user
from test_submission_runner import fake_grader, load, make_submission, process

PROBLEMS = "/api/v1/problems"
MASTERY = "/api/v1/analytics/mastery"
OK, BAD = Verdict.ACCEPTED, Verdict.WRONG_ANSWER


def topic_name() -> str:
    return f"pt-{uuid.uuid4().hex[:8]}"  # the "pt-" prefix lets the test cleanup find these topics


def make_problem(instructor, topics: list[str]) -> str:
    body = {
        "title": "Mastery Problem",
        "statement_md": "Print the input.",
        "difficulty": "EASY",
        "time_limit_ms": 2000,
        "memory_limit_mb": 128,
        "is_published": False,
        "topics": topics,
    }
    created = client.post(PROBLEMS, json=body, headers=bearer(instructor.token))
    assert created.status_code == 201, created.text
    problem_id = created.json()["id"]
    for case in (
        {"input_data": "hello", "expected_output": "hello", "is_hidden": False},
        {"input_data": "x", "expected_output": "x", "is_hidden": True},
    ):
        added = client.post(f"{PROBLEMS}/{problem_id}/test-cases", json=case, headers=bearer(instructor.token))
        assert added.status_code == 201, added.text
    body["is_published"] = True
    updated = client.put(f"{PROBLEMS}/{problem_id}", json=body, headers=bearer(instructor.token))
    assert updated.status_code == 200, updated.text
    return problem_id


def grade(monkeypatch: pytest.MonkeyPatch, student, problem_id: str, verdict: Verdict, **fields) -> uuid.UUID:
    """Create a submission and grade it with a fake grader that gives every test this verdict."""
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(verdict))
    submission_id = make_submission(student.id, problem_id, **fields)
    process(submission_id)
    return submission_id


def rows_for(user_id: str) -> dict[str, TopicMastery]:
    with SessionLocal() as session:
        pairs = session.execute(
            select(TopicMastery, Topic.name)
            .join(Topic, Topic.id == TopicMastery.topic_id)
            .where(TopicMastery.user_id == uuid.UUID(user_id))
        ).all()
        return {name: row for row, name in pairs}


def snapshot(user_id: str) -> dict[str, tuple]:
    return {
        name: (row.attempts, row.failures, round(row.mastery_score, 4))
        for name, row in rows_for(user_id).items()
    }


def topic_id_for(problem_id: str) -> uuid.UUID:
    with SessionLocal() as session:
        return session.scalar(
            select(ProblemTopic.topic_id).where(ProblemTopic.problem_id == uuid.UUID(problem_id))
        ) #type: ignore 


def get_mastery(user):
    return client.get(MASTERY, headers=bearer(user.token))


# ---------- the formula ----------

def test_the_score_formula() -> None:
    assert mastery_service.next_score(50.0, True) == 65.0
    assert mastery_service.next_score(50.0, False) == 35.0
    assert mastery_service.next_score(100.0, True) == 100.0
    assert mastery_service.next_score(0.0, False) == 0.0


@pytest.mark.parametrize(
    "attempts,score,expected",
    [
        (0, 50.0, "not_enough_data"),
        (2, 10.0, "not_enough_data"),
        (3, 39.9, "weak"),
        (3, 40.0, "developing"),
        (5, 69.9, "developing"),
        (5, 70.0, "strong"),
    ],
)
def test_level_thresholds(attempts: int, score: float, expected: str) -> None:
    assert mastery_service.level_for(attempts, score) == expected


# ---------- what counts ----------

def test_an_accepted_submit_updates_every_topic_of_the_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    first, second = topic_name(), topic_name()
    grade(monkeypatch, student, make_problem(instructor, [first, second]), OK)
    rows = rows_for(student.id)
    assert set(rows) == {first, second}
    for row in rows.values():
        assert (row.attempts, row.failures) == (1, 0)
        assert row.mastery_score == pytest.approx(65.0)


def test_a_failed_submit_counts_a_failure_for_every_topic(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    first, second = topic_name(), topic_name()
    grade(monkeypatch, student, make_problem(instructor, [first, second]), BAD)
    for row in rows_for(student.id).values():
        assert (row.attempts, row.failures) == (1, 1)
        assert row.mastery_score == pytest.approx(35.0)


def test_run_submissions_do_not_count(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    sid = grade(monkeypatch, student, make_problem(instructor, [topic_name()]), BAD, kind=SubmissionKind.RUN)
    assert load(sid)[0].status == SubmissionStatus.DONE
    assert rows_for(student.id) == {}


def test_an_internal_failure_is_not_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args, **kwargs):
        raise GradingInfrastructureError("docker down")

    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    problem_id = make_problem(instructor, [topic_name()])
    monkeypatch.setattr(submission_runner, "grade_case", broken)
    sid = make_submission(student.id, problem_id)
    process(sid)
    assert load(sid)[0].status == SubmissionStatus.FAILED_INTERNAL
    assert rows_for(student.id) == {}  # no verdict, so nothing to count


def test_a_problem_without_topics_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    sid = grade(monkeypatch, student, make_problem(instructor, []), BAD)
    assert load(sid)[0].status == SubmissionStatus.DONE
    assert rows_for(student.id) == {}


def test_a_duplicate_job_does_not_count_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    name = topic_name()
    sid = grade(monkeypatch, student, make_problem(instructor, [name]), BAD)
    process(sid)  # the same job arrives again: a DONE submission is left alone
    assert rows_for(student.id)[name].attempts == 1


def test_the_score_follows_the_sequence_of_results(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    name = topic_name()
    problem_id = make_problem(instructor, [name])
    results = [OK, BAD, BAD, OK]
    score = START_SCORE
    for verdict in results:
        grade(monkeypatch, student, problem_id, verdict)
        score = mastery_service.next_score(score, verdict == OK)
    row = rows_for(student.id)[name]
    assert (row.attempts, row.failures) == (4, 2)
    assert row.mastery_score == pytest.approx(score)


def test_every_student_has_their_own_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, one, two = make_user(Role.INSTRUCTOR), make_user(), make_user()
    name = topic_name()
    problem_id = make_problem(instructor, [name])
    grade(monkeypatch, one, problem_id, OK)
    grade(monkeypatch, two, problem_id, BAD)
    assert rows_for(one.id)[name].mastery_score == pytest.approx(65.0)
    assert rows_for(two.id)[name].mastery_score == pytest.approx(35.0)


def test_a_mastery_failure_never_changes_the_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args, **kwargs):
        raise RuntimeError("mastery is broken")

    instructor, student = make_user(Role.INSTRUCTOR), make_user(), 
    problem_id = make_problem(instructor, [topic_name()])
    monkeypatch.setattr(submission_runner, "apply_submission", boom)
    sid = grade(monkeypatch, student, problem_id, BAD)
    submission, _ = load(sid)
    assert submission.status == SubmissionStatus.DONE and submission.final_verdict == BAD
    assert rows_for(student.id) == {}


# ---------- rebuilding ----------

def test_a_rebuild_gives_the_same_numbers_as_the_live_updates(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    problem_id = make_problem(instructor, [topic_name(), topic_name()])
    for verdict in (OK, BAD, OK, BAD):
        grade(monkeypatch, student, problem_id, verdict)
    live = snapshot(student.id)
    assert len(live) == 2

    with SessionLocal() as db:
        assert mastery_service.rebuild_mastery(db, user_id=uuid.UUID(student.id)) == 2
    assert snapshot(student.id) == live


def test_a_rebuild_removes_stale_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    problem_id = make_problem(instructor, [topic_name()])
    with SessionLocal() as session:
        session.add(
            TopicMastery(
                user_id=uuid.UUID(student.id), topic_id=topic_id_for(problem_id),
                attempts=5, failures=5, mastery_score=1.0,
            )
        )
        session.commit()
    assert len(rows_for(student.id)) == 1
    with SessionLocal() as db:
        assert mastery_service.rebuild_mastery(db, user_id=uuid.UUID(student.id)) == 0
    assert rows_for(student.id) == {}  # there are no submissions, so no mastery


def test_a_rebuild_for_one_student_leaves_others_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, one, two = make_user(Role.INSTRUCTOR), make_user(), make_user()
    problem_id = make_problem(instructor, [topic_name()])
    grade(monkeypatch, one, problem_id, OK)
    grade(monkeypatch, two, problem_id, BAD)
    before = snapshot(two.id)
    with SessionLocal() as db:
        mastery_service.rebuild_mastery(db, user_id=uuid.UUID(one.id))
    assert snapshot(two.id) == before


# ---------- the endpoint ----------

def test_the_endpoint_requires_login() -> None:
    assert client.get(MASTERY).status_code == 401


def test_a_new_student_has_no_mastery_yet() -> None:
    response = get_mastery(make_user())
    assert response.status_code == 200
    assert response.json() == {"topics": [], "weakest_topic": None}


def test_the_endpoint_lists_the_weakest_topic_first(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    weak, strong = topic_name(), topic_name()
    weak_problem, strong_problem = make_problem(instructor, [weak]), make_problem(instructor, [strong])
    for _ in range(3):
        grade(monkeypatch, student, weak_problem, BAD)
        grade(monkeypatch, student, strong_problem, OK)

    response = get_mastery(student)
    assert response.status_code == 200
    body = response.json()
    assert [item["topic"] for item in body["topics"]] == [weak, strong]
    assert body["weakest_topic"] == weak

    first, second = body["topics"]
    assert (first["level"], first["attempts"], first["failures"]) == ("weak", 3, 3)
    assert (second["level"], second["attempts"], second["failures"]) == ("strong", 3, 0)
    expected_weak = expected_strong = START_SCORE
    for _ in range(3):
        expected_weak = mastery_service.next_score(expected_weak, False)
        expected_strong = mastery_service.next_score(expected_strong, True)
    assert first["mastery_score"] == pytest.approx(expected_weak, abs=0.06)
    assert second["mastery_score"] == pytest.approx(expected_strong, abs=0.06)
    assert set(first) == {"topic", "attempts", "failures", "mastery_score", "level", "updated_at"}
    assert student.id not in response.text  # no user ids in the answer


def test_the_endpoint_never_shows_other_peoples_data(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, other = make_user(Role.INSTRUCTOR), make_user(), make_user()
    grade(monkeypatch, student, make_problem(instructor, [topic_name()]), BAD)
    assert len(get_mastery(student).json()["topics"]) == 1
    assert get_mastery(other).json()["topics"] == []


# ---------- the database rules ----------

DB_CASES = {
    "valid": (1, 1, 0.0, True),
    "negative-attempts": (-1, 0, 50.0, False),
    "more-failures-than-attempts": (1, 2, 50.0, False),
    "score-above-100": (1, 0, 100.5, False),
}


@pytest.mark.parametrize("attempts,failures,score,valid", DB_CASES.values(), ids=DB_CASES.keys())
def test_the_database_protects_the_numbers(attempts: int, failures: int, score: float, valid: bool) -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    topic_id = topic_id_for(make_problem(instructor, [topic_name()]))

    def insert() -> None:
        with SessionLocal() as session:
            session.add(
                TopicMastery(
                    user_id=uuid.UUID(student.id), topic_id=topic_id,
                    attempts=attempts, failures=failures, mastery_score=score,
                )
            )
            session.commit()

    if valid:
        insert()
    else:
        with pytest.raises(IntegrityError):
            insert()