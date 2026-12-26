import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ReviewComment(Base):
    """An Instructor's (or Admin's) comment on one line of a submission's code."""

    __tablename__ = "review_comments"
    __table_args__ = (
        # The database also bounds the data (the API schema is stricter and checks the line exists).
        CheckConstraint("line_number >= 1", name="line_number"),
        CheckConstraint("char_length(body) BETWEEN 1 AND 2000", name="body_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Deleting the submission deletes its comments.
    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("submissions.id", ondelete="CASCADE"), index=True
    )
    # SET NULL: if the reviewer's account is deleted, the comment stays (shown as "REVIEWER").
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    line_number: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )