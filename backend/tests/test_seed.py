"""Checks the seed data without touching the database."""

from app.schemas.problem import ProblemCreate, TestCaseCreate
from app.scripts.seed_data import PROBLEMS

# ---- trusted reference solutions (our own code, never user code) ----

def ref_add(s: str) -> str:
    a, b = map(int, s.split())
    return str(a + b)


def ref_reverse(s: str) -> str:
    return s[::-1]


def ref_even_odd(s: str) -> str:
    return "EVEN" if int(s) % 2 == 0 else "ODD"


def ref_max(s: str) -> str:
    return str(max(map(int, s.split("\n")[1].split())))


def ref_palindrome(s: str) -> str:
    return "YES" if s == s[::-1] else "NO"


def two_sum_pairs(s: str) -> list[tuple[int, int]]:
    lines = s.split("\n")
    nums = list(map(int, lines[1].split()))
    target = int(lines[2])
    return [
        (i, j) for i in range(len(nums)) for j in range(i + 1, len(nums)) if nums[i] + nums[j] == target
    ]


def ref_two_sum(s: str) -> str:
    i, j = two_sum_pairs(s)[0]
    return f"{i} {j}"


def ref_fizzbuzz(s: str) -> str:
    out = []
    for n in range(1, int(s) + 1):
        out.append("FizzBuzz" if n % 15 == 0 else "Fizz" if n % 3 == 0 else "Buzz" if n % 5 == 0 else str(n))
    return "\n".join(out)


def ref_parentheses(s: str) -> str:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    for ch in s:
        if ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return "NO"
        else:
            stack.append(ch)
    return "YES" if not stack else "NO"


def ref_longest(s: str) -> str:
    best = start = 0
    last: dict[str, int] = {}
    for i, ch in enumerate(s):
        if ch in last and last[ch] >= start:
            start = last[ch] + 1
        last[ch] = i
        best = max(best, i - start + 1)
    return str(best)


def ref_stairs(s: str) -> str:
    a, b = 1, 1
    for _ in range(int(s)):
        a, b = b, a + b
    return str(a)


REFERENCE = {
    "Add Two Numbers": ref_add,
    "Reverse a String": ref_reverse,
    "Even or Odd": ref_even_odd,
    "Maximum of a List": ref_max,
    "Palindrome Check": ref_palindrome,
    "Two Sum (indices)": ref_two_sum,
    "FizzBuzz": ref_fizzbuzz,
    "Valid Parentheses": ref_parentheses,
    "Longest Substring Without Repeats": ref_longest,
    "Climbing Stairs": ref_stairs,
}


def test_titles_unique_and_all_have_a_reference() -> None:
    titles = [p["title"] for p in PROBLEMS]
    assert len(titles) == len(set(titles))
    assert set(titles) == set(REFERENCE)


def test_every_seeded_answer_matches_the_reference_solution() -> None:
    for problem in PROBLEMS:
        solve = REFERENCE[problem["title"]]
        for input_data, expected, _hidden in problem["tests"]:
            assert solve(input_data) == expected, (problem["title"], input_data)
        if problem["title"] == "Two Sum (indices)":
            # the statement promises exactly one valid pair
            assert all(len(two_sum_pairs(t[0])) == 1 for t in problem["tests"])


def test_each_problem_has_visible_and_hidden_tests() -> None:
    for problem in PROBLEMS:
        hidden = [t[2] for t in problem["tests"]]
        assert False in hidden, f"{problem['title']} needs a visible test (publishing rule)"
        assert True in hidden, f"{problem['title']} needs a hidden test"

def test_seed_data_passes_the_api_validation_rules() -> None:
    # Same Pydantic schemas the API uses, so the seed can never hold data the API would reject.
    for problem in PROBLEMS:
        ProblemCreate.model_validate(
            {
                "title": problem["title"],
                "statement_md": problem["statement"],
                "difficulty": problem["difficulty"],
                "topics": problem["topics"],
            }
        )
        for input_data, expected, hidden in problem["tests"]:
            TestCaseCreate.model_validate(
                {"input_data": input_data, "expected_output": expected, "is_hidden": hidden}
            )