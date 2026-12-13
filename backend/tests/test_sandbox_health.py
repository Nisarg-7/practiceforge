import subprocess

import pytest

from app.models.user import Role
from app.sandbox import health
from helpers import bearer, client, make_user
from test_sandbox import _image_ready

URL = "/api/v1/admin/sandbox/health"
FIELDS = {
    "docker_available", "docker_version", "image", "image_present",
    "running_sandbox_containers", "max_concurrent", "smoke_test", "ok",
}

needs_image = pytest.mark.skipif(
    not _image_ready(),
    reason="Build the image first: docker build -t practiceforge-sandbox:2 sandbox/",
)


def test_requires_login() -> None:
    assert client.get(URL).status_code == 401


def test_student_is_forbidden() -> None:
    student = make_user()
    assert client.get(URL, headers=bearer(student.token)).status_code == 403


def test_instructor_is_forbidden() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    assert client.get(URL, headers=bearer(instructor.token)).status_code == 403


@needs_image
def test_admin_sees_a_healthy_sandbox() -> None:
    admin = make_user(Role.ADMIN)
    response = client.get(URL, headers=bearer(admin.token))
    assert response.status_code == 200
    body = response.json()
    assert set(body) == FIELDS
    assert body["docker_available"] is True
    assert body["image_present"] is True
    assert body["smoke_test"] is None  # not requested
    assert body["ok"] is True


@needs_image
def test_smoke_test_runs_a_real_container() -> None:
    admin = make_user(Role.ADMIN)
    body = client.get(URL, params={"smoke": "true"}, headers=bearer(admin.token)).json()
    assert body["smoke_test"] == "passed"
    assert body["ok"] is True


def test_docker_down_is_reported_not_crashed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "_run", lambda *args, **kwargs: None)
    admin = make_user(Role.ADMIN)
    headers = bearer(admin.token)

    body = client.get(URL, headers=headers).json()
    assert body["docker_available"] is False
    assert body["image_present"] is False
    assert body["running_sandbox_containers"] == 0
    assert body["ok"] is False

    smoke = client.get(URL, params={"smoke": "true"}, headers=headers).json()
    assert smoke["smoke_test"] == "failed"


def test_docker_error_text_is_never_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="SECRET-DOCKER-PATH /var/run")
    monkeypatch.setattr(health, "_run", lambda *args, **kwargs: broken)
    admin = make_user(Role.ADMIN)
    response = client.get(URL, headers=bearer(admin.token))
    assert response.status_code == 200
    assert "SECRET" not in response.text
    assert set(response.json()) == FIELDS