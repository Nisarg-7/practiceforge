"""Creating notifications. Messages contain a problem title and a verdict label only:
never code, test data, outputs or reviewer names.

add_notification            : plain insert. The caller commits (or rolls back).
notify_best_effort          : own savepoint and commit. A failure is logged and ignored,
                              so a notification problem can never break the real action.
At most ONE unread notification per (user, dedupe_key) exists (a partial unique index),
so repeated events do not spam; after the user reads it, the next event notifies again.
"""

import logging
import uuid

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.notification import Notification, NotificationType
from app.models.submission import Verdict
from app.schemas.explanation import strip_control

logger = logging.getLogger(__name__)

MAX_MESSAGE = 500
MAX_TITLE = 100
MAX_LINK = 200

VERDICT_LABEL = {
    Verdict.ACCEPTED: "Accepted",
    Verdict.WRONG_ANSWER: "Wrong Answer",
    Verdict.TIME_LIMIT: "Time Limit Exceeded",
    Verdict.MEMORY_LIMIT: "Memory Limit Exceeded",
    Verdict.RUNTIME_ERROR: "Runtime Error",
    Verdict.COMPILE_ERROR: "Compile/Syntax Error",
}

_UNREAD_DEDUPE = text("read_at IS NULL AND dedupe_key IS NOT NULL")


def clean_title(title: str | None) -> str:
    """A problem title is written by an Instructor, so it is cleaned before it goes into a message."""
    cleaned = " ".join(strip_control(title or "").split())
    if not cleaned:
        return "a problem"
    return cleaned if len(cleaned) <= MAX_TITLE else cleaned[: MAX_TITLE - 1].rstrip() + "…"


def graded_message(title: str | None, verdict: Verdict) -> str:
    return f'Your submission to "{clean_title(title)}" was graded: {VERDICT_LABEL[verdict]}.'


def failed_message(title: str | None) -> str:
    return (
        f'Your submission to "{clean_title(title)}" could not be graded because of a problem on our side. '
        "This is not a verdict on your code. Please submit again."
    )


def comment_message(title: str | None) -> str:
    return f'A reviewer commented on your submission to "{clean_title(title)}".'


def approved_message(title: str | None) -> str:
    return f'A reviewer approved the help text for your submission to "{clean_title(title)}".'


def _safe_link(link: str | None) -> str | None:
    if link is None:
        return None
    if not link.startswith("/") or link.startswith("//") or len(link) > MAX_LINK:
        raise ValueError("A notification link must be an internal path")
    return link


def _clip(message: str) -> str:
    message = strip_control(message).strip()
    return message if len(message) <= MAX_MESSAGE else message[: MAX_MESSAGE - 1].rstrip() + "…"


def add_notification(
    db: Session,
    *,
    user_id: uuid.UUID,
    type: NotificationType,
    message: str,
    link: str | None,
    dedupe_key: str | None = None,
) -> bool:
    """Insert one notification. Returns False when an unread one with the same dedupe_key already exists."""
    result = db.execute(
        pg_insert(Notification)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            type=type,
            message=_clip(message),
            link=_safe_link(link),
            dedupe_key=dedupe_key,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"], index_where=_UNREAD_DEDUPE)
    )
    return result.rowcount == 1 #type: ignore 


def notify_best_effort(db: Session, **kwargs) -> None:
    try:
        with db.begin_nested():
            add_notification(db, **kwargs)
        db.commit()
    except Exception:
        logger.exception("Could not create a notification")
        db.rollback()