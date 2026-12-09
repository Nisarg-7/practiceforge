"""Try the sandbox by hand.

Usage (from backend/, venv active):
    python -m app.sandbox.try_run /tmp/sum.py --input "1 2"
"""

import argparse
from pathlib import Path

from app.sandbox.runner import run_python


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a Python file inside the sandbox")
    parser.add_argument("file")
    parser.add_argument("--input", default="", help=r"stdin text; write \n for a new line")
    parser.add_argument("--time-limit-ms", type=int, default=2000)
    parser.add_argument("--memory-mb", type=int, default=128)
    args = parser.parse_args()

    result = run_python(
        Path(args.file).read_text(encoding="utf-8"),
        args.input.replace("\\n", "\n"),
        time_limit_ms=args.time_limit_ms,
        memory_limit_mb=args.memory_mb,
    )
    print(f"status:     {result.status.value}")
    print(f"exit code:  {result.exit_code}")
    print(f"wall time:  {result.time_ms} ms (includes container start-up)")
    print(f"run time:   {result.run_ms} ms (user code only)")
    print(f"peak memory:{result.memory_kb} KB")
    print(f"stdout:     {result.stdout!r}")
    print(f"stderr:     {result.stderr!r}")


if __name__ == "__main__":
    main()