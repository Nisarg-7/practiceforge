"""Template-based explanations (the safe fallback). No AI involved.

Facts in, plain text out. Deterministic: the same failure always gives the same text.

SECURITY: for a hidden test nothing about the test (input, expected output, actual output or
error text) is ever placed in the explanation, because a Student could use it to rebuild the
hidden test. The one exception is a compile error, which does not depend on test data.
"""

import re
from dataclasses import dataclass

from app.models.submission import Verdict
from app.schemas.explanation import ExplanationDraft, strip_control
from app.services.grading import normalize_output

MAX_EXPLANATION = 1200
MAX_HINT = 400
SNIPPET = 80

TEMPLATE_NAME = "template"
TEMPLATE_VERSION = "1"


@dataclass(frozen=True)
class FailureFacts:
    verdict: Verdict
    is_hidden: bool
    input_data: str
    expected_output: str
    actual_output: str | None
    error_output: str | None


_HIDDEN_HINT = (
    "Try edge cases yourself: the smallest input, negative numbers, an empty string, "
    "a single element and repeated values."
)

_ERROR_HINTS = {
    "ZeroDivisionError": "Check for a divisor that can be zero before dividing.",
    "IndexError": "You read a list position that does not exist. Check the list length and your loop bounds.",
    "KeyError": "A dictionary key was missing. Test with `in` or use .get() before reading it.",
    "ValueError": "A value had the wrong format, often from int() or from unpacking. Check how you split and convert the input.",
    "EOFError": "input() ran out of data. Read exactly as many lines as the statement says.",
    "NameError": "A name is not defined. Check the spelling and that it is assigned before it is used.",
    "TypeError": "An operation got the wrong type, for example adding a str to an int. Convert with int() or str().",
    "RecursionError": "Recursion went too deep. Check the base case, or switch to a loop.",
    "AttributeError": "You used a method or attribute that this type does not have. Check the type of the value.",
}
_DEFAULT_ERROR_HINT = "Read the last line of the error message, then look at the line number it names."

_LINE_RE = re.compile(r'File "main\.py", line (\d+)')
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")


def _clip(text: str, limit: int) -> str:
    text = strip_control(text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _snippet(text: str, limit: int = SNIPPET) -> str:
    text = strip_control(text)
    if text == "":
        return "(empty line)"
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _error_summary(error_output: str | None) -> tuple[str | None, int | None, str | None]:
    """(last line of the traceback, innermost line number in the user's code, exception name)."""
    lines = [line for line in (error_output or "").splitlines() if line.strip()]
    if not lines:
        return None, None, None
    last = lines[-1].strip()
    line_no = None
    for line in lines:
        match = _LINE_RE.search(line)
        if match:
            line_no = int(match.group(1))  # the last match is the innermost frame
    name = last.split(":")[0].strip()
    return last, line_no, name if _NAME_RE.match(name) else None


def _wrong_answer(facts: FailureFacts) -> tuple[str, str]:
    if facts.is_hidden:
        return (
            "Your answer is wrong on a hidden test. Details of hidden tests are not shown, "
            "because they would reveal the test data.",
            _HIDDEN_HINT,
        )

    actual = normalize_output(facts.actual_output or "")
    expected = normalize_output(facts.expected_output)
    if actual == "":
        return (
            "Your program printed nothing, but this test expects output.",
            "Check that you call print() with the answer and that it is not inside a branch that never runs.",
        )
    if actual.lower() == expected.lower():
        return (
            "Your output is correct except for letter case (for example YES versus yes).",
            "Compare your capitalisation with the expected output character by character.",
        )
    if " ".join(actual.split()) == " ".join(expected.split()):
        return (
            "Your output has the right words but differs in spacing or line breaks.",
            "Check separators: print each value on its own line, or join values with exactly one space.",
        )

    actual_lines, expected_lines = actual.split("\n"), expected.split("\n")
    message = None
    for number, (got, want) in enumerate(zip(actual_lines, expected_lines), start=1):
        if got != want:
            message = (
                f"Line {number} differs: expected `{_snippet(want)}`, "
                f"but your program printed `{_snippet(got)}`."
            )
            break
    if message is None:
        message = (
            f"Your output has {len(actual_lines)} line(s) but {len(expected_lines)} line(s) were expected."
        )
    elif len(actual_lines) != len(expected_lines):
        message += f" Your output has {len(actual_lines)} line(s); {len(expected_lines)} were expected."

    if len(actual_lines) != len(expected_lines):
        hint = "Check your loops: you may print too many or too few lines."
    else:
        hint = "Trace your code by hand on this input and compare each step with the expected output."
    return message, hint


def _compile_error(facts: FailureFacts) -> tuple[str, str]:
    # A syntax error does not depend on test data, so it is safe to show even for hidden tests.
    summary, line_no, _ = _error_summary(facts.error_output)
    if summary:
        where = f" (near line {line_no})" if line_no else ""
        explanation = f"Python could not understand your code{where}: {_snippet(summary, 200)}"
    else:
        explanation = "Python could not understand your code (syntax error)."
    hint = (
        "Check that brackets and quotes are closed, that if/for/while/def lines end with a colon, "
        "and that indentation is consistent near that line."
    )
    return explanation, hint


def _runtime_error(facts: FailureFacts) -> tuple[str, str]:
    if (facts.error_output or "").startswith("Output limit"):
        return (
            "Your program printed too much output (more than 64 KB). It probably loops forever while printing.",
            "Make sure your loop has an end condition and print only what the problem asks for.",
        )
    if facts.is_hidden:
        return (
            "Your program crashed on a hidden test. Details of hidden tests are not shown, "
            "because they would reveal the test data.",
            _HIDDEN_HINT,
        )
    summary, line_no, name = _error_summary(facts.error_output)
    where = f" on line {line_no}" if line_no else ""
    explanation = (
        f"Your program crashed{where} with: {_snippet(summary, 200)}" if summary else f"Your program crashed{where}."
    )
    return explanation, _ERROR_HINTS.get(name or "", _DEFAULT_ERROR_HINT)


def _time_limit(facts: FailureFacts) -> tuple[str, str]:
    explanation = "Your code did not finish within the time limit"
    explanation += " on a hidden test. Hidden tests are often larger than the examples." if facts.is_hidden else "."
    hint = (
        "Look for a loop that never ends, an input() loop with no stop condition, or repeated work in "
        "nested loops. A dict or set often replaces an inner loop."
    )
    return explanation, hint


def _memory_limit(facts: FailureFacts) -> tuple[str, str]:
    explanation = "Your program used more memory than allowed"
    explanation += " on a hidden test." if facts.is_hidden else "."
    hint = "Avoid building very large lists or strings. Process the input as you read it instead of storing everything."
    return explanation, hint


def build_fallback(facts: FailureFacts) -> ExplanationDraft:
    if facts.verdict == Verdict.ACCEPTED:
        raise ValueError("An accepted test needs no explanation")
    builders = {
        Verdict.WRONG_ANSWER: _wrong_answer,
        Verdict.COMPILE_ERROR: _compile_error,
        Verdict.RUNTIME_ERROR: _runtime_error,
        Verdict.TIME_LIMIT: _time_limit,
        Verdict.MEMORY_LIMIT: _memory_limit,
    }
    explanation, hint = builders[facts.verdict](facts)
    # Confidence 1.0: the facts in a template are computed, not guessed.
    return ExplanationDraft(
        explanation=_clip(explanation, MAX_EXPLANATION), hint=_clip(hint, MAX_HINT), confidence=1.0
    )