"""Remove sandbox containers that were left behind (for example after a crash).

Usage (from backend/, venv active):
    python -m app.sandbox.cleanup                 # remove containers older than 120 s
    python -m app.sandbox.cleanup --all           # remove every sandbox container

The age filter protects containers that are running right now: the longest legal run is
about 12 seconds, so anything older than 120 seconds is certainly an orphan.
The Phase 4 worker will call remove_orphans() when it starts.
"""

import argparse
import re
import subprocess
import sys
from datetime import datetime, timezone

from app.sandbox.runner import CONTAINER_LABEL


def _created_at(container_id: str) -> datetime | None:
    done = subprocess.run(
        ["docker", "inspect", "-f", "{{.Created}}", container_id],
        capture_output=True, text=True, timeout=15, check=False,
    )
    if done.returncode != 0:
        return None
    # Docker prints nanoseconds and a "Z"; drop the fraction and use an explicit offset.
    raw = re.sub(r"\.\d+", "", done.stdout.strip()).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def remove_orphans(max_age_seconds: int = 120) -> int:
    """Remove labelled sandbox containers older than max_age_seconds (0 = all). Returns the count."""
    listed = subprocess.run(
        ["docker", "ps", "-a", "-q", "--filter", f"label={CONTAINER_LABEL}"],
        capture_output=True, text=True, timeout=20, check=True,
    )
    now = datetime.now(timezone.utc)
    removed = 0
    for container_id in listed.stdout.split():
        created = _created_at(container_id)
        if created is None:
            continue
        if max_age_seconds <= 0 or (now - created).total_seconds() >= max_age_seconds:
            done = subprocess.run(
                ["docker", "rm", "-f", container_id], capture_output=True, timeout=15, check=False
            )
            if done.returncode == 0:
                removed += 1
    return removed


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove orphaned sandbox containers")
    parser.add_argument("--max-age-seconds", type=int, default=120)
    parser.add_argument("--all", action="store_true", help="remove regardless of age")
    args = parser.parse_args()
    try:
        count = remove_orphans(0 if args.all else args.max_age_seconds)
    except (OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Cleanup failed: {exc}")
    print(f"Removed {count} container(s).")


if __name__ == "__main__":
    main()