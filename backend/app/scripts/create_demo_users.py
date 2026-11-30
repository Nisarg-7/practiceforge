"""Create or reset three LOCAL demo accounts (synthetic credentials, development only).

Usage (from backend/, venv active):
    python -m app.scripts.create_demo_users
"""

import sys

from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import Role, User

DEMO_USERS = [
    ("admin@demo.example.com", "Demo-Admin-2026!", Role.ADMIN),
    ("instructor@demo.example.com", "Demo-Instructor-2026!", Role.INSTRUCTOR),
    ("student@demo.example.com", "Demo-Student-2026!", Role.STUDENT),
]


def main() -> None:
    # Security: known passwords must never exist outside a local development database.
    if settings.app_env != "development":
        sys.exit("Refusing to create demo users when APP_ENV is not 'development'.")

    with SessionLocal() as db:
        for email, password, role in DEMO_USERS:
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, password_hash=hash_password(password), role=role)
                db.add(user)
                action = "created"
            else:
                user.password_hash = hash_password(password)
                user.role = role
                user.is_active = True
                action = "reset"
            print(f"{action}: {email} ({role.value})")
        db.commit()


if __name__ == "__main__":
    main()