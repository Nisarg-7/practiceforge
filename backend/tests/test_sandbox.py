import subprocess

import pytest

from app.sandbox.runner import CONTAINER_LABEL, IMAGE, SandboxStatus, run_python


def _image_ready() -> bool:
    try:
        done = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


pytestmark = pytest.mark.skipif(
    not _image_ready(),
    reason="Build the image first: docker build -t practiceforge-sandbox:2 sandbox/",
)


def sandbox_container_ids() -> set[str]:
    done = subprocess.run(
        ["docker", "ps", "-a", "-q", "--filter", f"label={CONTAINER_LABEL}"],
        capture_output=True, text=True, timeout=20, check=True,
    )
    return set(done.stdout.split())


# ---------- normal behaviour ----------

def test_hello_world() -> None:
    result = run_python('print("hello")')
    assert result.status == SandboxStatus.OK
    assert result.exit_code == 0
    assert result.stdout.strip() == "hello"


def test_reads_stdin() -> None:
    code = "a, b = map(int, input().split())\nprint(a + b)"
    result = run_python(code, "1 2")
    assert result.status == SandboxStatus.OK
    assert result.stdout.strip() == "3"


def test_syntax_error_is_compile_error() -> None:
    result = run_python("def broken(:\n    pass")
    assert result.status == SandboxStatus.COMPILE_ERROR
    assert "SyntaxError" in result.stderr


def test_runtime_error_hides_harness_frames() -> None:
    result = run_python("print(1 / 0)")
    assert result.status == SandboxStatus.RUNTIME_ERROR
    assert "ZeroDivisionError" in result.stderr
    assert "harness" not in result.stderr


def test_oversized_code_rejected_before_starting_docker() -> None:
    with pytest.raises(ValueError):
        run_python("x" * 200_001)
    with pytest.raises(ValueError):
        run_python("")


# ---------- the walls ----------

def test_infinite_loop_hits_time_limit() -> None:
    result = run_python("while True:\n    pass", time_limit_ms=500)
    assert result.status == SandboxStatus.TIME_LIMIT
    assert result.time_ms < 10_000


def test_memory_bomb_hits_memory_limit() -> None:
    # Touches ~400 MB while the container may use 64 MB, so the kernel kills it.
    result = run_python("data = b'x' * (400 * 1024 * 1024)\nprint(len(data))", memory_limit_mb=64)
    assert result.status == SandboxStatus.MEMORY_LIMIT


def test_output_flood_is_capped() -> None:
    result = run_python("while True:\n    print('x' * 1000)")
    assert result.status == SandboxStatus.OUTPUT_LIMIT
    assert len(result.stdout) <= 64 * 1024


def test_runs_as_non_root() -> None:
    result = run_python("import os\nprint(os.getuid())")
    assert result.status == SandboxStatus.OK
    assert result.stdout.strip() == "10001"


def test_network_is_blocked() -> None:
    code = (
        "import socket\n"
        "try:\n"
        "    socket.create_connection(('1.1.1.1', 80), timeout=2)\n"
        "    print('connected')\n"
        "except OSError:\n"
        "    print('blocked')\n"
    )
    result = run_python(code)
    assert result.stdout.strip() == "blocked"


def test_filesystem_is_read_only() -> None:
    code = (
        "try:\n"
        "    open('/etc/pwned', 'w').write('x')\n"
        "    print('written')\n"
        "except OSError:\n"
        "    print('blocked')\n"
    )
    result = run_python(code)
    assert result.stdout.strip() == "blocked"


# ---------- cleanup ----------

def test_container_is_destroyed_after_every_run() -> None:
    before = sandbox_container_ids()
    run_python("print(1)")
    run_python("while True:\n    pass", time_limit_ms=300)
    assert sandbox_container_ids() <= before