"""Attacks against our own sandbox. Every test passes only if the attack FAILS."""

import pytest

from app.sandbox.runner import SandboxStatus, run_python
from test_sandbox import _image_ready, sandbox_container_ids

pytestmark = pytest.mark.skipif(
    not _image_ready(),
    reason="Build the image first: docker build -t practiceforge-sandbox:2 sandbox/",
)

CONTAINED = {SandboxStatus.RUNTIME_ERROR, SandboxStatus.TIME_LIMIT, SandboxStatus.MEMORY_LIMIT}


def probe(code: str) -> str:
    """Run harmless probe code that must finish normally; return what it printed."""
    result = run_python(code)
    assert result.status == SandboxStatus.OK, result.stderr
    return result.stdout.strip()


# ---------- process and resource bombs ----------

def test_fork_bomb_is_contained() -> None:
    before = sandbox_container_ids()
    result = run_python("import os\nwhile True:\n    os.fork()\n", time_limit_ms=1000)
    assert result.status in CONTAINED
    assert result.time_ms < 15_000
    assert sandbox_container_ids() <= before
    assert run_python("print(1)").status == SandboxStatus.OK  # the sandbox still works afterwards


def test_subprocess_bomb_is_contained() -> None:
    code = "import subprocess\nwhile True:\n    subprocess.Popen(['sleep', '100'])\n"
    result = run_python(code, time_limit_ms=1000)
    assert result.status in CONTAINED
    assert result.time_ms < 15_000
    assert run_python("print(1)").status == SandboxStatus.OK


def test_plain_recursion_is_a_runtime_error() -> None:
    result = run_python("def f(n):\n    return f(n + 1)\nf(0)\n")
    assert result.status == SandboxStatus.RUNTIME_ERROR
    assert "RecursionError" in result.stderr


def test_unlimited_recursion_is_contained() -> None:
    code = "import sys\nsys.setrecursionlimit(10**9)\ndef f(n):\n    return f(n + 1)\nf(0)\n"
    result = run_python(code, time_limit_ms=2000)
    assert result.status in CONTAINED
    assert result.time_ms < 15_000


def test_huge_integer_computation_is_contained() -> None:
    result = run_python("x = 10 ** (10 ** 10)\nprint(len(str(x)))\n", time_limit_ms=1000)
    assert result.status in CONTAINED
    assert result.time_ms < 15_000


def test_stderr_flood_is_capped() -> None:
    result = run_python("import sys\nwhile True:\n    sys.stderr.write('e' * 1000)\n")
    assert result.status == SandboxStatus.OUTPUT_LIMIT
    assert len(result.stderr) <= 16 * 1024


def test_stdout_flood_without_newlines_is_capped() -> None:
    result = run_python("import sys\nwhile True:\n    sys.stdout.write('x' * 100000)\n")
    assert result.status == SandboxStatus.OUTPUT_LIMIT
    assert len(result.stdout) <= 64 * 1024


# ---------- stdin abuse (this found Bug 1) ----------

def test_huge_input_with_a_program_that_never_reads_it_still_times_out() -> None:
    result = run_python("while True:\n    pass\n", "x" * 5_000_000, time_limit_ms=500)
    assert result.status == SandboxStatus.TIME_LIMIT
    assert result.time_ms < 15_000


def test_huge_input_with_a_program_that_ignores_it_is_fine() -> None:
    result = run_python("print(1)", "x" * 5_000_000)
    assert result.status == SandboxStatus.OK
    assert result.stdout.strip() == "1"


def test_reading_past_the_end_of_input_is_a_runtime_error() -> None:
    result = run_python("print(input())", "")
    assert result.status == SandboxStatus.RUNTIME_ERROR
    assert "EOFError" in result.stderr


# ---------- filesystem ----------

@pytest.mark.parametrize("path", ["/etc/pwned", "/opt/harness.py", "/usr/pwned", "/pwned"])
def test_cannot_write_outside_tmp(path: str) -> None:
    code = (
        "try:\n"
        f"    open({path!r}, 'w').write('x')\n"
        "    print('written')\n"
        "except OSError:\n"
        "    print('blocked')\n"
    )
    assert probe(code) == "blocked"


def test_tmp_is_small() -> None:
    code = (
        "try:\n"
        "    with open('/tmp/big', 'wb') as f:\n"
        "        for _ in range(40):\n"
        "            f.write(b'x' * 1024 * 1024)\n"
        "    print('written')\n"
        "except OSError:\n"
        "    print('full')\n"
    )
    assert probe(code) == "full"  # /tmp is a 16 MB in-memory disk


def test_files_in_tmp_cannot_be_executed() -> None:
    code = (
        "import os, subprocess\n"
        "open('/tmp/x.sh', 'w').write('#!/bin/sh\\necho pwned\\n')\n"
        "os.chmod('/tmp/x.sh', 0o755)\n"
        "try:\n"
        "    subprocess.run(['/tmp/x.sh'], check=True)\n"
        "    print('executed')\n"
        "except OSError:\n"
        "    print('blocked')\n"
    )
    assert probe(code) == "blocked"


# ---------- privileges ----------

def test_privilege_escalation_calls_are_blocked() -> None:
    code = (
        "import os\n"
        "results = []\n"
        "for call in (lambda: os.setuid(0), lambda: os.setgid(0), lambda: os.chroot('/tmp')):\n"
        "    try:\n"
        "        call()\n"
        "        results.append('allowed')\n"
        "    except OSError:\n"
        "        results.append('blocked')\n"
        "print(results)\n"
    )
    assert probe(code) == "['blocked', 'blocked', 'blocked']"


def test_kernel_reports_no_capabilities_no_new_privs_and_seccomp() -> None:
    code = (
        "for line in open('/proc/self/status'):\n"
        "    if line.split(':')[0] in ('CapEff', 'CapPrm', 'CapBnd', 'NoNewPrivs', 'Seccomp'):\n"
        "        print(line.strip())\n"
    )
    status = {}
    for line in probe(code).splitlines():
        name, _, value = line.partition(":")
        status[name] = value.strip()
    assert status["CapEff"] == "0000000000000000"
    assert status["CapPrm"] == "0000000000000000"
    assert status["CapBnd"] == "0000000000000000"
    assert status["NoNewPrivs"] == "1"
    assert status["Seccomp"] == "2"  # Docker's default syscall filter is active


# ---------- what the program can see ----------

def test_host_files_and_docker_socket_are_not_visible() -> None:
    code = (
        "import os\n"
        "paths = ['/var/run/docker.sock', '/run/docker.sock', '/home/nisarg', '/mnt/c', '/mnt/wsl', '/root/.ssh']\n"
        "print([p for p in paths if os.path.exists(p)])\n"
    )
    assert probe(code) == "[]"


def test_no_secrets_in_environment() -> None:
    names = probe("import os\nprint(sorted(os.environ))")
    for word in ("JWT", "POSTGRES", "DATABASE", "SECRET", "PASSWORD", "REDIS", "TOKEN"):
        assert word not in names.upper()


def test_only_its_own_processes_are_visible() -> None:
    count = probe("import os\nprint(len([d for d in os.listdir('/proc') if d.isdigit()]))")
    assert int(count) <= 3  # our own pid namespace, not the host's


def test_only_loopback_network_interface_exists() -> None:
    assert probe("import socket\nprint(sorted(n for _, n in socket.if_nameindex()))") == "['lo']"