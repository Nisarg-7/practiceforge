"""Fill the LOCAL database with demo users and sample problems.

Usage (from backend/, venv active):
    python -m app.scripts.seed

Safe to run many times: existing problems are skipped.
"""

import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.problem import Problem
from app.models.test_case import ProblemTestCase
from app.models.topic import ProblemTopic, Topic
from app.models.user import User
from app.scripts import create_demo_users
from app.scripts.seed_data import PROBLEMS

INSTRUCTOR_EMAIL = create_demo_users.DEMO_USERS[1][0]


def get_or_create_topic(db: Session, name: str) -> Topic:
    topic = db.scalar(select(Topic).where(Topic.name == name))
    if topic is None:
        topic = Topic(name=name)
        db.add(topic)
        db.flush()
    return topic


def main() -> None:
    # Security: this creates accounts with known passwords, so it is development-only.
    if settings.app_env != "development":
        sys.exit("Refusing to seed when APP_ENV is not 'development'.")

    create_demo_users.main()

    with SessionLocal() as db:
        author = db.scalar(select(User).where(User.email == INSTRUCTOR_EMAIL))
        if author is None:
            sys.exit("Demo instructor missing.")

        created = skipped = 0
        for spec in PROBLEMS:
            exists = db.scalar(
                select(Problem.id).where(
                    Problem.author_id == author.id, Problem.title == spec["title"]
                )
            )
            if exists:
                skipped += 1
                continue

            problem = Problem(
                author_id=author.id,
                title=spec["title"],
                statement_md=spec["statement"],
                difficulty=spec["difficulty"],
                time_limit_ms=2000,
                memory_limit_mb=128,
                is_published=True,  # every seeded problem has visible tests (checked by a test)
            )
            db.add(problem)
            db.flush()
            for name in spec["topics"]:
                db.add(ProblemTopic(problem_id=problem.id, topic_id=get_or_create_topic(db, name).id))
            for position, (input_data, expected, hidden) in enumerate(spec["tests"], start=1):
                db.add(
                    ProblemTestCase(
                        problem_id=problem.id,
                        input_data=input_data,
                        expected_output=expected,
                        is_hidden=hidden,
                        position=position,
                    )
                )
            created += 1
        db.commit()
    print(f"Seed finished: {created} problems created, {skipped} already existed.")


if __name__ == "__main__":
    main()