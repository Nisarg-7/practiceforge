"""Runs INSIDE the sandbox container. Not imported by the backend.

stdin protocol:  "<code size in bytes>\\n" + <code bytes> + <the program's own input>

The harness reads the code, compiles it (syntax errors exit with code 97), then runs it
with the rest of stdin left for the program's input() calls.
Exit codes: 0 ok, 1 runtime error, 97 compile error, 98 bad protocol.
"""

import sys
import traceback

MAX_CODE_BYTES = 200_000  # keep in sync with backend/app/sandbox/runner.py
COMPILE_ERROR_EXIT = 97
PROTOCOL_ERROR_EXIT = 98


def main() -> None:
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

    try:
        exec(compiled, {"__name__": "__main__"})
    except SystemExit:
        raise
    except BaseException as exc:
        # tb_next drops this harness frame, so the traceback shows only the user's code.
        traceback.print_exception(type(exc), exc, exc.__traceback__.tb_next) #type: ignore 
        sys.exit(1)


main()