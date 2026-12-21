"""add submissions.last_activity_at

Revision ID: c4a1d7e92b10
Revises: b8f976128a90
Create Date: 2026-12-16 10:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4a1d7e92b10"
down_revision: Union[str, None] = "b8f976128a90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "submissions",
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_submissions_status_activity",
        "submissions",
        ["status", "last_activity_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_submissions_status_activity", table_name="submissions")
    op.drop_column("submissions", "last_activity_at")