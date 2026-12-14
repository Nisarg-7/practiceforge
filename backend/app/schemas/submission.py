import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.submission import SubmissionKind, SubmissionStatus, Verdict
from app.schemas.validators import ensure_storable_text

class SubmissionCreate(BaseModel):
    # Security: unknown fields are rejected, and code size is bounded (same 50,000 limit as the DB CHECK).
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=50000)

    @field_validator("code")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Code must not be blank")
        return ensure_storable_text(value)


class CaseResultOut(BaseModel):
    position: int
    is_hidden: bool
    verdict: Verdict
    time_ms: int | None
    memory_kb: int | None
    # For hidden tests these stay None unless the viewer is the problem's author or an Admin.
    input_data: str | None = None
    expected_output: str | None = None
    actual_output: str | None = None
    error_output: str | None = None


class SubmissionSummary(BaseModel):
    id: uuid.UUID
    problem_id: uuid.UUID
    problem_title: str
    kind: SubmissionKind
    status: SubmissionStatus
    final_verdict: Verdict | None
    created_at: datetime
    finished_at: datetime | None


class SubmissionDetail(SubmissionSummary):
    code: str
    attempts: int
    results: list[CaseResultOut] = []


class SubmissionPage(BaseModel):
    items: list[SubmissionSummary]
    total: int
    page: int
    page_size: int