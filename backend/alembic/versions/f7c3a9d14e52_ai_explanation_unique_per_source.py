"""one explanation per (test result, source)

Revision ID: f7c3a9d14e52
Revises: e5b2c8f31a07
Create Date: 2026-12-23 10:00:00
"""
from typing import Sequence, Union

from alembic import op

revision: str = "f7c3a9d14e52"
down_revision: Union[str, None] = "e5b2c8f31a07"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("uq_ai_explanations_test_result_id", "ai_explanations", type_="unique")
    op.create_unique_constraint(
        "uq_ai_explanations_test_result_source", "ai_explanations", ["test_result_id", "source"]
    )


def downgrade() -> None:
    # The old rule allowed one row per result, so AI rows (the second ones) must go.
    op.execute("DELETE FROM ai_explanations WHERE source = 'AI'")
    op.drop_constraint("uq_ai_explanations_test_result_source", "ai_explanations", type_="unique")
    op.create_unique_constraint(
        "uq_ai_explanations_test_result_id", "ai_explanations", ["test_result_id"]
    )