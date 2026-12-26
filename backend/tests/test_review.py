import uuid

import pytest

from app.db.session import SessionLocal
from app.models.ai_explanation import AiExplanation, ExplanationSource, ReviewStatus
from app.models.audit_log import AuditOutcome
from app.models.submission import Verdict
from app.models.user import Role
from app.services import submission_runner
from app.services.ai_provider import FakeProvider
from helpers import audit_rows, bearer, client, make_user
from test_ai_explanations import by_source, use_provider
from test_explanations_api import explanations, failing_hidden_grader, prepare_submission
from test_submission_runner import fake_grader, load, process
from test_submissions import HIDDEN_VALUE

QUEUE = "/api/v1/review/explanations"


def ai_failure(monkeypatch: pytest.MonkeyPatch):
    """A failed submission with a PENDING AI explanation. Returns (instructor, student, submission_id, ai_id)."""
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    use_provider(monkeypatch, FakeProvider())
    instructor, student, sid = prepare_submission()
    process(sid)
    return instructor, student, sid, by_source(sid)[ExplanationSource.AI].id


def decide(user, explanation_id, decision):
    return client.patch(
        f"{QUEUE}/{explanation_id}", json={"decision": decision}, headers=bearer(user.token)
    )


def queue(user, **params):
    return client.get(QUEUE, params=params, headers=bearer(user.token))


def ids(response) -> list[str]:
    return [item["id"] for item in response.json()["items"]]


def student_sources(student, sid) -> list[str]:
    return [item["source"] for item in explanations(student, sid).json()]


def actions(user_id: str) -> list[str]:
    return [row.action for row in audit_rows(user_id)]


# ---------- who may enter ----------

def test_requires_login() -> None:
    some_id = uuid.uuid4()
    assert client.get(QUEUE).status_code == 401
    assert client.get(f"{QUEUE}/{some_id}").status_code == 401
    assert client.patch(f"{QUEUE}/{some_id}", json={"decision": "APPROVE"}).status_code == 401


def test_students_are_forbidden(monkeypatch: pytest.MonkeyPatch) -> None:
    _, student, _, ai_id = ai_failure(monkeypatch)
    assert queue(student).status_code == 403
    assert client.get(f"{QUEUE}/{ai_id}", headers=bearer(student.token)).status_code == 403
    assert decide(student, ai_id, "APPROVE").status_code == 403
    assert "authz.denied" in actions(student.id)


# ---------- the queue ----------

def test_the_author_sees_the_pending_ai_explanation(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, sid, ai_id = ai_failure(monkeypatch)
    response = queue(instructor, page_size=100)
    assert response.status_code == 200
    mine = [item for item in response.json()["items"] if item["submission_id"] == str(sid)]
    assert len(mine) == 1  # the template row is not listed
    item = mine[0]
    assert item["id"] == str(ai_id)
    assert (item["review_status"], item["model_name"], item["test_position"]) == ("PENDING", "fake", 1)
    assert item["verdict"] == "WRONG_ANSWER" and item["is_hidden"] is False
    assert "code" not in item  # the list carries no source code
    assert student.email not in response.text  # and no student identity


def test_other_instructors_do_not_see_it_but_an_admin_does(monkeypatch: pytest.MonkeyPatch) -> None:
    _, _, _, ai_id = ai_failure(monkeypatch)
    other = make_user(Role.INSTRUCTOR)
    admin = make_user(Role.ADMIN)
    assert str(ai_id) not in ids(queue(other, page_size=100))
    assert str(ai_id) in ids(queue(admin, page_size=100))


def test_status_filter_follows_decisions(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, _, _, ai_id = ai_failure(monkeypatch)
    assert str(ai_id) in ids(queue(instructor, page_size=100))
    assert decide(instructor, ai_id, "APPROVE").status_code == 200
    assert str(ai_id) not in ids(queue(instructor, status="PENDING", page_size=100))
    assert str(ai_id) in ids(queue(instructor, status="APPROVED", page_size=100))
    assert str(ai_id) not in ids(queue(instructor, status="REJECTED", page_size=100))


def test_query_validation() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    for params in ({"status": "BOGUS"}, {"page_size": 0}, {"page_size": 101}, {"page": 0}):
        assert queue(instructor, **params).status_code == 422


# ---------- decisions ----------

def test_approve_replaces_the_template_for_the_student(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, sid, ai_id = ai_failure(monkeypatch)
    assert student_sources(student, sid) == ["FALLBACK"]  # waiting for review

    response = decide(instructor, ai_id, "APPROVE")
    assert response.status_code == 200
    assert response.json()["review_status"] == "APPROVED" and response.json()["reviewed_at"] is not None
    assert student_sources(student, sid) == ["AI"]
    assert "explanation.approve" in actions(instructor.id)

    with SessionLocal() as session:
        stored = session.get(AiExplanation, ai_id)
        assert stored.reviewed_by == uuid.UUID(instructor.id) and stored.reviewed_at is not None #type: ignore 
    assert load(sid)[0].final_verdict == Verdict.WRONG_ANSWER  # a review never touches the verdict


def test_reject_keeps_the_template(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, sid, ai_id = ai_failure(monkeypatch)
    assert decide(instructor, ai_id, "REJECT").json()["review_status"] == "REJECTED"
    assert student_sources(student, sid) == ["FALLBACK"]
    assert "explanation.reject" in actions(instructor.id)
    assert str(ai_id) in ids(queue(instructor, status="REJECTED", page_size=100))


def test_a_decision_can_be_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, sid, ai_id = ai_failure(monkeypatch)
    decide(instructor, ai_id, "APPROVE")
    assert student_sources(student, sid) == ["AI"]
    decide(instructor, ai_id, "REJECT")  # a wrongly approved text can be taken back
    assert student_sources(student, sid) == ["FALLBACK"]
    decide(instructor, ai_id, "APPROVE")
    assert student_sources(student, sid) == ["AI"]


def test_repeating_a_decision_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, _, _, ai_id = ai_failure(monkeypatch)
    assert decide(instructor, ai_id, "APPROVE").status_code == 200
    assert decide(instructor, ai_id, "APPROVE").status_code == 200
    assert actions(instructor.id).count("explanation.approve") == 1  # logged once, not twice


def test_another_instructor_gets_404_and_an_audit_row(monkeypatch: pytest.MonkeyPatch) -> None:
    _, _, sid, ai_id = ai_failure(monkeypatch)
    other = make_user(Role.INSTRUCTOR)
    assert decide(other, ai_id, "APPROVE").status_code == 404
    assert client.get(f"{QUEUE}/{ai_id}", headers=bearer(other.token)).status_code == 404
    assert by_source(sid)[ExplanationSource.AI].review_status == ReviewStatus.PENDING  # untouched
    denied = {(row.action, row.outcome) for row in audit_rows(other.id)}
    assert ("explanation.review", AuditOutcome.DENIED) in denied
    assert ("explanation.review_read", AuditOutcome.DENIED) in denied


def test_an_admin_can_review(monkeypatch: pytest.MonkeyPatch) -> None:
    _, student, sid, ai_id = ai_failure(monkeypatch)
    admin = make_user(Role.ADMIN)
    assert decide(admin, ai_id, "APPROVE").status_code == 200
    assert student_sources(student, sid) == ["AI"]


def test_template_rows_cannot_be_reviewed(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, _, sid, _ = ai_failure(monkeypatch)
    template_id = by_source(sid)[ExplanationSource.FALLBACK].id
    assert decide(instructor, template_id, "REJECT").status_code == 409
    assert by_source(sid)[ExplanationSource.FALLBACK].review_status == ReviewStatus.APPROVED


BAD_BODIES = {
    "unknown-decision": {"decision": "MAYBE"},
    "missing-decision": {},
    "extra-field": {"decision": "APPROVE", "reviewed_by": "someone-else"},
    "wrong-type": {"decision": 1},
}


@pytest.mark.parametrize("body", BAD_BODIES.values(), ids=BAD_BODIES.keys())
def test_bad_decision_bodies_are_rejected(monkeypatch: pytest.MonkeyPatch, body: dict) -> None:
    instructor, _, sid, ai_id = ai_failure(monkeypatch)
    response = client.patch(f"{QUEUE}/{ai_id}", json=body, headers=bearer(instructor.token))
    assert response.status_code == 422
    assert by_source(sid)[ExplanationSource.AI].review_status == ReviewStatus.PENDING


def test_unknown_and_malformed_ids() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    headers = bearer(instructor.token)
    assert decide(instructor, uuid.uuid4(), "APPROVE").status_code == 404
    assert client.get(f"{QUEUE}/{uuid.uuid4()}", headers=headers).status_code == 404
    assert client.get(f"{QUEUE}/not-a-uuid", headers=headers).status_code == 422


# ---------- what the reviewer sees ----------

def test_detail_gives_context_without_identities(monkeypatch: pytest.MonkeyPatch) -> None:
    instructor, student, _, ai_id = ai_failure(monkeypatch)
    response = client.get(f"{QUEUE}/{ai_id}", headers=bearer(instructor.token))
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "print(1)"
    assert body["input_data"] == "hello" and body["expected_output"] == "hello"
    assert body["actual_output"] is not None
    assert "user_id" not in body and student.email not in response.text


def test_a_hidden_compile_error_review_never_exposes_hidden_data_to_the_student(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        submission_runner,
        "grade_case",
        failing_hidden_grader(Verdict.COMPILE_ERROR, "", "SyntaxError: invalid syntax"),
    )
    use_provider(monkeypatch, FakeProvider())
    instructor, student, sid = prepare_submission()
    process(sid)
    ai_id = by_source(sid)[ExplanationSource.AI].id  # compile errors are explained even on hidden tests

    detail = client.get(f"{QUEUE}/{ai_id}", headers=bearer(instructor.token)).json()
    assert detail["is_hidden"] is True and detail["input_data"] == HIDDEN_VALUE  # the author may see it

    assert decide(instructor, ai_id, "APPROVE").status_code == 200
    shown = explanations(student, sid)
    assert shown.json()[0]["source"] == "AI"
    assert HIDDEN_VALUE not in shown.text  # the student still gets text only