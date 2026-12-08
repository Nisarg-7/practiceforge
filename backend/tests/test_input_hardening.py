import uuid

from helpers import bearer, client, make_user
from app.models.user import Role

PROBLEMS = "/api/v1/problems"


def problem_body(**overrides) -> dict:
    body = {
        "title": "Hardening",
        "statement_md": "Print the input.",
        "difficulty": "EASY",
        "time_limit_ms": 2000,
        "memory_limit_mb": 128,
        "is_published": False,
        "topics": [],
    }
    body.update(overrides)
    return body


def test_nul_character_in_code_is_rejected() -> None:
    student = make_user()
    response = client.post(
        f"{PROBLEMS}/{uuid.uuid4()}/submit", json={"code": "print(1)\x00"}, headers=bearer(student.token)
    )
    assert response.status_code == 422


def test_lone_surrogate_in_code_is_rejected() -> None:
    student = make_user()
    headers = {**bearer(student.token), "Content-Type": "application/json"}
    response = client.post(
        f"{PROBLEMS}/{uuid.uuid4()}/submit", content=b'{"code": "print(1)\\ud800"}', headers=headers
    )
    assert response.status_code == 422


def test_nul_character_in_problem_statement_is_rejected() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    response = client.post(
        PROBLEMS, json=problem_body(statement_md="bad\x00text"), headers=bearer(instructor.token)
    )
    assert response.status_code == 422


def test_nul_character_in_test_case_is_rejected() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    created = client.post(PROBLEMS, json=problem_body(), headers=bearer(instructor.token))
    assert created.status_code == 201
    response = client.post(
        f"{PROBLEMS}/{created.json()['id']}/test-cases",
        json={"input_data": "a\x00b", "expected_output": "x"},
        headers=bearer(instructor.token),
    )
    assert response.status_code == 422


def test_nul_in_query_string_is_rejected() -> None:
    student = make_user()
    response = client.get(f"{PROBLEMS}?topic=a%00b", headers=bearer(student.token))
    assert response.status_code == 400


def test_validation_errors_never_echo_the_input() -> None:
    response = client.post(
        "/api/v1/auth/register", json={"email": "someone@pytest.example.com", "password": "short1"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "short1" not in response.text