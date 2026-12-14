"""Regression guards: these fail if someone weakens the sandbox command."""

import json
import subprocess
import uuid

import pytest

from app.sandbox.runner import IMAGE, _docker_command
from test_sandbox import _image_ready


def flag(command: list[str], name: str) -> str:
    return command[command.index(name) + 1]


def test_command_is_a_plain_list_of_strings() -> None:
    command = _docker_command("pf-sbx-test", 128)
    assert isinstance(command, list)
    assert all(isinstance(part, str) for part in command)  # a list, never one shell string


def test_required_hardening_flags_are_present() -> None:
    command = _docker_command("pf-sbx-test", 128)
    assert command[:2] == ["docker", "run"]
    assert command[-1] == IMAGE
    assert flag(command, "--network") == "none"
    assert flag(command, "--cap-drop") == "ALL"
    assert "--read-only" in command
    assert flag(command, "--user") == "10001:10001"
    assert flag(command, "--pull") == "never"
    assert flag(command, "--pids-limit") == "64"
    assert flag(command, "--cpus") == "1"
    assert "no-new-privileges" in command
    tmpfs = flag(command, "--tmpfs")
    assert tmpfs.startswith("/tmp:") and "noexec" in tmpfs and "nosuid" in tmpfs


def test_no_dangerous_flags_or_host_paths() -> None:
    command = _docker_command("pf-sbx-test", 128)
    forbidden = {
        "--privileged", "-v", "--volume", "--mount", "--device", "--cap-add",
        "--pid", "--ipc", "--uts", "--userns", "--cgroupns", "-p", "--publish", "-P",
    }
    assert not forbidden & set(command)
    joined = " ".join(command)
    for bad in ("docker.sock", "/var/run", "unconfined", "--network=host", "host"):
        assert bad not in joined


def test_memory_and_swap_limits_are_equal() -> None:
    for megabytes in (64, 128, 512):
        command = _docker_command("pf-sbx-test", megabytes)
        assert flag(command, "--memory") == f"{megabytes}m"
        assert flag(command, "--memory-swap") == f"{megabytes}m"  # equal means no swap


@pytest.mark.skipif(
    not _image_ready(),
    reason="Build the image first: docker build -t practiceforge-sandbox:2 sandbox/",
)
def test_docker_really_applies_the_hardening() -> None:
    name = f"pf-sbx-cfg-{uuid.uuid4().hex[:8]}"
    command = _docker_command(name, 128)
    command[1] = "create"  # create the container without starting it, then ask Docker about it
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=30)
        raw = subprocess.run(
            ["docker", "inspect", name], check=True, capture_output=True, text=True, timeout=15
        ).stdout
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=15)

    info = json.loads(raw)[0]
    host = info["HostConfig"]
    assert host["NetworkMode"] == "none"
    assert host["ReadonlyRootfs"] is True
    assert host["CapDrop"] == ["ALL"]
    assert host["Privileged"] is False
    assert host["PidsLimit"] == 64
    assert host["Memory"] == 128 * 1024 * 1024
    assert host["MemorySwap"] == host["Memory"]
    assert host["NanoCpus"] == 1_000_000_000
    assert any(option.startswith("no-new-privileges") for option in host["SecurityOpt"] or [])
    assert not host["Binds"]
    assert info["Config"]["User"] == "10001:10001"
    assert "noexec" in host["Tmpfs"]["/tmp"]
    ulimits = {u["Name"]: (u["Soft"], u["Hard"]) for u in host["Ulimits"] or []}
    assert ulimits["nofile"] == (64, 64)
    assert ulimits["core"] == (0, 0)