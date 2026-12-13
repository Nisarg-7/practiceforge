"""Is the sandbox able to work? Used by the Admin health endpoint.

Returns only simple values. Docker's own error text is never passed on.
"""

import re
import subprocess
from dataclasses import dataclass

from app.sandbox.runner import CONTAINER_LABEL, IMAGE, MAX_CONCURRENT, SandboxStatus, run_python

_VERSION = re.compile(r"^[0-9][0-9A-Za-z.+\-]{0,29}$")


@dataclass(frozen=True)
class SandboxHealth:
    docker_available: bool
    docker_version: str | None
    image: str
    image_present: bool
    running_sandbox_containers: int
    max_concurrent: int
    smoke_test: str | None  # "passed", "failed", or None when not requested
    ok: bool


def _run(command: list[str], timeout: int = 10) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def check_sandbox(*, smoke: bool = False) -> SandboxHealth:
    version_run = _run(["docker", "version", "--format", "{{.Server.Version}}"])
    docker_available = version_run is not None and version_run.returncode == 0

    version: str | None = None
    if docker_available:
        candidate = version_run.stdout.strip() #type: ignore 
        version = candidate if _VERSION.match(candidate) else None

    image_present = False
    containers = 0
    if docker_available:
        image_run = _run(["docker", "image", "inspect", IMAGE])
        image_present = image_run is not None and image_run.returncode == 0
        listed = _run(["docker", "ps", "-q", "--filter", f"label={CONTAINER_LABEL}"])
        if listed is not None and listed.returncode == 0:
            containers = len(listed.stdout.split())

    smoke_result: str | None = None
    if smoke:
        smoke_result = "failed"
        if docker_available and image_present:
            result = run_python("print(1)", time_limit_ms=2000)
            if result.status == SandboxStatus.OK and result.stdout.strip() == "1":
                smoke_result = "passed"

    ok = docker_available and image_present and smoke_result != "failed"
    return SandboxHealth(
        docker_available=docker_available,
        docker_version=version,
        image=IMAGE,
        image_present=image_present,
        running_sandbox_containers=containers,
        max_concurrent=MAX_CONCURRENT,
        smoke_test=smoke_result,
        ok=ok,
    )