from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class TopicMasteryOut(BaseModel):
    """No user id: the endpoint only ever returns the caller's own data."""

    topic: str
    attempts: int
    failures: int
    mastery_score: float  # 0 to 100, rounded to one decimal
    level: Literal["not_enough_data", "weak", "developing", "strong"]
    updated_at: datetime


class MasteryOut(BaseModel):
    topics: list[TopicMasteryOut]  # weakest first
    weakest_topic: str | None  # the weakest topic that has enough attempts to judge