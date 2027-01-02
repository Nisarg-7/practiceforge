import enum
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NotificationType(str, enum.Enum):
    SUBMISSION_GRADED = "SUBMISSION_GRADED"
    SUBMISSION_FAILED = "SUBMISSION_FAILED"  # our infrastructure failed: no verdict
    REVIEW_COMMENT = "REVIEW_COMMENT"
    EXPLANATION_APPROVED = "EXPLANATION_APPROVED"


class Notification(Base):
    """One event for one user. Messages hold a problem title and a verdict label only."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("char_length(message) BETWEEN 1 AND 500", name="message_length"),
        # Security: only internal paths. This blocks open redirects (https://..., //host, javascript:...).
        CheckConstraint(
            "link IS NULL OR (left(link, 1) = '/' AND left(link, 2) <> '//' AND char_length(link) <= 200)",
            name="link_shape",
        ),
        Index("ix_notifications_user_created", "user_id", "created_at"),
        # Makes "how many unread?" cheap.
        Index("ix_notifications_user_unread", "user_id", postgresql_where=text("read_at IS NULL")),
        # At most one UNREAD notification per (user, dedupe_key): no spam, no duplicates.
        Index(
            "uq_notifications_unread_dedupe",
            "user_id",
            "dedupe_key",
            unique=True,
            postgresql_where=text("read_at IS NULL AND dedupe_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    type: Mapped[NotificationType] = mapped_column(Enum(NotificationType, native_enum=False, length=30))
    message: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(200), nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())