import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.audit_log import AuditOutcome
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import MarkAllOut, NotificationOut, NotificationPage, UnreadCount
from app.services.audit import log_event

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _out(note: Notification) -> NotificationOut:
    return NotificationOut(
        id=note.id,
        type=note.type,
        message=note.message,
        link=note.link,
        read=note.read_at is not None,
        created_at=note.created_at,
    )


def _unread(db: Session, user_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
    ) or 0


@router.get("", response_model=NotificationPage)
def list_notifications(
    unread_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationPage:
    """Your own notifications, newest first. The filter is on the logged-in user."""
    conditions = [Notification.user_id == user.id]
    if unread_only:
        conditions.append(Notification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(Notification).where(*conditions)) or 0
    rows = db.scalars(
        select(Notification)
        .where(*conditions)
        .order_by(Notification.created_at.desc(), Notification.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return NotificationPage(
        items=[_out(row) for row in rows],
        total=total,
        unread=_unread(db, user.id),
        page=page,
        page_size=page_size,
    )


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> UnreadCount:
    return UnreadCount(unread=_unread(db, user.id))


@router.post("/read-all", response_model=MarkAllOut)
def read_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> MarkAllOut:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(timezone.utc))
    )
    db.commit()
    return MarkAllOut(marked=result.rowcount) #type: ignore 


@router.patch("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationOut:
    note = db.get(Notification, notification_id)
    if note is None or note.user_id != user.id:
        if note is not None:  # it exists but belongs to someone else: record the attempt
            log_event(
                db,
                action="notification.read",
                outcome=AuditOutcome.DENIED,
                request=request,
                user_id=user.id,
                target_type="notification",
                target_id=str(notification_id),
            )
        # Security: the same 404 for "missing" and "not yours", so ids reveal nothing.
        raise HTTPException(status_code=404, detail="Notification not found")
    if note.read_at is None:  # repeating the call changes nothing
        note.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(note)
    return _out(note)