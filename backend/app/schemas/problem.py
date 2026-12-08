import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.problem import Difficulty
from app.schemas.validators import ensure_storable_text

TOPIC_PATTERN = re.compile(r"^[a-z0-9][a-z0-9 \-]{0,48}$")


class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class TestCaseCreate(BaseModel):
    # Security: unknown fields are rejected, and sizes are bounded (untrusted input).
    model_config = ConfigDict(extra="forbid")

    input_data: str = Field(max_length=10000)
    expected_output: str = Field(min_length=1, max_length=10000)
    is_hidden: bool = False
    position: int | None = Field(None, ge=1, le=1000)

    @field_validator("input_data", "expected_output")
    @classmethod
    def storable(cls, value: str) -> str:
        return ensure_storable_text(value)


class TestCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    input_data: str
    expected_output: str
    is_hidden: bool


class ProblemCreate(BaseModel):
    """Used for both create (POST) and full replace (PUT). There is no author_id field:
    the author always comes from the login token."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=200)
    statement_md: str = Field(min_length=1, max_length=20000)
    difficulty: Difficulty
    # Same limits as the database CHECK constraints (the DB is the last line of defence).
    time_limit_ms: int = Field(2000, ge=100, le=10000)
    memory_limit_mb: int = Field(128, ge=64, le=512)
    is_published: bool = False
    topics: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("title", "statement_md")
    @classmethod
    def storable_text(cls, value: str) -> str:
        return ensure_storable_text(value)

    @field_validator("topics")
    @classmethod
    def clean_topics(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for value in values:
            name = " ".join(value.strip().lower().split())
            if not TOPIC_PATTERN.match(name):
                raise ValueError("Topic names may contain only letters, digits, spaces and '-'")
            if name not in cleaned:
                cleaned.append(name)
        return cleaned


class ProblemSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    author_id: uuid.UUID
    title: str
    difficulty: Difficulty
    time_limit_ms: int
    memory_limit_mb: int
    is_published: bool
    created_at: datetime
    topics: list[str] = []


class ProblemDetail(ProblemSummary):
    statement_md: str
    updated_at: datetime
    test_cases: list[TestCaseOut] = []


class ProblemPage(BaseModel):
    items: list[ProblemSummary]
    total: int
    page: int
    page_size: int