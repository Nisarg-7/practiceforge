import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

START_SCORE = 50.0  # a topic with no history sits in the middle


class TopicMastery(Base):
    """How well one student is doing on one topic. Updated after every graded Submit."""

    __tablename__ = "topic_mastery"
    __table_args__ = (
        # The database also protects the numbers, even if the code has a bug.
        CheckConstraint("attempts >= 0", name="attempts_nonneg"),
        CheckConstraint("failures >= 0 AND failures <= attempts", name="failures_range"),
        CheckConstraint("mastery_score >= 0 AND mastery_score <= 100", name="score_range"),
        # Speeds up "this student's weakest topics" (ORDER BY mastery_score).
        Index("ix_topic_mastery_user_score", "user_id", "mastery_score"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    mastery_score: Mapped[float] = mapped_column(
        Float, default=START_SCORE, server_default=text("50")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )