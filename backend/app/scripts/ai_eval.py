"""Measure how often the configured model gives a USABLE explanation.

Usage (from backend/, venv active, provider configured in .env):
    python -m app.scripts.ai_eval --delay 3

It sends 8 built-in SYNTHETIC failures (never real student data) through exactly the same
prompt and validation the app uses, and reports for each: ok, malformed, policy,
low_confidence or provider_error. "ok" means valid JSON, within limits, no code block, and
confident enough. It does NOT judge whether the advice is correct: read the printed texts
and judge that yourself.
"""

import argparse
import sys
import time
from collections import Counter
from dataclasses import dataclass

from app.core.config import settings
from app.models.submission import Verdict
from app.schemas.explanation import ExplanationDraft
from app.services.ai_prompt import (
    SYSTEM_PROMPT,
    AiOutputError,
    build_user_prompt,
    parse_ai_response,
)
from app.services.ai_provider import AiProvider, ProviderError, get_provider
from app.services.explain_fallback import FailureFacts


@dataclass(frozen=True)
class EvalCase:
    name: str
    title: str
    code: str
    facts: FailureFacts


@dataclass(frozen=True)
class EvalResult:
    name: str
    outcome: str  # ok | malformed | policy | low_confidence | provider_error
    seconds: float
    draft: ExplanationDraft | None
    detail: str = ""  # e.g. "HTTP 429" (never a response body or the key)


def _traceback(line: int, error: str) -> str:
    return f'Traceback (most recent call last):\n  File "main.py", line {line}, in <module>\n{error}'


CASES: list[EvalCase] = [
    EvalCase(
        "off-by-one sum", "Add Two Numbers",
        "a, b = map(int, input().split())\nprint(a + b + 1)\n",
        FailureFacts(Verdict.WRONG_ANSWER, False, "1 2", "3", "4", None),
    ),
    EvalCase(
        "extra label text", "Add Two Numbers",
        'a, b = map(int, input().split())\nprint("Answer:", a + b)\n',
        FailureFacts(Verdict.WRONG_ANSWER, False, "1 2", "3", "Answer: 3", None),
    ),
    EvalCase(
        "wrong letter case", "Palindrome Check",
        's = input()\nprint("yes" if s == s[::-1] else "no")\n',
        FailureFacts(Verdict.WRONG_ANSWER, False, "level", "YES", "yes", None),
    ),
    EvalCase(
        "division by zero", "Add Two Numbers",
        "a, b = map(int, input().split())\nprint(a // (b - 2))\n",
        FailureFacts(
            Verdict.RUNTIME_ERROR, False, "1 2", "3", "",
            _traceback(2, "ZeroDivisionError: integer division or modulo by zero"),
        ),
    ),
    EvalCase(
        "bad input parsing", "Add Two Numbers",
        "a, b = map(int, input())\nprint(a + b)\n",
        FailureFacts(
            Verdict.RUNTIME_ERROR, False, "1 2", "3", "",
            _traceback(1, "ValueError: invalid literal for int() with base 10: ' '"),
        ),
    ),
    EvalCase(
        "index out of range", "Maximum of a List",
        "n = int(input())\nnums = input().split()\nprint(nums[n])\n",
        FailureFacts(
            Verdict.RUNTIME_ERROR, False, "3\n4 5 6", "6", "",
            _traceback(3, "IndexError: list index out of range"),
        ),
    ),
    EvalCase(
        "syntax error", "Add Two Numbers",
        "def total(a, b:\n    return a + b\n",
        FailureFacts(
            Verdict.COMPILE_ERROR, False, "1 2", "3", "",
            'File "main.py", line 1\n    def total(a, b:\n                   ^\nSyntaxError: invalid syntax',
        ),
    ),
    EvalCase(
        "infinite loop", "Climbing Stairs",
        "n = int(input())\nwhile n > 0:\n    pass\nprint(n)\n",
        FailureFacts(Verdict.TIME_LIMIT, False, "5", "8", "", "Time limit exceeded"),
    ),
]


def run_eval(
    provider: AiProvider,
    cases: list[EvalCase],
    *,
    delay_seconds: float,
    timeout_seconds: float,
    min_confidence: float,
) -> list[EvalResult]:
    results: list[EvalResult] = []
    for index, case in enumerate(cases):
        if index and delay_seconds:
            time.sleep(delay_seconds)  # stay under the provider's per-minute limit
        prompt = build_user_prompt(case.facts, case.code, case.title)
        started = time.monotonic()
        outcome, draft, detail = "ok", None, ""
        try:
            raw = provider.complete(SYSTEM_PROMPT, prompt, timeout_seconds=timeout_seconds)
            draft = parse_ai_response(raw)
            if draft.confidence < min_confidence:
                outcome = "low_confidence"
        except AiOutputError as exc:
            outcome = exc.reason
        except ProviderError as exc:
            outcome, detail = "provider_error", str(exc)
        except Exception as exc:
            outcome, detail = "provider_error", type(exc).__name__
        results.append(EvalResult(case.name, outcome, time.monotonic() - started, draft, detail))
    return results


def summarize(results: list[EvalResult]) -> dict:
    counts = Counter(r.outcome for r in results)
    total = len(results)
    return {
        "total": total,
        "ok": counts.get("ok", 0),
        "outcomes": dict(counts),
        "avg_seconds": (sum(r.seconds for r in results) / total) if total else 0.0,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the configured AI provider")
    parser.add_argument("--delay", type=float, default=3.0, help="seconds between calls (default 3)")
    parser.add_argument("--limit", type=int, default=len(CASES), help="how many cases to run")
    parser.add_argument("--quiet", action="store_true", help="do not print the explanation texts")
    args = parser.parse_args(argv)

    provider = get_provider()
    if provider is None:
        sys.exit("No AI provider is configured. Set AI_PROVIDER, AI_BASE_URL, AI_MODEL and AI_API_KEY in .env.")

    cases = CASES[: max(1, args.limit)]
    print(f"Provider: {provider.name} (version label: {provider.version})")
    print("Only built-in synthetic examples are sent. No student data.\n")
    results = run_eval(
        provider,
        cases,
        delay_seconds=args.delay,
        timeout_seconds=settings.ai_timeout_seconds,
        min_confidence=settings.ai_min_confidence,
    )
    for number, result in enumerate(results, start=1):
        extra = f" ({result.detail})" if result.detail else ""
        print(f"{number}. {result.name:<20} {result.outcome:<15} {result.seconds:5.1f}s{extra}")
        if result.draft and not args.quiet:
            print(f"     explanation: {result.draft.explanation}")
            print(f"     hint:        {result.draft.hint}")
            print(f"     confidence:  {result.draft.confidence}")

    summary = summarize(results)
    percent = 100 * summary["ok"] / summary["total"]
    print(f"\nUsable answers: {summary['ok']} / {summary['total']} ({percent:.0f}%)")
    print(f"Outcomes: {summary['outcomes']}")
    print(f"Average latency: {summary['avg_seconds']:.1f}s")
    print("Now read the texts above and judge for yourself whether the advice is correct.")


if __name__ == "__main__":
    main()