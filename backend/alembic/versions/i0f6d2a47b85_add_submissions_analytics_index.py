"""index for progress analytics

Revision ID: i0f6d2a47b85
Revises: h9e5c1f36a74
Create Date: 2026-12-28 10:00:00
"""
from typing import Sequence, Union

from alembic import op

revision: str = "i0f6d2a47b85"
down_revision: Union[str, None] = "h9e5c1f36a74"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_submissions_user_kind_finished",
        "submissions",
        ["user_id", "kind", "status", "finished_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_submissions_user_kind_finished", table_name="submissions")