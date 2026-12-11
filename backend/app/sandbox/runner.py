"""Run untrusted Python code in a locked-down, throw-away Docker container.

This module only RUNS code and reports what happened. Turning that into a verdict
(Accepted / Wrong Answer ...) is the grader's job. AI is never involved.
"""

import json
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from enum import Enum

from app.core.config import settings

IMAGE = "practiceforge-sandbox:2"
CONTAINER_LABEL = "practiceforge.sandbox=1"

MAX_CODE_BYTES = 200_000  # 50,000 characters can be up to 200,000 bytes of UTF-8
MAX_STDOUT_BYTES = 64 * 1024
MAX_STDERR_BYTES = 16 * 1024
# Room for the harness's own stats line, so a program that prints almost 16 KB is not punished.
STATS_RESERVE_BYTES = 512
STATS_MARKER = "@@PF-STATS@@"  # keep in sync with sandbox/harness.py
# Starting a container takes a moment, so the hard kill happens at limit + this grace.
STARTUP_GRACE_MS = 1000
PIDS_LIMIT = 64

COMPILE_ERROR_EXIT = 97
PROTOCOL_ERROR_EXIT = 98

# Concurrency cap: at most this many containers run at once in this process.
MAX_CONCURRENT = max(1, min(8, settings.sandbox_max_concurrent))
SLOT_WAIT_SECONDS = 120.0
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)


class SandboxStatus(str, Enum):
    OK = "OK"
    COMPILE_ERROR = "COMPILE_ERROR"
    RUNTIME_ERROR = "RUNTIME_ERROR"
    TIME_LIMIT = "TIME_LIMIT"
    MEMORY_LIMIT = "MEMORY_LIMIT"
    OUTPUT_LIMIT = "OUTPUT_LIMIT"
    INTERNAL_ERROR = "INTERNAL_ERROR"  # our infrastructure failed, not the user's code


@dataclass(frozen=True)
class SandboxResult:
    status: SandboxStatus
    stdout: str
    stderr: str
    exit_code: int | None
    time_ms: int  # wall time, includes container start-up
    run_ms: int | None = None  # time around the user's code only (None if not reported)
    memory_kb: int | None = None  # peak resident memory (None if not reported)


def _docker_command(name: str, memory_limit_mb: int) -> list[str]:
    memory = f"{memory_limit_mb}m"
    # A list of arguments, never a shell string: user data can never become a command.
    return [
        "docker", "run",
        "--name", name,                       # so we can inspect and delete it ourselves
        "--label", CONTAINER_LABEL,           # so leftovers are easy to find
        "--pull", "never",                    # never download images at run time
        "-i",                                 # keep stdin open (code and input go through it)
        "--network", "none",                  # no network at all
        "--memory", memory,                   # hard memory limit
        "--memory-swap", memory,              # same value = no swap
        "--cpus", "1",                        # at most one CPU
        "--pids-limit", str(PIDS_LIMIT),      # stops fork bombs
        "--read-only",                        # the whole filesystem is read-only...
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",  # ...except a tiny in-memory /tmp
        "--cap-drop", "ALL",                  # no root powers
        "--security-opt", "no-new-privileges",  # cannot gain privileges later
        "--ulimit", "nofile=64:64",           # few open files
        "--ulimit", "core=0",                 # no core dumps
        "--user", "10001:10001",              # never root
        IMAGE,
    ]


def _read_capped(stream, limit: int, sink: bytearray, overflow: threading.Event) -> None:
    """Copy a pipe into memory, but never more than `limit` bytes."""
    try:
        while True:
            chunk = stream.read1(65536)
            if not chunk:
                return
            room = limit - len(sink)
            if len(chunk) > room:
                sink.extend(chunk[: max(room, 0)])
                overflow.set()
                return
            sink.extend(chunk)
    except (OSError, ValueError):
        return


def _feed_stdin(stream, payload: bytes) -> None:
    """Send code and input to the container from a separate thread.

    Writing in the main thread could block forever when the program never reads its
    input (the pipe fills up), and the time limit would never be checked. In a thread,
    the main loop keeps watching the clock, and killing the container breaks the pipe.
    """
    try:
        stream.write(payload)
    except (OSError, ValueError):
        pass  # the container exited or was killed; its exit status tells the story
    finally:
        try:
            stream.close()
        except (OSError, ValueError):
            pass


def _remove_container(name: str) -> None:
    for _ in range(20):
        try:
            done = subprocess.run(
                ["docker", "rm", "-f", name],
                capture_output=True,
                timeout=2,
                check=False,
            )
            if done.returncode == 0:
                for _ in range(20):
                    inspect = subprocess.run(
                        ["docker", "inspect", name],
                        capture_output=True,
                        timeout=3,
                        check=False,
                    )
                    if inspect.returncode != 0:
                        return
                    time.sleep(0.05)
                return
            inspect = subprocess.run(
                ["docker", "inspect", name],
                capture_output=True,
                timeout=3,
                check=False,
            )
            if inspect.returncode != 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
        time.sleep(0.05)


def _inspect(name: str) -> tuple[bool, int, bool] | None:
    """Return (oom_killed, exit_code, ever_started), or None if the container is unknown."""
    try:
        done = subprocess.run(
            ["docker", "inspect", "-f",
             "{{.State.OOMKilled}} {{.State.ExitCode}} {{.State.StartedAt}}", name],
            capture_output=True, text=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    parts = done.stdout.split()
    if done.returncode != 0 or len(parts) != 3:
        return None
    return parts[0] == "true", int(parts[1]), not parts[2].startswith("0001-")


def _text(data: bytearray) -> str:
    return bytes(data).decode("utf-8", errors="replace")


def _split_stats(text: str) -> tuple[str, int | None, int | None]:
    """Remove the harness's stats line from stderr. Returns (clean_stderr, run_ms, memory_kb).

    The LAST marker wins, so a program printing a fake marker cannot hide the real one.
    If the line is missing or malformed (for example the program called os._exit), the
    stderr is returned unchanged with no stats.
    """
    index = text.rfind(STATS_MARKER)
    if index == -1:
        return text, None, None
    lines = text[index + len(STATS_MARKER):].strip().splitlines()
    try:
        data = json.loads(lines[0])
        run_ms, memory_kb = int(data["run_ms"]), int(data["memory_kb"])
    except (IndexError, ValueError, KeyError, TypeError):
        return text, None, None
    if run_ms < 0 or memory_kb < 0:
        return text, None, None
    clean = text[:index]
    if clean.endswith("\n"):
        clean = clean[:-1]  # the harness adds exactly one newline before its marker
    return clean, run_ms, memory_kb


def run_python(
    code: str,
    stdin_data: str = "",
    *,
    time_limit_ms: int = 2000,
    memory_limit_mb: int = 128,
) -> SandboxResult:
    code_bytes = code.encode("utf-8")
    if not code_bytes or len(code_bytes) > MAX_CODE_BYTES:
        raise ValueError(f"Code must be 1 to {MAX_CODE_BYTES} bytes")

    # Wait for a free slot BEFORE the clock starts, so waiting never counts as run time.
    if not _slots.acquire(timeout=SLOT_WAIT_SECONDS):
        return SandboxResult(SandboxStatus.INTERNAL_ERROR, "", "Sandbox is busy", None, 0)
    try:
        return _execute(code_bytes, stdin_data, time_limit_ms, memory_limit_mb)
    finally:
        _slots.release()


def _execute(
    code_bytes: bytes, stdin_data: str, time_limit_ms: int, memory_limit_mb: int
) -> SandboxResult:
    payload = f"{len(code_bytes)}\n".encode("ascii") + code_bytes + stdin_data.encode("utf-8")
    name = f"pf-sbx-{uuid.uuid4().hex[:16]}"
    started = time.monotonic()
    out, err = bytearray(), bytearray()
    overflow = threading.Event()

    try:
        proc = subprocess.Popen(
            _docker_command(name, memory_limit_mb),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
    except OSError as exc:
        return SandboxResult(SandboxStatus.INTERNAL_ERROR, "", f"Cannot start docker: {exc}", None, 0)

    stderr_cap = MAX_STDERR_BYTES + STATS_RESERVE_BYTES
    helpers = [
        threading.Thread(target=_read_capped, args=(proc.stdout, MAX_STDOUT_BYTES, out, overflow), daemon=True),
        threading.Thread(target=_read_capped, args=(proc.stderr, stderr_cap, err, overflow), daemon=True),
        threading.Thread(target=_feed_stdin, args=(proc.stdin, payload), daemon=True),
    ]
    for helper in helpers:
        helper.start()

    try:
        deadline = started + (time_limit_ms + STARTUP_GRACE_MS) / 1000
        killed: str | None = None
        while proc.poll() is None:
            if overflow.is_set():
                killed = "output"
                break
            if time.monotonic() > deadline:
                killed = "time"
                break
            time.sleep(0.01)
        if killed is None and overflow.is_set():
            killed = "output"

        if killed:
            _remove_container(name)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        for helper in helpers:
            helper.join(timeout=5)

        elapsed = int((time.monotonic() - started) * 1000)
        stdout = _text(out)

        if killed:
            # A killed container cannot be trusted to report anything: no stats.
            stderr = _text(err)[:MAX_STDERR_BYTES]
            status = SandboxStatus.TIME_LIMIT if killed == "time" else SandboxStatus.OUTPUT_LIMIT
            return SandboxResult(status, stdout, stderr, None, elapsed)

        stderr, run_ms, memory_kb = _split_stats(_text(err))
        stderr = stderr[:MAX_STDERR_BYTES]

        info = _inspect(name)
        if info is None or not info[2]:
            # The container never ran: image missing, Docker down, runtime error...
            return SandboxResult(
                SandboxStatus.INTERNAL_ERROR, stdout, stderr or "Container did not start", None, elapsed
            )
        oom_killed, exit_code, _ = info

        if oom_killed:
            status = SandboxStatus.MEMORY_LIMIT
        elif exit_code == 0 or (
            run_ms is None
            and memory_kb is None
            and 1 < exit_code < 128
            and exit_code not in {COMPILE_ERROR_EXIT, PROTOCOL_ERROR_EXIT}
        ):
            # os._exit bypasses the harness; retain ordinary user-selected exit statuses.
            status = SandboxStatus.OK
        elif exit_code == COMPILE_ERROR_EXIT:
            status = SandboxStatus.COMPILE_ERROR
        elif exit_code == PROTOCOL_ERROR_EXIT:
            status = SandboxStatus.INTERNAL_ERROR
        else:
            status = SandboxStatus.RUNTIME_ERROR
        return SandboxResult(status, stdout, stderr, exit_code, elapsed, run_ms, memory_kb)
    finally:
        # Always destroy the container, even if something above raised.
        _remove_container(name)