import uuid

import pytest

from app.db.session import SessionLocal
from app.models.audit_log import AuditOutcome
from app.models.submission import Submission, SubmissionKind
from app.models.user import Role
from helpers import audit_rows, bearer, client, make_user

PROBLEMS = "/api/v1/problems"
TOPICS = "/api/v1/topics"
TEST_CASES = "/api/v1/test-cases"


def topic_name() -> str:
    return f"pt-{uuid.uuid4().hex[:8]}"  # "pt-" prefix lets the cleanup find test topics


def payload(topic: str | None = None, **overrides) -> dict:
    body = {
        "title": "Two Sum",
        "statement_md": "Find two numbers.",
        "difficulty": "EASY",
        "time_limit_ms": 2000,
        "memory_limit_mb": 128,
        "is_published": False,
        "topics": [topic or topic_name()],
    }
    body.update(overrides)
    return body


def create_problem(user, **overrides) -> dict:
    response = client.post(PROBLEMS, json=payload(**overrides), headers=bearer(user.token))
    assert response.status_code == 201, response.text
    return response.json()


def add_test(user, problem_id: str, *, hidden: bool = False, position: int | None = None,
             expected: str = "3"):
    body = {"input_data": "1 2", "expected_output": expected, "is_hidden": hidden}
    if position is not None:
        body["position"] = position
    return client.post(
        f"{PROBLEMS}/{problem_id}/test-cases", json=body, headers=bearer(user.token)
    )


def publish(user, problem: dict):
    keys = ("title", "statement_md", "difficulty", "time_limit_ms", "memory_limit_mb", "topics")
    body = {key: problem[key] for key in keys}
    body["is_published"] = True
    return client.put(f"{PROBLEMS}/{problem['id']}", json=body, headers=bearer(user.token))


def published_problem(author, **overrides) -> dict:
    problem = create_problem(author, **overrides)
    assert add_test(author, problem["id"]).status_code == 201
    response = publish(author, problem)
    assert response.status_code == 200, response.text
    return response.json()


# ---------- who may create ----------

def test_student_cannot_create_problem() -> None:
    student = make_user()
    response = client.post(PROBLEMS, json=payload(), headers=bearer(student.token))
    assert response.status_code == 403
    assert ("authz.denied", AuditOutcome.DENIED) in {
        (r.action, r.outcome) for r in audit_rows(student.id)
    }


def test_list_requires_login() -> None:
    assert client.get(PROBLEMS).status_code == 401


def test_instructor_creates_unpublished_problem_with_clean_topics() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    name = topic_name()
    problem = create_problem(instructor, topics=[f"  {name.upper()} ", name])  # messy + duplicate
    assert problem["author_id"] == instructor.id
    assert problem["is_published"] is False
    assert problem["topics"] == [name]
    assert problem["test_cases"] == []
    names = {t["name"] for t in client.get(TOPICS, headers=bearer(instructor.token)).json()}
    assert name in names


# ---------- validation ----------

BAD_BODIES = {
    "time_limit_too_small": {"time_limit_ms": 5},
    "memory_too_large": {"memory_limit_mb": 4096},
    "title_too_short": {"title": "ab"},
    "author_id_not_allowed": {"author_id": str(uuid.uuid4())},
    "too_many_topics": {"topics": [f"t{i}" for i in range(6)]},
    "bad_topic_characters": {"topics": ["<script>"]},
    "bad_difficulty": {"difficulty": "IMPOSSIBLE"},
}


@pytest.mark.parametrize("overrides", BAD_BODIES.values(), ids=BAD_BODIES.keys())
def test_invalid_problem_rejected(overrides: dict) -> None:
    instructor = make_user(Role.INSTRUCTOR)
    response = client.post(PROBLEMS, json=payload(**overrides), headers=bearer(instructor.token))
    assert response.status_code == 422


def test_cannot_publish_on_creation() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    response = client.post(
        PROBLEMS, json=payload(is_published=True), headers=bearer(instructor.token)
    )
    assert response.status_code == 400


# ---------- visibility ----------

def test_student_cannot_see_unpublished_problem() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    name = topic_name()
    problem = create_problem(instructor, topics=[name])
    assert client.get(f"{PROBLEMS}/{problem['id']}", headers=bearer(student.token)).status_code == 404
    listed = client.get(PROBLEMS, params={"topic": name}, headers=bearer(student.token)).json()
    assert listed["total"] == 0


def test_instructor_cannot_see_other_instructors_draft() -> None:
    author = make_user(Role.INSTRUCTOR)
    other = make_user(Role.INSTRUCTOR)
    problem = create_problem(author)
    assert client.get(f"{PROBLEMS}/{problem['id']}", headers=bearer(other.token)).status_code == 404
    assert client.get(f"{PROBLEMS}/{problem['id']}", headers=bearer(author.token)).status_code == 200


def test_publish_requires_a_visible_test_case() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    problem = create_problem(instructor)
    assert publish(instructor, problem).status_code == 400  # no tests at all
    assert add_test(instructor, problem["id"], hidden=True).status_code == 201
    assert publish(instructor, problem).status_code == 400  # only a hidden test
    assert add_test(instructor, problem["id"]).status_code == 201
    response = publish(instructor, problem)
    assert response.status_code == 200
    assert response.json()["is_published"] is True


def test_student_never_receives_hidden_tests() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem = create_problem(instructor)
    assert add_test(instructor, problem["id"], expected="VISIBLE-OUT").status_code == 201
    assert add_test(instructor, problem["id"], hidden=True, expected="SECRET-OUT-42").status_code == 201
    assert publish(instructor, problem).status_code == 200

    as_student = client.get(f"{PROBLEMS}/{problem['id']}", headers=bearer(student.token))
    assert as_student.status_code == 200
    assert len(as_student.json()["test_cases"]) == 1
    assert all(not c["is_hidden"] for c in as_student.json()["test_cases"])
    assert "SECRET-OUT-42" not in as_student.text

    as_author = client.get(f"{PROBLEMS}/{problem['id']}", headers=bearer(instructor.token))
    assert len(as_author.json()["test_cases"]) == 2


def test_list_filters_and_visibility() -> None:
    a = make_user(Role.INSTRUCTOR)
    b = make_user(Role.INSTRUCTOR)
    admin = make_user(Role.ADMIN)
    student = make_user()
    t = topic_name()
    published_problem(a, topics=[t])
    published_problem(a, topics=[t], difficulty="HARD")
    create_problem(a, topics=[t])  # draft

    def total(user, **params) -> int:
        response = client.get(PROBLEMS, params={"topic": t, **params}, headers=bearer(user.token))
        assert response.status_code == 200
        return response.json()["total"]

    assert total(student) == 2
    assert total(student, difficulty="HARD") == 1
    assert total(a) == 3
    assert total(a, mine=True) == 3
    assert total(b) == 2
    assert total(admin) == 3


# ---------- object-level authorization ----------

def test_instructor_cannot_modify_another_instructors_problem() -> None:
    a = make_user(Role.INSTRUCTOR)
    b = make_user(Role.INSTRUCTOR)
    problem = published_problem(a)
    url = f"{PROBLEMS}/{problem['id']}"

    changed = payload(topics=problem["topics"], title="Hacked", is_published=True)
    assert client.put(url, json=changed, headers=bearer(b.token)).status_code == 403
    assert client.delete(url, headers=bearer(b.token)).status_code == 403
    assert add_test(b, problem["id"]).status_code == 403

    actions = {(r.action, r.outcome) for r in audit_rows(b.id)}
    assert ("problem.update", AuditOutcome.DENIED) in actions
    assert ("problem.delete", AuditOutcome.DENIED) in actions
    assert client.get(url, headers=bearer(a.token)).json()["title"] == "Two Sum"


def test_admin_can_edit_any_problem() -> None:
    a = make_user(Role.INSTRUCTOR)
    admin = make_user(Role.ADMIN)
    problem = published_problem(a)
    body = payload(topics=problem["topics"], title="Edited by admin", is_published=True)
    response = client.put(
        f"{PROBLEMS}/{problem['id']}", json=body, headers=bearer(admin.token)
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Edited by admin"
    assert ("problem.update", AuditOutcome.ALLOWED) in {
        (r.action, r.outcome) for r in audit_rows(admin.id)
    }


def test_test_case_endpoints_enforce_ownership() -> None:
    a = make_user(Role.INSTRUCTOR)
    b = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem = published_problem(a)
    detail = client.get(f"{PROBLEMS}/{problem['id']}", headers=bearer(a.token)).json()
    url = f"{TEST_CASES}/{detail['test_cases'][0]['id']}"
    body = {"input_data": "5 5", "expected_output": "10", "is_hidden": False}

    assert client.put(url, json=body, headers=bearer(b.token)).status_code == 403
    assert client.put(url, json=body, headers=bearer(student.token)).status_code == 403
    assert client.delete(url, headers=bearer(b.token)).status_code == 403

    updated = client.put(url, json=body, headers=bearer(a.token))
    assert updated.status_code == 200
    assert updated.json()["expected_output"] == "10"
    assert client.delete(url, headers=bearer(a.token)).status_code == 204


def test_test_case_position_rules_and_size_limit() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    problem = create_problem(instructor)
    first = add_test(instructor, problem["id"], position=1)
    assert first.status_code == 201 and first.json()["position"] == 1
    assert add_test(instructor, problem["id"], position=1).status_code == 409
    auto = add_test(instructor, problem["id"])
    assert auto.status_code == 201 and auto.json()["position"] == 2

    too_big = {"input_data": "x" * 10001, "expected_output": "1"}
    response = client.post(
        f"{PROBLEMS}/{problem['id']}/test-cases", json=too_big, headers=bearer(instructor.token)
    )
    assert response.status_code == 422


# ---------- deleting ----------

def test_author_can_delete_problem() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    problem = create_problem(instructor)
    url = f"{PROBLEMS}/{problem['id']}"
    assert client.delete(url, headers=bearer(instructor.token)).status_code == 204
    assert client.get(url, headers=bearer(instructor.token)).status_code == 404
    assert client.delete(url, headers=bearer(instructor.token)).status_code == 404


def test_problem_with_submissions_cannot_be_deleted() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    student = make_user()
    problem = published_problem(instructor)
    with SessionLocal() as session:
        session.add(
            Submission(
                user_id=uuid.UUID(student.id),
                problem_id=uuid.UUID(problem["id"]),
                code="print(1)",
                kind=SubmissionKind.SUBMIT,
            )
        )
        session.commit()
    response = client.delete(f"{PROBLEMS}/{problem['id']}", headers=bearer(instructor.token))
    assert response.status_code == 409


# ---------- bad ids and paging ----------

def test_unknown_and_malformed_ids() -> None:
    student = make_user()
    headers = bearer(student.token)
    assert client.get(f"{PROBLEMS}/{uuid.uuid4()}", headers=headers).status_code == 404
    assert client.get(f"{PROBLEMS}/not-a-uuid", headers=headers).status_code == 422


def test_pagination_validation() -> None:
    student = make_user()
    headers = bearer(student.token)
    assert client.get(PROBLEMS, params={"page_size": 0}, headers=headers).status_code == 422
    assert client.get(PROBLEMS, params={"page_size": 101}, headers=headers).status_code == 422
    assert client.get(PROBLEMS, params={"page": 0}, headers=headers).status_code == 422