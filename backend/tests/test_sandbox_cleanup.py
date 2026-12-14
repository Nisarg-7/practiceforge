import subprocess

import pytest

from app.sandbox.cleanup import remove_orphans
from app.sandbox.runner import CONTAINER_LABEL, IMAGE
from test_sandbox import _image_ready

pytestmark = pytest.mark.skipif(
    not _image_ready(),
    reason="Build the image first: docker build -t practiceforge-sandbox:2 sandbox/",
)


def _create(name: str, labelled: bool) -> None:
    command = ["docker", "create", "--name", name]
    if labelled:
        command += ["--label", CONTAINER_LABEL]
    subprocess.run([*command, IMAGE], check=True, capture_output=True, timeout=30)


def _exists(name: str) -> bool:
    return subprocess.run(["docker", "inspect", name], capture_output=True).returncode == 0


def _force_remove(name: str) -> None:
    subprocess.run(["docker", "rm", "-f", name], capture_output=True)


def test_orphan_is_removed_only_when_old_enough() -> None:
    name = "pf-sbx-orphan-test"
    _force_remove(name)
    try:
        _create(name, labelled=True)
        remove_orphans(3600)  # a brand-new container is not older than an hour
        assert _exists(name)
        assert remove_orphans(0) >= 1  # 0 means "all"
        assert not _exists(name)
    finally:
        _force_remove(name)


def test_cleanup_never_touches_unlabelled_containers() -> None:
    name = "pf-unrelated-test"
    _force_remove(name)
    try:
        _create(name, labelled=False)
        remove_orphans(0)
        assert _exists(name)
    finally:
        _force_remove(name)