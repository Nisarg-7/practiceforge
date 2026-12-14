"""Runs INSIDE the sandbox container. Not imported by the backend.

stdin protocol:  "<code size in bytes>\\n" + <code bytes> + <the program's own input>

The harness reads the code, compiles it (syntax errors exit with code 97), then runs it
with the rest of stdin left for the program's input() calls.
Exit codes: 0 ok, 1 runtime error, 97 compile error, 98 bad protocol.

On the way out it writes ONE stats line to stderr (run time and peak memory). The backend
strips it. The numbers are self-reported: limits are enforced by Docker, not by this line.
"""

import json
import os
import resource
import sys
import time
import traceback

MAX_CODE_BYTES = 200_000  # keep in sync with backend/app/sandbox/runner.py
COMPILE_ERROR_EXIT = 97
PROTOCOL_ERROR_EXIT = 98
STATS_MARKER = "@@PF-STATS@@"  # keep in sync with backend/app/sandbox/runner.py

_run_started: float | None = None


def emit_stats() -> None:
    try:
        try:
            sys.stderr.flush()  # the program's own partial line must come BEFORE our marker
        except Exception:
            pass
        run_ms = 0 if _run_started is None else int((time.monotonic() - _run_started) * 1000)
        peak_kb = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)  # Linux: kilobytes
        line = f"\n{STATS_MARKER} " + json.dumps({"run_ms": run_ms, "memory_kb": peak_kb}) + "\n"
        os.write(2, line.encode("utf-8"))
    except Exception:
        pass  # stats are best effort and must never change the exit code


def run() -> None:
    global _run_started
    stdin = sys.stdin.buffer
    try:
        size = int(stdin.readline(32).strip())
        if not 0 < size <= MAX_CODE_BYTES:
            raise ValueError("size out of range")
    except ValueError:
        sys.stderr.write("harness: bad header\n")
        sys.exit(PROTOCOL_ERROR_EXIT)

    raw = stdin.read(size)
    if len(raw) != size:
        sys.stderr.write("harness: truncated code\n")
        sys.exit(PROTOCOL_ERROR_EXIT)

    try:
        compiled = compile(raw.decode("utf-8"), "main.py", "exec")
    except (SyntaxError, ValueError, UnicodeDecodeError, RecursionError, MemoryError) as exc:
        sys.stderr.write("".join(traceback.format_exception_only(exc)))
        sys.exit(COMPILE_ERROR_EXIT)

    _run_started = time.monotonic()
    try:
        exec(compiled, {"__name__": "__main__"})
    except SystemExit:
        raise
    except BaseException as exc:
        # tb_next drops this harness frame, so the traceback shows only the user's code.
        traceback.print_exception(type(exc), exc, exc.__traceback__.tb_next) #type: ignore 
        sys.exit(1)


def main() -> None:
    try:
        run()
    finally:
        emit_stats()


main()