"""Several students submit at the same moment through the real API and real sandbox."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.user import Role
from helpers import bearer, client, make_user
from test_sandbox import _image_ready, sandbox_container_ids
from test_submissions import CORRECT, PROBLEMS, setup_problem

SUBMISSIONS = "/api/v1/submissions"


@pytest.mark.skipif(not _image_ready(), reason="Build the sandbox image first")
def test_parallel_submissions_are_all_graded_and_isolated() -> None:
    instructor = make_user(Role.INSTRUCTOR)
    problem_id = setup_problem(instructor)
    students = [make_user() for _ in range(4)]
    before = sandbox_container_ids()

    def submit(student):
        with TestClient(app) as own_client:  # one client per thread
            return own_client.post(
                f"{PROBLEMS}/{problem_id}/submit",
                json={"code": CORRECT},
                headers=bearer(student.token),
            )

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(submit, students))

    assert [r.status_code for r in responses] == [202] * 4
    bodies = [r.json() for r in responses]
    assert all(b["status"] == "DONE" and b["final_verdict"] == "ACCEPTED" for b in bodies)
    assert len({b["id"] for b in bodies}) == 4  # four different submissions

    # Each student sees exactly their own single submission, with both test results saved.
    for student, body in zip(students, bodies):
        listed = client.get(SUBMISSIONS, params={"problem_id": problem_id}, headers=bearer(student.token))
        assert listed.json()["total"] == 1
        detail = client.get(f"{SUBMISSIONS}/{body['id']}", headers=bearer(student.token)).json()
        assert len(detail["results"]) == 2

    assert sandbox_container_ids() <= before  # nothing left running or stopped