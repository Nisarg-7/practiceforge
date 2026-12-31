import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.notification import NotificationType


class NotificationOut(BaseModel):
    id: uuid.UUID
    type: NotificationType
    message: str  # plain text: show it as text, never as HTML
    link: str | None  # an internal path such as /submissions/<id>
    read: bool
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    total: int  # matching the filter
    unread: int  # all unread, whatever the filter
    page: int
    page_size: int


class UnreadCount(BaseModel):
    unread: int


class MarkAllOut(BaseModel):
    marked: int