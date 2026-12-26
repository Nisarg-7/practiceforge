"""add ai_explanations

Revision ID: e5b2c8f31a07
Revises: c4a1d7e92b10
Create Date: 2026-12-22 10:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5b2c8f31a07"
down_revision: Union[str, None] = "c4a1d7e92b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_explanations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("test_result_id", sa.Uuid(), nullable=False),
        sa.Column(
            "source",
            sa.Enum("AI", "FALLBACK", name="explanationsource", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column("model_version", sa.String(length=50), nullable=False),
        sa.Column("fallback_reason", sa.String(length=50), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("hint", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column(
            "review_status",
            sa.Enum("PENDING", "APPROVED", "REJECTED", name="reviewstatus", native_enum=False, length=20),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name=op.f("ck_ai_explanations_confidence_range"),
        ),
        sa.CheckConstraint(
            "char_length(explanation) <= 2000", name=op.f("ck_ai_explanations_explanation_length")
        ),
        sa.CheckConstraint("char_length(hint) <= 1000", name=op.f("ck_ai_explanations_hint_length")),
        sa.ForeignKeyConstraint(
            ["test_result_id"],
            ["test_results.id"],
            name=op.f("fk_ai_explanations_test_result_id_test_results"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_ai_explanations_reviewed_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_explanations")),
        sa.UniqueConstraint("test_result_id", name=op.f("uq_ai_explanations_test_result_id")),
    )
    op.create_index(
        op.f("ix_ai_explanations_review_status"), "ai_explanations", ["review_status"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_ai_explanations_review_status"), table_name="ai_explanations")
    op.drop_table("ai_explanations")