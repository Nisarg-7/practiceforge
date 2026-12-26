import uuid

import pytest
from sqlalchemy import delete, func, select

from app.api import comments as comments_module
from app.db.session import SessionLocal
from app.models.audit_log import AuditLog, AuditOutcome
from app.models.review_comment import ReviewComment
from app.models.submission import Submission, SubmissionKind, SubmissionStatus, Verdict
from app.models.user import Role, User
from helpers import audit_rows, bearer, client, make_user
from test_submissions import setup_problem

CODE = "a = 1\nb = 2\nprint(a + b)"  # exactly 3 lines


def make_sub(student, problem_id: str, code: str = CODE) -> uuid.UUID:
    with SessionLocal() as session:
        submission = Submission(
            user_id=uuid.UUID(student.id),
            problem_id=uuid.UUID(problem_id),
            code=code,
            kind=SubmissionKind.SUBMIT,
            status=SubmissionStatus.DONE,
            final_verdict=Verdict.WRONG_ANSWER,
            attempts=1,
        )
        session.add(submission)
        session.commit()
        return submission.id


def prepare():
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    return instructor, student, make_sub(student, setup_problem(instructor))


def url(submission_id) -> str:
    return f"/api/v1/submissions/{submission_id}/comments"


def add(user, submission_id, line: int = 1, body: str = "Check this line."):
    return client.post(url(submission_id), json={"line_number": line, "body": body}, headers=bearer(user.token))


def read(user, submission_id):
    return client.get(url(submission_id), headers=bearer(user.token))


def remove(user, comment_id):
    return client.delete(f"/api/v1/comments/{comment_id}", headers=bearer(user.token))


def actions(user_id: str) -> set:
    return {(row.action, row.outcome) for row in audit_rows(user_id)}


def stored_count(submission_id) -> int:
    with SessionLocal() as session:
        return session.scalar(
            select(func.count()).select_from(ReviewComment).where(ReviewComment.submission_id == submission_id)
        ) or 0


# ---------- who may enter ----------

def test_requires_login() -> None:
    some_id = uuid.uuid4()
    assert client.get(url(some_id)).status_code == 401
    assert client.post(url(some_id), json={"line_number": 1, "body": "x"}).status_code == 401
    assert client.delete(f"/api/v1/comments/{some_id}").status_code == 401


def test_the_author_comments_and_the_student_reads_it() -> None:
    instructor, student, sid = prepare()
    created = add(instructor, sid, 2, "Why is b a constant?")
    assert created.status_code == 201
    body = created.json()
    assert (body["line_number"], body["body"], body["author_role"], body["can_delete"]) == (
        2, "Why is b a constant?", "INSTRUCTOR", True,
    )

    seen = read(student, sid)
    assert seen.status_code == 200
    data = seen.json()
    assert data["can_comment"] is False and len(data["items"]) == 1
    assert data["items"][0]["can_delete"] is False
    assert instructor.email not in seen.text  # only the role is shown
    assert read(instructor, sid).json()["can_comment"] is True
    with SessionLocal() as session:
        assert session.get(Submission, sid).final_verdict == Verdict.WRONG_ANSWER  #type: ignore


def test_an_admin_can_comment_on_any_submission() -> None:
    _, student, sid = prepare()
    admin = make_user(Role.ADMIN)
    created = add(admin, sid, 3, "Admin note")
    assert created.status_code == 201 and created.json()["author_role"] == "ADMIN"
    assert read(admin, sid).json()["can_comment"] is True
    assert len(read(student, sid).json()["items"]) == 1


def test_students_cannot_comment() -> None:
    _, student, sid = prepare()
    assert add(student, sid).status_code == 403
    assert ("authz.denied", AuditOutcome.DENIED) in actions(student.id)
    assert stored_count(sid) == 0


def test_another_instructor_gets_404_and_audit_rows() -> None:
    _, _, sid = prepare()
    other = make_user(Role.INSTRUCTOR)
    assert read(other, sid).status_code == 404
    assert add(other, sid).status_code == 404
    seen = actions(other.id)
    assert ("comment.read", AuditOutcome.DENIED) in seen
    assert ("comment.create", AuditOutcome.DENIED) in seen
    assert stored_count(sid) == 0


def test_another_student_cannot_read() -> None:
    _, _, sid = prepare()
    other = make_user()
    assert read(other, sid).status_code == 404
    assert ("comment.read", AuditOutcome.DENIED) in actions(other.id)


def test_an_instructor_can_read_but_not_write_on_their_own_submission_to_someone_elses_problem() -> None:
    author = make_user(Role.INSTRUCTOR)
    visitor = make_user(Role.INSTRUCTOR)
    sid = make_sub(visitor, setup_problem(author))
    assert read(visitor, sid).json()["can_comment"] is False
    assert add(visitor, sid).status_code == 403
    assert ("comment.create", AuditOutcome.DENIED) in actions(visitor.id)


def test_unknown_and_malformed_ids() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    headers = bearer(instructor.token)
    assert read(instructor, uuid.uuid4()).status_code == 404
    assert add(instructor, uuid.uuid4()).status_code == 404
    assert client.get(url("not-a-uuid"), headers=headers).status_code == 422
    assert remove(instructor, uuid.uuid4()).status_code == 404
    assert client.delete("/api/v1/comments/not-a-uuid", headers=headers).status_code == 422


# ---------- what may be written ----------

def test_the_line_must_exist_in_the_submission() -> None:
    instructor, _, sid = prepare()
    assert add(instructor, sid, 4).status_code == 400  # the code has 3 lines
    assert add(instructor, sid, 3).status_code == 201
    assert stored_count(sid) == 1


BAD_BODIES = {
    "line-zero": {"line_number": 0, "body": "x"},
    "line-negative": {"line_number": -1, "body": "x"},
    "line-text": {"line_number": "x", "body": "x"},
    "line-huge": {"line_number": 50001, "body": "x"},
    "missing-line": {"body": "x"},
    "missing-body": {"line_number": 1},
    "blank-body": {"line_number": 1, "body": "   "},
    "body-too-long": {"line_number": 1, "body": "x" * 2001},
    "extra-field": {"line_number": 1, "body": "x", "author_id": str(uuid.uuid4())},
    "nul-character": {"line_number": 1, "body": "a\u0000b"},
    "escape-character": {"line_number": 1, "body": "a\u001bb"},
}


@pytest.mark.parametrize("body", BAD_BODIES.values(), ids=BAD_BODIES.keys())
def test_invalid_comments_are_rejected(body: dict) -> None:
    instructor, _, sid = prepare()
    response = client.post(url(sid), json=body, headers=bearer(instructor.token))
    assert response.status_code == 422
    assert stored_count(sid) == 0


def test_text_is_trimmed_and_kept_as_plain_text() -> None:
    instructor, _, sid = prepare()
    created = add(instructor, sid, 1, "  <script>alert(1)</script>  ")
    assert created.status_code == 201
    assert created.json()["body"] == "<script>alert(1)</script>"  # stored as text; the UI never renders it as HTML


def test_a_submission_has_a_maximum_number_of_comments(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(comments_module, "MAX_COMMENTS_PER_SUBMISSION", 2)
    instructor, _, sid = prepare()
    assert [add(instructor, sid).status_code for _ in range(3)] == [201, 201, 400]


def test_comments_are_listed_by_line_then_time() -> None:
    instructor, student, sid = prepare()
    add(instructor, sid, 3, "third")
    add(instructor, sid, 1, "first-a")
    add(instructor, sid, 1, "first-b")
    bodies = [item["body"] for item in read(student, sid).json()["items"]]
    assert bodies == ["first-a", "first-b", "third"]


# ---------- deleting ----------

def test_the_author_can_delete_their_own_comment() -> None:
    instructor, student, sid = prepare()
    comment_id = add(instructor, sid).json()["id"]
    assert remove(instructor, comment_id).status_code == 204
    assert read(student, sid).json()["items"] == []
    assert ("comment.delete", AuditOutcome.ALLOWED) in actions(instructor.id)


def test_an_admin_can_delete_any_comment() -> None:
    instructor, student, sid = prepare()
    admin = make_user(Role.ADMIN)
    comment_id = add(instructor, sid).json()["id"]
    assert read(admin, sid).json()["items"][0]["can_delete"] is True
    assert remove(admin, comment_id).status_code == 204
    assert read(student, sid).json()["items"] == []


def test_the_student_owner_cannot_delete_a_comment() -> None:
    instructor, student, sid = prepare()
    comment_id = add(instructor, sid).json()["id"]
    assert remove(student, comment_id).status_code == 403
    assert ("comment.delete", AuditOutcome.DENIED) in actions(student.id)
    assert len(read(student, sid).json()["items"]) == 1


def test_strangers_cannot_delete_and_learn_nothing() -> None:
    instructor, _, sid = prepare()
    comment_id = add(instructor, sid).json()["id"]
    other = make_user(Role.INSTRUCTOR)
    real = remove(other, comment_id)
    missing = remove(other, uuid.uuid4())
    assert real.status_code == missing.status_code == 404
    assert real.json() == missing.json()  # an existing and a missing comment look identical
    assert stored_count(sid) == 1


# ---------- the database side ----------

def test_comments_are_deleted_with_their_submission() -> None:
    instructor, _, sid = prepare()
    add(instructor, sid)
    with SessionLocal() as session:
        session.execute(delete(Submission).where(Submission.id == sid))
        session.commit()
    assert stored_count(sid) == 0


def test_a_comment_survives_the_deletion_of_its_author() -> None:
    _, student, sid = prepare()
    admin = make_user(Role.ADMIN)
    assert add(admin, sid).status_code == 201
    with SessionLocal() as session:
        session.execute(delete(AuditLog).where(AuditLog.user_id == uuid.UUID(admin.id)))
        session.execute(delete(User).where(User.id == uuid.UUID(admin.id)))
        session.commit()
    items = read(student, sid).json()["items"]
    assert len(items) == 1 and items[0]["author_role"] == "REVIEWER"