import uuid

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.db.session import SessionLocal
from app.models.ai_explanation import AiExplanation, ExplanationSource, ReviewStatus
from app.models.audit_log import AuditOutcome
from app.models.case_result import CaseResult
from app.models.submission import Submission, SubmissionStatus, Verdict
from app.models.user import Role
from app.services import submission_runner
from app.services.grading import CaseOutcome
from helpers import audit_rows, bearer, client, make_user
from test_submission_runner import fake_grader, load, make_submission, process
from test_submissions import HIDDEN_VALUE, setup_problem


def prepare_submission():
    """Problem with 2 tests (position 1 visible, position 2 hidden) and one QUEUED submission."""
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)
    return instructor, student, make_submission(student.id, problem_id)


def explanations(user, submission_id):
    return client.get(f"/api/v1/submissions/{submission_id}/explanations", headers=bearer(user.token))


def failing_hidden_grader(verdict=Verdict.WRONG_ANSWER, actual="LEAKED-ACTUAL", error=None):
    """The visible test passes; the hidden test fails with the given outputs."""

    def grade(code, case, *, time_limit_ms, memory_limit_mb) -> CaseOutcome:
        if case.is_hidden:
            return CaseOutcome(case.id, verdict, actual, error, 5, 1000)
        return CaseOutcome(case.id, Verdict.ACCEPTED, "hello", None, 5, 1000)

    return grade


def explanation_count(submission_id) -> int:
    with SessionLocal() as session:
        return session.scalar(
            select(func.count())
            .select_from(AiExplanation)
            .join(CaseResult, CaseResult.id == AiExplanation.test_result_id)
            .where(CaseResult.submission_id == submission_id)
        ) or 0


def first_result_id(submission_id) -> uuid.UUID:
    with SessionLocal() as session:
        return session.scalar(select(CaseResult.id).where(CaseResult.submission_id == submission_id).limit(1)) #type: ignore 


def test_requires_login() -> None:
    assert client.get(f"/api/v1/submissions/{uuid.uuid4()}/explanations").status_code == 401


def test_failed_visible_test_gets_an_approved_template_explanation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    _, student, sid = prepare_submission()
    process(sid)
    response = explanations(student, sid)
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    item = items[0]
    assert item["source"] == "FALLBACK"
    assert item["review_status"] == "APPROVED"
    assert item["model_name"] == "template"
    assert item["test_position"] == 1 and item["is_hidden"] is False
    assert "hello" in item["explanation"]  # the expected value of the visible test


def test_accepted_submission_has_no_explanation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    _, student, sid = prepare_submission()
    process(sid)
    assert explanations(student, sid).json() == []


def test_hidden_failure_leaks_nothing_to_anyone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", failing_hidden_grader())
    instructor, student, sid = prepare_submission()
    process(sid)
    for viewer in (student, instructor):
        response = explanations(viewer, sid)
        assert response.status_code == 200
        assert response.json()[0]["is_hidden"] is True
        assert HIDDEN_VALUE not in response.text
        assert "LEAKED-ACTUAL" not in response.text


def test_hidden_runtime_error_text_is_not_echoed(monkeypatch: pytest.MonkeyPatch) -> None:
    error = f"ValueError: invalid literal for int(): '{HIDDEN_VALUE}'"
    monkeypatch.setattr(
        submission_runner, "grade_case", failing_hidden_grader(Verdict.RUNTIME_ERROR, "", error)
    )
    _, student, sid = prepare_submission()
    process(sid)
    response = explanations(student, sid)
    assert len(response.json()) == 1
    assert HIDDEN_VALUE not in response.text


def test_only_the_first_failure_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    _, student, sid = prepare_submission()
    process(sid)  # both tests fail
    items = explanations(student, sid).json()
    assert len(items) == 1 and items[0]["test_position"] == 1


def test_a_retry_replaces_the_explanation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    _, student, sid = prepare_submission()
    process(sid)
    with SessionLocal() as session:  # a crashed worker leaves the submission unfinished
        session.get(Submission, sid).status = SubmissionStatus.RUNNING #type: ignore 
        session.commit()
    process(sid)
    assert load(sid)[0].attempts == 2
    assert explanation_count(sid) == 1  # replaced, not duplicated


def test_pending_explanations_are_hidden_from_the_student(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    instructor, student, sid = prepare_submission()
    admin = make_user(Role.ADMIN)
    process(sid)
    with SessionLocal() as session:
        session.execute(
            update(AiExplanation)
            .where(AiExplanation.test_result_id.in_(select(CaseResult.id).where(CaseResult.submission_id == sid)))
            .values(review_status=ReviewStatus.PENDING)
        )
        session.commit()

    assert explanations(student, sid).json() == []
    for reviewer in (instructor, admin):
        items = explanations(reviewer, sid).json()
        assert len(items) == 1 and items[0]["review_status"] == "PENDING"


def test_strangers_get_404_and_the_attempt_is_audited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    _, _, sid = prepare_submission()
    other_student = make_user()
    other_instructor = make_user(Role.INSTRUCTOR)  # not the problem's author
    process(sid)
    for stranger in (other_student, other_instructor):
        assert explanations(stranger, sid).status_code == 404
    assert ("explanation.read", AuditOutcome.DENIED) in {
        (r.action, r.outcome) for r in audit_rows(other_student.id)
    }


def test_unknown_and_malformed_ids() -> None:
    student = make_user()
    assert explanations(student, uuid.uuid4()).status_code == 404
    assert explanations(student, "not-a-uuid").status_code == 422


def test_a_failure_while_explaining_never_changes_the_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    monkeypatch.setattr(submission_runner, "create_explanation", explode)
    _, student, sid = prepare_submission()
    process(sid)
    submission, _ = load(sid)
    assert submission.status == SubmissionStatus.DONE
    assert submission.final_verdict == Verdict.WRONG_ANSWER
    assert explanations(student, sid).json() == []


def test_database_rejects_confidence_out_of_range(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader())
    _, _, sid = prepare_submission()
    process(sid)
    with pytest.raises(IntegrityError):
        with SessionLocal() as session:
            session.add(
                AiExplanation(
                    test_result_id=first_result_id(sid),
                    source=ExplanationSource.AI,
                    model_name="x",
                    model_version="1",
                    explanation="a",
                    hint="b",
                    confidence=1.5,
                )
            )
            session.commit()


def test_database_allows_only_one_explanation_per_result_and_source(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    _, _, sid = prepare_submission()
    process(sid)  # already created the FALLBACK explanation for position 1
    with pytest.raises(IntegrityError):
        with SessionLocal() as session:
            first = session.scalar(
                select(CaseResult.id)
                .join(AiExplanation, AiExplanation.test_result_id == CaseResult.id)
                .where(CaseResult.submission_id == sid)
            )
            session.add(
                AiExplanation(
                    test_result_id=first,
                    source=ExplanationSource.FALLBACK,
                    model_name="x",
                    model_version="1",
                    explanation="a",
                    hint="b",
                    confidence=0.5,
                )
            )
            session.commit()