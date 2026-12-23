import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ExplanationSource(str, enum.Enum):
    AI = "AI"
    FALLBACK = "FALLBACK"  # deterministic template, no model involved


class ReviewStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class AiExplanation(Base):
    """Help text for ONE failed test result. It never changes a verdict.

    A result can have one FALLBACK row (the template, shown at once) and one AI row
    (shown to the student only after an Instructor approves it).
    """

    __tablename__ = "ai_explanations"
    __table_args__ = (
        UniqueConstraint("test_result_id", "source", name="uq_ai_explanations_test_result_source"),
        # The database also bounds the text (the API schema is stricter).
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="confidence_range"
        ),
        CheckConstraint("char_length(explanation) <= 2000", name="explanation_length"),
        CheckConstraint("char_length(hint) <= 1000", name="hint_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Deleting the result (a regrade) deletes its explanations too.
    test_result_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("test_results.id", ondelete="CASCADE")
    )
    source: Mapped[ExplanationSource] = mapped_column(
        Enum(ExplanationSource, native_enum=False, length=20)
    )
    model_name: Mapped[str] = mapped_column(String(100))  # "template" for the fallback
    model_version: Mapped[str] = mapped_column(String(50))
    # Why the template was used: "ai_not_configured", "hidden_test", "timeout", "malformed", ...
    fallback_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    explanation: Mapped[str] = mapped_column(Text)
    hint: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, native_enum=False, length=20),
        default=ReviewStatus.PENDING,
        server_default=ReviewStatus.PENDING.name,
        index=True,
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )