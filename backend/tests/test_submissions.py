import uuid

import pytest

from app.models.audit_log import AuditOutcome
from app.models.user import Role
from helpers import audit_rows, bearer, client, make_user

PROBLEMS = "/api/v1/problems"
SUBMISSIONS = "/api/v1/submissions"

HIDDEN_INPUT = "10 20"
HIDDEN_EXPECTED = "SECRET-42"


def setup_problem(author, published: bool = True, with_tests: bool = True) -> str:
    """Create a problem with one visible test (expects 3) and one hidden test (expects SECRET-42)."""
    body = {
        "title": "Stub Problem",
        "statement_md": "Print the sum.",
        "difficulty": "EASY",
        "time_limit_ms": 2000,
        "memory_limit_mb": 128,
        "is_published": False,
        "topics": [f"pt-{uuid.uuid4().hex[:8]}"],
    }
    created = client.post(PROBLEMS, json=body, headers=bearer(author.token))
    assert created.status_code == 201, created.text
    problem_id = created.json()["id"]

    if with_tests:
        cases = [
            {"input_data": "1 2", "expected_output": "3", "is_hidden": False},
            {"input_data": HIDDEN_INPUT, "expected_output": HIDDEN_EXPECTED, "is_hidden": True},
        ]
        for case in cases:
            added = client.post(
                f"{PROBLEMS}/{problem_id}/test-cases", json=case, headers=bearer(author.token)
            )
            assert added.status_code == 201, added.text
    if published:
        body["is_published"] = True
        updated = client.put(f"{PROBLEMS}/{problem_id}", json=body, headers=bearer(author.token))
        assert updated.status_code == 200, updated.text
    return problem_id


def send(user, problem_id: str, kind: str, code: str = "print(3)"):
    return client.post(
        f"{PROBLEMS}/{problem_id}/{kind}", json={"code": code}, headers=bearer(user.token)
    )


# ---------- creating submissions ----------

def test_submit_requires_login() -> None:
    response = client.post(f"{PROBLEMS}/{uuid.uuid4()}/submit", json={"code": "print(1)"})
    assert response.status_code == 401


def test_run_uses_only_visible_tests() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)
    response = send(student, problem_id, "run")
    assert response.status_code == 202
    body = response.json()
    assert body["kind"] == "RUN"
    assert body["status"] == "DONE"
    assert body["final_verdict"] == "ACCEPTED"
    assert len(body["results"]) == 1
    assert all(not r["is_hidden"] for r in body["results"])


def test_submit_uses_all_tests_and_final_verdict() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)

    wrong = send(student, problem_id, "submit", "print(3)").json()
    assert [r["verdict"] for r in wrong["results"]] == ["ACCEPTED", "WRONG_ANSWER"]
    assert wrong["final_verdict"] == "WRONG_ANSWER"

    right = send(student, problem_id, "submit", f"print(3)  # {HIDDEN_EXPECTED}").json()
    assert right["final_verdict"] == "ACCEPTED"
    assert len(right["results"]) == 2


def test_student_response_hides_hidden_test_details() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)
    response = send(student, problem_id, "submit")
    assert HIDDEN_EXPECTED not in response.text
    assert HIDDEN_INPUT not in response.text

    hidden = [r for r in response.json()["results"] if r["is_hidden"]]
    assert len(hidden) == 1
    assert hidden[0]["verdict"] == "WRONG_ANSWER"  # the verdict is shown, the data is not
    assert hidden[0]["input_data"] is None
    assert hidden[0]["expected_output"] is None
    assert hidden[0]["actual_output"] is None

    # The same masking applies when the student reads it again later.
    again = client.get(f"{SUBMISSIONS}/{response.json()['id']}", headers=bearer(student.token))
    assert HIDDEN_EXPECTED not in again.text


def test_author_and_admin_see_hidden_details() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    admin = make_user(Role.ADMIN)
    student = make_user()
    submission_id = send(student, setup_problem(instructor), "submit").json()["id"]
    for viewer in (instructor, admin):
        response = client.get(f"{SUBMISSIONS}/{submission_id}", headers=bearer(viewer.token))
        assert response.status_code == 200
        assert HIDDEN_EXPECTED in response.text
        assert HIDDEN_INPUT in response.text


def test_student_cannot_use_unpublished_problem() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor, published=False)
    assert send(student, problem_id, "submit").status_code == 404
    assert send(instructor, problem_id, "submit").status_code == 202  # the author may test their own draft


def test_problem_without_tests_rejected() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    problem_id = setup_problem(instructor, published=False, with_tests=False)
    assert send(instructor, problem_id, "run").status_code == 400


BAD_BODIES = {
    "empty": {"code": ""},
    "blank": {"code": "   \n"},
    "too_long": {"code": "x" * 50001},
    "extra_field": {"code": "print(1)", "user_id": "someone-else"},
}


@pytest.mark.parametrize("body", BAD_BODIES.values(), ids=BAD_BODIES.keys())
def test_invalid_code_rejected(body: dict) -> None:
    student = make_user()
    response = client.post(
        f"{PROBLEMS}/{uuid.uuid4()}/submit", json=body, headers=bearer(student.token)
    )
    assert response.status_code == 422


def test_submission_is_audited() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    send(student, setup_problem(instructor), "submit")
    actions = {(r.action, r.outcome) for r in audit_rows(student.id)}
    assert ("submission.create", AuditOutcome.ALLOWED) in actions


# ---------- reading submissions (object-level authorization) ----------

def test_student_sees_only_own_submissions() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    one = make_user()
    two = make_user()
    problem_id = setup_problem(instructor)
    mine = send(one, problem_id, "submit").json()["id"]
    send(two, problem_id, "submit")

    listed = client.get(SUBMISSIONS, params={"problem_id": problem_id}, headers=bearer(one.token))
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == mine
    assert "code" not in listed.json()["items"][0]  # the list never carries source code

    stolen = client.get(f"{SUBMISSIONS}/{mine}", headers=bearer(two.token))
    assert stolen.status_code == 404
    assert ("submission.read", AuditOutcome.DENIED) in {
        (r.action, r.outcome) for r in audit_rows(two.id)
    }


def test_instructor_sees_submissions_only_on_own_problems() -> None:
    author = make_user(Role.INSTRUCTOR)
    other = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(author)
    submission_id = send(student, problem_id, "submit").json()["id"]
    params = {"problem_id": problem_id}

    assert client.get(SUBMISSIONS, params=params, headers=bearer(author.token)).json()["total"] == 1
    assert client.get(f"{SUBMISSIONS}/{submission_id}", headers=bearer(author.token)).status_code == 200

    assert client.get(SUBMISSIONS, params=params, headers=bearer(other.token)).json()["total"] == 0
    assert client.get(f"{SUBMISSIONS}/{submission_id}", headers=bearer(other.token)).status_code == 404

    # The other instructor's own attempt is visible to them, and now to the author too.
    send(other, problem_id, "submit")
    assert client.get(SUBMISSIONS, params=params, headers=bearer(other.token)).json()["total"] == 1
    assert client.get(SUBMISSIONS, params=params, headers=bearer(author.token)).json()["total"] == 2


def test_admin_sees_everything() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    admin = make_user(Role.ADMIN)
    problem_id = setup_problem(instructor)
    submission_id = send(student, problem_id, "submit").json()["id"]
    assert client.get(f"{SUBMISSIONS}/{submission_id}", headers=bearer(admin.token)).status_code == 200
    listed = client.get(SUBMISSIONS, params={"problem_id": problem_id}, headers=bearer(admin.token))
    assert listed.json()["total"] == 1


def test_list_filters_and_paging_validation() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem_id = setup_problem(instructor)
    send(student, problem_id, "run")
    send(student, problem_id, "submit")
    headers = bearer(student.token)

    def total(**params) -> int:
        response = client.get(SUBMISSIONS, params={"problem_id": problem_id, **params}, headers=headers)
        assert response.status_code == 200
        return response.json()["total"]

    assert total() == 2
    assert total(kind="RUN") == 1
    assert total(kind="SUBMIT") == 1
    assert client.get(SUBMISSIONS, params={"page_size": 0}, headers=headers).status_code == 422
    assert client.get(SUBMISSIONS, params={"page_size": 101}, headers=headers).status_code == 422
    assert client.get(SUBMISSIONS, params={"page": 0}, headers=headers).status_code == 422
    assert client.get(SUBMISSIONS, params={"kind": "BAD"}, headers=headers).status_code == 422


def test_unknown_and_malformed_ids() -> None:
    student = make_user()
    headers = bearer(student.token)
    assert client.get(f"{SUBMISSIONS}/{uuid.uuid4()}", headers=headers).status_code == 404
    assert client.get(f"{SUBMISSIONS}/not-a-uuid", headers=headers).status_code == 422
    assert client.post(f"{PROBLEMS}/{uuid.uuid4()}/run", json={"code": "print(1)"}, headers=headers).status_code == 404
    assert client.get(SUBMISSIONS, params={"problem_id": "bad"}, headers=headers).status_code == 422