import csv
import io
import uuid
from datetime import timedelta

import pytest

from app.api import admin as admin_module
from app.models.audit_log import AuditOutcome
from app.models.submission import SubmissionKind, SubmissionStatus
from app.models.user import Role
from app.services import reports
from helpers import PASSWORD, audit_rows, bearer, client, make_user
from test_mastery import BAD, OK, topic_name
from test_progress import BASE, add

PROBLEMS = "/api/v1/problems"
LOGIN = "/api/v1/auth/login"
REGISTER = "/api/v1/auth/register"
REPORT = "/api/v1/analytics/report.csv"
AUDIT_EXPORT = "/api/v1/admin/audit-logs/export.csv"
HEADER = ["n", "finished_at_utc", "problem", "topics", "verdict"]
AUDIT_HEADER = ["time_utc", "user_email", "action", "outcome", "target_type", "target_id", "ip_address"]


def parse(response) -> list[list[str]]:
    return list(csv.reader(io.StringIO(response.text)))


def get_report(user):
    return client.get(REPORT, headers=bearer(user.token))


def export(admin, **params):
    return client.get(AUDIT_EXPORT, params=params, headers=bearer(admin.token))


def titled_problem(instructor, title: str, topics: list[str]) -> str:
    body = {
        "title": title,
        "statement_md": "Print the input.",
        "difficulty": "EASY",
        "time_limit_ms": 2000,
        "memory_limit_mb": 128,
        "is_published": False,
        "topics": topics,
    }
    created = client.post(PROBLEMS, json=body, headers=bearer(instructor.token))
    assert created.status_code == 201, created.text
    return created.json()["id"]


# ---------- the student report ----------

def test_the_report_requires_login() -> None:
    assert client.get(REPORT).status_code == 401


def test_a_new_student_gets_only_the_header() -> None:
    assert parse(get_report(make_user())) == [HEADER]


def test_the_report_is_a_private_download() -> None:
    response = get_report(make_user())
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="practiceforge-progress.csv"'
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_the_report_lists_finished_submits_oldest_first() -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    names = sorted([topic_name(), topic_name()])
    problem_id = titled_problem(instructor, "Two Sum", names)
    add(student, problem_id, BAD, BASE)
    add(student, problem_id, OK, BASE + timedelta(minutes=1))
    # None of these may appear:
    add(student, problem_id, OK, BASE, kind=SubmissionKind.RUN)
    add(student, problem_id, None, BASE, status=SubmissionStatus.FAILED_INTERNAL)
    add(student, problem_id, None, BASE, status=SubmissionStatus.QUEUED, finished=False)

    rows = parse(get_report(student))
    assert rows == [
        HEADER,
        ["1", "2026-12-01T12:00:00+00:00", "Two Sum", "; ".join(names), "WRONG_ANSWER"],
        ["2", "2026-12-01T12:01:00+00:00", "Two Sum", "; ".join(names), "ACCEPTED"],
    ]


def test_the_report_contains_only_your_own_submissions() -> None:
    instructor, one, two = make_user(Role.INSTRUCTOR), make_user(), make_user()
    problem_id = titled_problem(instructor, "Shared Problem", [topic_name()])
    add(one, problem_id, OK, BASE)
    add(two, problem_id, BAD, BASE)
    add(two, problem_id, BAD, BASE + timedelta(minutes=1))
    assert [row[4] for row in parse(get_report(one))[1:]] == ["ACCEPTED"]
    assert [row[4] for row in parse(get_report(two))[1:]] == ["WRONG_ANSWER", "WRONG_ANSWER"]


def test_a_formula_in_a_problem_title_is_neutralised() -> None:
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    problem_id = titled_problem(instructor, "=1+1 sneaky", [topic_name()])
    add(student, problem_id, OK, BASE)
    assert parse(get_report(student))[1][2] == "'=1+1 sneaky"


def test_the_report_keeps_the_newest_rows_when_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "REPORT_LIMIT", 3)
    instructor, student = make_user(Role.INSTRUCTOR), make_user()
    problem_id = titled_problem(instructor, "Capped", [topic_name()])
    for index in range(5):
        add(student, problem_id, OK, BASE + timedelta(minutes=index))
    rows = parse(get_report(student))
    assert [row[0] for row in rows[1:]] == ["3", "4", "5"]  # the newest three, oldest first


def test_downloading_the_report_is_audited() -> None:
    student = make_user()
    get_report(student)
    assert ("report.export", AuditOutcome.ALLOWED) in {(r.action, r.outcome) for r in audit_rows(student.id)}


# ---------- the audit log export ----------

def test_the_audit_export_is_admin_only() -> None:
    assert client.get(AUDIT_EXPORT).status_code == 401
    for user in (make_user(), make_user(Role.INSTRUCTOR)):
        assert client.get(AUDIT_EXPORT, headers=bearer(user.token)).status_code == 403


def test_the_audit_export_has_the_right_columns_and_filters() -> None:
    admin, student = make_user(Role.ADMIN), make_user()
    response = export(admin, user_id=student.id)
    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="practiceforge-audit-log.csv"'
    rows = parse(response)
    assert rows[0] == AUDIT_HEADER and len(rows) >= 3
    assert all(len(row) == 7 and row[1] == student.email for row in rows[1:])
    assert {"auth.register", "auth.login"} <= {row[2] for row in rows[1:]}


def test_an_email_that_looks_like_a_formula_is_neutralised() -> None:
    admin = make_user(Role.ADMIN)
    email = f"+{uuid.uuid4().hex[:8]}@pytest.example.com"
    registered = client.post(REGISTER, json={"email": email, "password": PASSWORD})
    assert registered.status_code == 201, registered.text
    rows = parse(export(admin, user_id=registered.json()["id"], action="auth.register"))
    assert rows[1][1] == "'" + email


def test_the_export_is_itself_audited() -> None:
    admin = make_user(Role.ADMIN)
    assert export(admin).status_code == 200
    assert ("audit.export", AuditOutcome.ALLOWED) in {(r.action, r.outcome) for r in audit_rows(admin.id)}


def test_the_audit_export_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(admin_module, "MAX_EXPORT_ROWS", 2)
    admin, student = make_user(Role.ADMIN), make_user()  # the student has a register and a login row
    client.post(LOGIN, json={"email": student.email, "password": "wrong-password-1"})  # and now a third
    assert len(parse(export(admin, user_id=student.id))) == 3  # the header plus two rows


def test_the_outcome_filter_applies_to_the_export() -> None:
    admin, student = make_user(Role.ADMIN), make_user()
    client.post(LOGIN, json={"email": student.email, "password": "wrong-password-1"})
    rows = parse(export(admin, user_id=student.id, outcome="DENIED"))
    assert len(rows) >= 2 and all(row[3] == "DENIED" for row in rows[1:])


def test_bad_export_filters_are_rejected() -> None:
    admin = make_user(Role.ADMIN)
    for params in ({"outcome": "MAYBE"}, {"user_id": "not-a-uuid"}):
        assert export(admin, **params).status_code == 422