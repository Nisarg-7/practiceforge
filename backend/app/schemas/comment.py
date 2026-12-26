import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.explanation import strip_control
from app.schemas.validators import ensure_storable_text


class CommentCreate(BaseModel):
    # Security: unknown fields are rejected (no author_id, no submission_id), sizes are bounded.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    line_number: int = Field(ge=1, le=50000)
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def clean_body(cls, value: str) -> str:
        ensure_storable_text(value)  # no NUL, no lone surrogates
        if strip_control(value) != value:
            raise ValueError("Comment must not contain control characters")
        return value


class CommentOut(BaseModel):
    """No email or user id: the viewer only learns the reviewer's role."""

    id: uuid.UUID
    submission_id: uuid.UUID
    line_number: int
    body: str
    author_role: str  # "INSTRUCTOR", "ADMIN", or "REVIEWER" if the account no longer exists
    created_at: datetime
    can_delete: bool


class CommentList(BaseModel):
    can_comment: bool  # the server decides; the UI only displays it
    items: list[CommentOut]