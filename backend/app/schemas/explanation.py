import unicodedata
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.ai_explanation import ExplanationSource, ReviewStatus
from app.schemas.validators import ensure_storable_text

ALLOWED_WHITESPACE = "\n\t"


def strip_control(text: str, replacement: str = "?") -> str:
    """Replace control and other invisible 'C' characters (NUL, ESC, lone surrogates...)
    with a visible character. Newline and tab are kept."""
    return "".join(
        replacement if ch not in ALLOWED_WHITESPACE and unicodedata.category(ch).startswith("C") else ch
        for ch in text
    )


class ExplanationDraft(BaseModel):
    """The structured shape of one explanation. The template fallback fills it, and
    tomorrow's AI answer must pass the same checks. Model output is UNTRUSTED:
    extra fields, wrong types, huge text and control characters are all rejected."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    explanation: str = Field(min_length=1, max_length=1200)
    hint: str = Field(min_length=1, max_length=400)
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("explanation", "hint")
    @classmethod
    def clean_text(cls, value: str) -> str:
        ensure_storable_text(value)
        if strip_control(value) != value:
            raise ValueError("Text must not contain control characters")
        return value


class ExplanationOut(BaseModel):
    """What the API returns. It carries text only, never test data."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    test_position: int
    is_hidden: bool
    source: ExplanationSource
    model_name: str
    model_version: str
    explanation: str
    hint: str
    confidence: float | None
    review_status: ReviewStatus
    created_at: datetime