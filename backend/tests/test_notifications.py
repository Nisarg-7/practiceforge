import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.db.session import SessionLocal
from app.models.audit_log import AuditOutcome
from app.models.notification import Notification, NotificationType
from app.models.submission import SubmissionKind, SubmissionStatus
from app.models.user import Role, User
from app.services import submission_runner
from app.services.grading import GradingInfrastructureError
from app.services.notifications import add_notification, clean_title
from helpers import audit_rows, bearer, client, make_user
from test_comments import add as add_comment
from test_comments import make_sub
from test_comments import prepare as comment_prepare
from test_mastery import BAD, OK, grade, make_problem, topic_name
from test_review import ai_failure
from test_review import decide as review_decide
from test_submission_runner import load, make_submission, process
from test_submissions import setup_problem

NOTES = "/api/v1/notifications"


def notes(user, **params):
    return client.get(NOTES, params=params, headers=bearer(user.token))


def unread(user) -> int:
    return client.get(f"{NOTES}/unread-count", headers=bearer(user.token)).json()["unread"]


def mark(user, notification_id):
    return client.patch(f"{NOTES}/{notification_id}/read", headers=bearer(user.token))


def types(user) -> list[str]:
    return [item["type"] for item in notes(user, page_size=50).json()["items"]]


def insert_note(user_id: str, *, message: str = "hello", link: str | None = "/problems",
                read: bool = False, when: datetime | None = None) -> uuid.UUID:
    with SessionLocal() as session:
        note = Notification(
            user_id=uuid.UUID(user_id),
            type=NotificationType.REVIEW_COMMENT,
            message=message,
            link=link,
            read_at=datetime.now(timezone.utc) if read else None,
        )
        if when is not None:
            note.created_at = when
        session.add(note)
        session.commit()
        return note.id


def student_problem():
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    return instructor, student, make_problem(instructor, [topic_name()])


# ---------- access ----------

def test_requires_login() -> None:
    some_id = uuid.uuid4()
    assert client.get(NOTES).status_code == 401
    assert client.get(f"{NOTES}/unread-count").status_code == 401
    assert client.post(f"{NOTES}/read-all").status_code == 401
    assert client.patch(f"{NOTES}/{some_id}/read").status_code == 401


def test_a_new_user_has_no_notifications() -> None:
    body = notes(make_user()).json()
    assert body["items"] == [] and body["total"] == 0 and body["unread"] == 0


# ---------- graded notifications ----------

def test_an_accepted_submit_notifies_the_student(monkeypatch: pytest.MonkeyPatch) -> None:
    _, student, problem_id = student_problem()
    sid = grade(monkeypatch, student, problem_id, OK)
    body = notes(student).json()
    assert body["total"] == 1 and body["unread"] == 1
    item = body["items"][0]
    assert item["type"] == "SUBMISSION_GRADED" and item["read"] is False
    assert "Mastery Problem" in item["message"] and "Accepted" in item["message"]
    assert item["link"] == f"/submissions/{sid}"
    assert unread(student) == 1


def test_a_failed_submit_names_the_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    _, student, problem_id = student_problem()
    grade(monkeypatch, student, problem_id, BAD)
    assert "Wrong Answer" in notes(student).json()["items"][0]["message"]


def test_run_submissions_do_not_notify(monkeypatch: pytest.MonkeyPatch) -> None:
    _, student, problem_id = student_problem()
    grade(monkeypatch, student, problem_id, BAD, kind=SubmissionKind.RUN)
    assert notes(student).json()["total"] == 0


def test_an_internal_failure_notifies_honestly(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args, **kwargs):
        raise GradingInfrastructureError("docker down")

    _, student, problem_id = student_problem()
    monkeypatch.setattr(submission_runner, "grade_case", broken)
    sid = make_submission(student.id, problem_id)
    process(sid)
    item = notes(student).json()["items"][0]
    assert item["type"] == "SUBMISSION_FAILED"
    assert "not a verdict" in item["message"] and "docker" not in item["message"].lower()


def test_a_duplicate_job_does_not_notify_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    _, student, problem_id = student_problem()
    sid = grade(monkeypatch, student, problem_id, OK)
    process(sid)  # the same job arrives again: a DONE submission is left alone
    assert notes(student).json()["total"] == 1


def test_a_notification_failure_never_changes_the_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args, **kwargs):
        raise RuntimeError("notifications are broken")

    _, student, problem_id = student_problem()
    monkeypatch.setattr(submission_runner, "add_notification", boom)
    sid = grade(monkeypatch, student, problem_id, BAD)
    submission, _ = load(sid)
    assert submission.status == SubmissionStatus.DONE and submission.final_verdict == BAD
    assert notes(student).json()["total"] == 0


# ---------- comment and approval notifications ----------

def test_comments_notify_the_owner_once_while_unread() -> None:
    instructor, student, sid = comment_prepare()
    assert add_comment(instructor, sid, 1, "first").status_code == 201
    assert add_comment(instructor, sid, 2, "second").status_code == 201
    body = notes(student).json()
    assert [item["type"] for item in body["items"]] == ["REVIEW_COMMENT"] and body["unread"] == 1
    assert body["items"][0]["link"] == f"/submissions/{sid}"

    mark(student, body["items"][0]["id"])  # once it is read, the next comment notifies again
    assert add_comment(instructor, sid, 3, "third").status_code == 201
    assert notes(student).json()["total"] == 2


def test_commenting_on_your_own_submission_does_not_notify_you() -> None:
    instructor, admin = make_user(Role.INSTRUCTOR), make_user(Role.ADMIN)
    sid = make_sub(admin, setup_problem(instructor))
    assert add_comment(admin, sid, 1, "note to self").status_code == 201
    assert notes(admin).json()["total"] == 0


def test_approving_an_explanation_notifies_the_student(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, sid, ai_id = ai_failure(monkeypatch)
    assert "EXPLANATION_APPROVED" not in types(student)
    assert review_decide(instructor, ai_id, "APPROVE").status_code == 200
    approved = [i for i in notes(student, page_size=50).json()["items"] if i["type"] == "EXPLANATION_APPROVED"]
    assert len(approved) == 1 and approved[0]["link"] == f"/submissions/{sid}"


def test_rejecting_an_explanation_is_silent(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, _, ai_id = ai_failure(monkeypatch)
    assert review_decide(instructor, ai_id, "REJECT").status_code == 200
    assert "EXPLANATION_APPROVED" not in types(student)


def test_repeating_an_approval_notifies_once(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, _, ai_id = ai_failure(monkeypatch)
    review_decide(instructor, ai_id, "APPROVE")
    review_decide(instructor, ai_id, "APPROVE")
    assert types(student).count("EXPLANATION_APPROVED") == 1


# ---------- reading ----------

def test_mark_read_is_idempotent_and_updates_the_count() -> None:
    student = make_user()
    first, _second = insert_note(student.id), insert_note(student.id)
    assert unread(student) == 2
    response = mark(student, first)
    assert response.status_code == 200 and response.json()["read"] is True
    assert unread(student) == 1
    assert mark(student, first).status_code == 200  # again: no error, no change
    assert unread(student) == 1


def test_other_users_cannot_mark_read_and_learn_nothing() -> None:
    owner, other = make_user(), make_user()
    note_id = insert_note(owner.id)
    real, missing = mark(other, note_id), mark(other, uuid.uuid4())
    assert real.status_code == missing.status_code == 404
    assert real.json() == missing.json()  # an existing and a missing id look identical
    assert unread(owner) == 1
    assert ("notification.read", AuditOutcome.DENIED) in {(r.action, r.outcome) for r in audit_rows(other.id)}


def test_read_all_only_touches_your_own() -> None:
    one, two = make_user(), make_user()
    insert_note(one.id), insert_note(one.id), insert_note(two.id)
    first = client.post(f"{NOTES}/read-all", headers=bearer(one.token))
    assert first.status_code == 200 and first.json() == {"marked": 2}
    assert unread(one) == 0 and unread(two) == 1
    assert client.post(f"{NOTES}/read-all", headers=bearer(one.token)).json() == {"marked": 0}    
# ---------- listing ----------

def test_list_order_filter_and_paging() -> None:
    student = make_user()
    now = datetime.now(timezone.utc)
    for index in range(3):  # n0 is the oldest and already read
        insert_note(student.id, message=f"n{index}", when=now - timedelta(minutes=10 - index), read=(index == 0))

    body = notes(student).json()
    assert [item["message"] for item in body["items"]] == ["n2", "n1", "n0"]  # newest first
    assert body["total"] == 3 and body["unread"] == 2

    only_unread = notes(student, unread_only=True).json()
    assert [item["message"] for item in only_unread["items"]] == ["n2", "n1"]
    assert only_unread["total"] == 2 and only_unread["unread"] == 2

    second_page = notes(student, page=2, page_size=2).json()
    assert [item["message"] for item in second_page["items"]] == ["n0"] and second_page["total"] == 3


def test_page_parameters_are_validated() -> None:
    student = make_user()
    for params in ({"page_size": 0}, {"page_size": 51}, {"page": 0}):
        assert notes(student, **params).status_code == 422


def test_you_only_see_your_own_notifications() -> None:
    owner, other = make_user(), make_user()
    insert_note(owner.id, message="private")
    assert notes(other).json()["total"] == 0
    assert "private" not in notes(other).text


# ---------- the database and service rules ----------

LINKS = {
    "internal-path": ("/submissions/1", True),
    "absolute-url": ("https://evil.example/x", False),
    "protocol-relative": ("//evil.example/x", False),
    "javascript": ("javascript:alert(1)", False),
    "no-leading-slash": ("submissions/1", False),
}


@pytest.mark.parametrize("link,valid", LINKS.values(), ids=LINKS.keys())
def test_the_database_only_accepts_internal_links(link: str, valid: bool) -> None:
    student = make_user()

    def insert() -> None:
        with SessionLocal() as session:
            session.add(
                Notification(
                    user_id=uuid.UUID(student.id), type=NotificationType.REVIEW_COMMENT, message="m", link=link
                )
            )
            session.commit()

    if valid:
        insert()
    else:
        with pytest.raises(IntegrityError):
            insert()


def test_the_database_rejects_an_empty_message() -> None:
    student = make_user()
    with pytest.raises(IntegrityError):
        insert_note(student.id, message="")


"""def test_dedupe_applies_only_while_unread() -> None:
    student = make_user()
    user_id = uuid.UUID(student.id)

    def add_one() -> bool:
        with SessionLocal() as db:
            created = add_notification(
                db, user_id=user_id, type=NotificationType.REVIEW_COMMENT,
                message="m", link="/problems", dedupe_key="k1",
            )
            db.commit()
            return created

    assert [add_one(), add_one()] == [True, False]
    mark(student, notes(student).json()["items"][0]["id"])
    assert add_one() is True  # the first one was read, so a new one is allowed
    assert notes(student).json()["total"] == 2"""


def test_the_service_rejects_unsafe_links() -> None:
    with SessionLocal() as db:
        for link in ("//evil.example", "http://evil.example", "x", "/" + "a" * 200):
            with pytest.raises(ValueError):
                add_notification(
                    db, user_id=uuid.uuid4(), type=NotificationType.REVIEW_COMMENT, message="m", link=link
                )


def test_titles_are_cleaned_before_they_enter_a_message() -> None:
    assert clean_title("  Two   Sum\n\t") == "Two Sum"
    assert clean_title("a\x00b\x1b[31m") == "a?b?[31m"
    assert clean_title("") == "a problem" and clean_title(None) == "a problem"
    long_title = clean_title("x" * 150)
    assert len(long_title) == 100 and long_title.endswith("…")


def test_long_messages_are_clipped() -> None:
    student = make_user()
    with SessionLocal() as db:
        add_notification(
            db, user_id=uuid.UUID(student.id), type=NotificationType.REVIEW_COMMENT,
            message="x" * 900, link="/problems",
        )
        db.commit()
    assert len(notes(student).json()["items"][0]["message"]) <= 500


def test_notifications_are_deleted_with_their_user() -> None:
    student = make_user()
    insert_note(student.id)
    with SessionLocal() as session:
        session.execute(delete(User).where(User.id == uuid.UUID(student.id)))
        session.commit()
        count = session.scalar(
            select(func.count()).select_from(Notification).where(Notification.user_id == uuid.UUID(student.id))
        )
    assert count == 0