"""Recompute every student's topic mastery from the stored submissions.

Usage (from backend/, venv active):
    python -m app.scripts.rebuild_mastery

Run it once after the migration (to count older submissions), or whenever the numbers look wrong.
Run it when no grading is happening.
"""

from app.db.session import SessionLocal
from app.services.mastery import rebuild_mastery


def main() -> None:
    with SessionLocal() as db:
        rows = rebuild_mastery(db)
    print(f"Rebuilt {rows} topic mastery row(s).")


if __name__ == "__main__":
    main()