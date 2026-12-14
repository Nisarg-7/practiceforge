"""Every seeded problem must be solvable: a correct program gets ACCEPTED on every test."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.models.submission import Verdict
from app.models.test_case import ProblemTestCase
from app.scripts.seed_data import PROBLEMS
from app.services.grading import grade_case
from reference_solutions import SOLUTIONS
from test_sandbox import _image_ready

needs_image = pytest.mark.skipif(
    not _image_ready(),
    reason="Build the image first: docker build -t practiceforge-sandbox:2 sandbox/",
)


def test_every_seeded_problem_has_a_reference_solution() -> None:
    assert {p["title"] for p in PROBLEMS} == set(SOLUTIONS)


@needs_image
@pytest.mark.parametrize("problem", PROBLEMS, ids=[p["title"] for p in PROBLEMS])
def test_reference_solution_is_accepted_on_every_test(problem: dict) -> None:
    code = SOLUTIONS[problem["title"]]
    cases = [
        ProblemTestCase(
            id=uuid.uuid4(),
            input_data=input_data,
            expected_output=expected,
            is_hidden=hidden,
            position=position,
        )
        for position, (input_data, expected, hidden) in enumerate(problem["tests"], start=1)
    ]

    def grade(case: ProblemTestCase):
        return grade_case(code, case, time_limit_ms=2000, memory_limit_mb=128)

    with ThreadPoolExecutor(max_workers=2) as pool:  # matches the sandbox concurrency cap
        outcomes = list(pool.map(grade, cases))

    for case, outcome in zip(cases, outcomes):
        assert outcome.verdict == Verdict.ACCEPTED, (
            problem["title"], case.position, outcome.verdict, outcome.actual_output, outcome.error_output,
        )
        assert outcome.time_ms is not None and outcome.time_ms < 2000