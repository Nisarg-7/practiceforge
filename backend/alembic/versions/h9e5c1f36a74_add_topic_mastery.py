"""add topic_mastery

Revision ID: h9e5c1f36a74
Revises: g8d4b0e25f63
Create Date: 2026-12-27 10:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "h9e5c1f36a74"
down_revision: Union[str, None] = "g8d4b0e25f63"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "topic_mastery",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("mastery_score", sa.Float(), server_default=sa.text("50"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_topic_mastery_attempts_nonneg")),
        sa.CheckConstraint(
            "failures >= 0 AND failures <= attempts", name=op.f("ck_topic_mastery_failures_range")
        ),
        sa.CheckConstraint(
            "mastery_score >= 0 AND mastery_score <= 100", name=op.f("ck_topic_mastery_score_range")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_topic_mastery_user_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"], ["topics.id"], name=op.f("fk_topic_mastery_topic_id_topics"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "topic_id", name=op.f("pk_topic_mastery")),
    )
    op.create_index("ix_topic_mastery_user_score", "topic_mastery", ["user_id", "mastery_score"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_topic_mastery_user_score", table_name="topic_mastery")
    op.drop_table("topic_mastery")