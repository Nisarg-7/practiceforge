"""Measure how long grading takes on this machine.

Usage (from backend/, venv active):
    python -m app.sandbox.benchmark --tests 5
"""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor

from app.sandbox.runner import run_python

CODE = "a, b = map(int, input().split())\nprint(a + b)\n"


def timed_run(_: int) -> tuple[int, int | None]:
    result = run_python(CODE, "1 2")
    return result.time_ms, result.run_ms


def main() -> None:
    parser = argparse.ArgumentParser(description="Time a submission of N identical tests")
    parser.add_argument("--tests", type=int, default=5)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()

    run_python(CODE, "1 2")  # warm-up: the first container is slower (cold caches)

    start = time.monotonic()
    one_by_one = [timed_run(i) for i in range(args.tests)]
    sequential = time.monotonic() - start

    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(timed_run, range(args.tests)))
    parallel = time.monotonic() - start

    print(f"{args.tests} tests, one after another: {sequential:.1f}s")
    print(f"  per test wall/run ms: {one_by_one}")
    print(f"{args.tests} tests, {args.workers} at a time:  {parallel:.1f}s")
    print("(parallel is capped by SANDBOX_MAX_CONCURRENT)")


if __name__ == "__main__":
    main()