import uuid

import pytest

from app.models.user import Role
from helpers import bearer, client, make_user

LOGIN = "/api/v1/auth/login"
AUDIT = "/api/v1/admin/audit-logs"
ACTIONS = f"{AUDIT}/actions"


def wrong_login(email: str) -> None:
    client.post(LOGIN, json={"email": email, "password": "wrong-password-1"})


def audit(user, **params):
    return client.get(AUDIT, params=params, headers=bearer(user.token))


def test_the_audit_endpoints_require_the_admin_role() -> None:
    assert client.get(ACTIONS).status_code == 401
    for user in (make_user(), make_user(Role.INSTRUCTOR)):
        for url in (AUDIT, ACTIONS):
            assert client.get(url, headers=bearer(user.token)).status_code == 403


def test_rows_show_the_users_email() -> None:
    admin, student = make_user(Role.ADMIN), make_user()
    wrong_login(student.email)
    body = audit(admin, user_id=student.id, outcome="DENIED").json()
    assert body["total"] >= 1
    assert all(item["user_email"] == student.email for item in body["items"])
    assert any(item["action"] == "auth.login" for item in body["items"])


def test_rows_without_a_user_have_no_email() -> None:
    admin = make_user(Role.ADMIN)
    wrong_login(f"nobody-{uuid.uuid4().hex[:8]}@pytest.example.com")  # no such account
    items = audit(admin, action="auth.login", outcome="DENIED", page_size=100).json()["items"]
    anonymous = [item for item in items if item["user_id"] is None]
    assert anonymous and all(item["user_email"] is None for item in anonymous)


def test_the_actions_list_is_sorted_and_distinct() -> None:
    admin = make_user(Role.ADMIN)
    actions = client.get(ACTIONS, headers=bearer(admin.token)).json()
    assert actions == sorted(set(actions))
    assert "auth.login" in actions and len(actions) <= 200


def test_the_outcome_filter_returns_only_that_outcome() -> None:
    admin, student = make_user(Role.ADMIN), make_user()  # logging in wrote an ALLOWED row
    wrong_login(student.email)  # and this writes a DENIED row
    for outcome in ("DENIED", "ALLOWED"):
        body = audit(admin, user_id=student.id, outcome=outcome).json()
        assert body["total"] >= 1 and all(item["outcome"] == outcome for item in body["items"])


@pytest.mark.parametrize(
    "params",
    [{"page_size": 0}, {"page_size": 101}, {"page": 0}, {"outcome": "MAYBE"}, {"user_id": "not-a-uuid"}],
    ids=["page-size-zero", "page-size-too-big", "page-zero", "bad-outcome", "bad-user-id"],
)
def test_audit_filters_are_validated(params: dict) -> None:
    assert audit(make_user(Role.ADMIN), **params).status_code == 422