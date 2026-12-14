import threading
import time

import pytest

from app.sandbox import runner
from app.sandbox.runner import SandboxResult, SandboxStatus, run_python
from test_sandbox import _image_ready

needs_image = pytest.mark.skipif(
    not _image_ready(),
    reason="Build the image first: docker build -t practiceforge-sandbox:2 sandbox/",
)


# ---------- concurrency cap (no Docker needed) ----------

def test_concurrency_never_exceeds_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "_slots", threading.BoundedSemaphore(2))
    lock = threading.Lock()
    state = {"now": 0, "max": 0, "done": 0}

    def fake_execute(*args, **kwargs) -> SandboxResult:
        with lock:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        time.sleep(0.1)
        with lock:
            state["now"] -= 1
            state["done"] += 1
        return SandboxResult(SandboxStatus.OK, "", "", 0, 100)

    monkeypatch.setattr(runner, "_execute", fake_execute)
    threads = [threading.Thread(target=run_python, args=("print(1)",)) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert state["done"] == 8
    assert state["max"] == 2


def test_busy_sandbox_is_an_infrastructure_error(monkeypatch: pytest.MonkeyPatch) -> None:
    slots = threading.BoundedSemaphore(1)
    slots.acquire()  # the only slot is taken
    monkeypatch.setattr(runner, "_slots", slots)
    monkeypatch.setattr(runner, "SLOT_WAIT_SECONDS", 0.1)
    result = run_python("print(1)")
    assert result.status == SandboxStatus.INTERNAL_ERROR
    assert "busy" in result.stderr


# ---------- measured time and memory (real containers) ----------

@needs_image
def test_peak_memory_is_measured() -> None:
    code = (
        "data = bytearray(30 * 1024 * 1024)\n"
        "for i in range(0, len(data), 4096):\n"
        "    data[i] = 1\n"
        "print('ok')\n"
    )
    result = run_python(code, time_limit_ms=5_000)
    assert result.status == SandboxStatus.OK
    assert 30 * 1024 <= result.memory_kb <= 90 * 1024 #type: ignore  


@needs_image
def test_small_program_has_a_small_baseline() -> None:
    result = run_python("print(1)")
    assert 1000 <= result.memory_kb <= 50_000 #type: ignore 


@needs_image
def test_run_time_excludes_container_startup() -> None:
    result = run_python("import time\ntime.sleep(0.3)\nprint(1)")
    assert result.status == SandboxStatus.OK
    assert 250 <= result.run_ms <= 1500 #type: ignore
    assert result.time_ms >= result.run_ms  #type: ignore


@needs_image
def test_stats_line_is_removed_from_stderr() -> None:
    result = run_python("import sys\nsys.stderr.write('hi')")  # no trailing newline on purpose
    assert result.status == SandboxStatus.OK
    assert result.stderr == "hi"
    assert runner.STATS_MARKER not in result.stderr


@needs_image
def test_forged_stats_line_cannot_hide_the_real_one() -> None:
    code = (
        "import sys\n"
        "sys.stderr.write('@@PF-STATS@@ {\"run_ms\": 0, \"memory_kb\": 1}\\n')\n"
    )
    result = run_python(code)
    assert result.status == SandboxStatus.OK
    assert result.memory_kb > 1  #type: ignore


@needs_image
def test_exiting_without_the_harness_gives_no_stats_but_still_a_result() -> None:
    result = run_python("import os\nprint(1, flush=True)\nos._exit(8000)")
    assert result.status == SandboxStatus.OK
    assert result.stdout.strip() == "1"
    assert result.run_ms is None and result.memory_kb is None