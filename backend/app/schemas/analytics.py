from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.models.submission import Verdict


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


class ProgressSummary(BaseModel):
    submits: int  # finished Submit rows with a verdict (Run and internal failures never count)
    accepted: int
    acceptance_rate: float | None  # 0 to 1, None before the first submit
    problems_attempted: int
    problems_solved: int


class TrendPoint(BaseModel):
    n: int  # 1 = your first graded submit
    finished_at: datetime
    verdict: Verdict
    rolling_rate: float  # acceptance rate of this submit and the 9 before it, 0 to 1


class DailyPoint(BaseModel):
    day: date  # UTC calendar day
    submits: int
    accepted: int


class TopicProgressOut(BaseModel):
    topic: str
    attempts: int
    first_rate: float | None  # acceptance rate of the first 3 results (needs 6 or more attempts)
    latest_rate: float | None  # acceptance rate of the latest 3 results
    change: float | None  # latest_rate minus first_rate
    status: Literal["improving", "declining", "steady", "not_enough_data"]


class ProgressOut(BaseModel):
    days: int  # the window used for `daily`
    trend_window: int  # how many submits each rolling_rate looks at
    summary: ProgressSummary
    trend: list[TrendPoint]  # oldest first
    daily: list[DailyPoint]  # oldest first
    topics: list[TopicProgressOut]  # sorted by topic name