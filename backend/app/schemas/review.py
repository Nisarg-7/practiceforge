import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models.ai_explanation import ReviewStatus
from app.models.submission import Verdict


class ReviewDecision(BaseModel):
    # Security: only "decision" is accepted, and only these two values.
    model_config = ConfigDict(extra="forbid")

    decision: Literal["APPROVE", "REJECT"]


class ReviewItem(BaseModel):
    """One AI explanation in the review queue. There is deliberately no student identity here."""

    id: uuid.UUID
    submission_id: uuid.UUID
    problem_id: uuid.UUID
    problem_title: str
    test_position: int
    is_hidden: bool
    verdict: Verdict
    model_name: str
    model_version: str
    explanation: str
    hint: str
    confidence: float | None
    review_status: ReviewStatus
    created_at: datetime
    reviewed_at: datetime | None


class ReviewDetail(ReviewItem):
    """What the reviewer needs to judge the text: the code and the failed test."""

    code: str
    input_data: str
    expected_output: str
    actual_output: str | None
    error_output: str | None


class ReviewPage(BaseModel):
    items: list[ReviewItem]
    total: int
    page: int
    page_size: int