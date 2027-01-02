"""Progress analytics for ONE student, computed in SQL.

Only finished SUBMIT rows with a verdict count, the same rule as topic mastery: Run is practice,
and FAILED_INTERNAL, queued or unfinished rows gave the student no verdict.

SQL techniques used (good to explain in an interview):
- aggregates with FILTER and COUNT(DISTINCT ...)      -> summary and daily activity
- row_number() and a rolling avg() window             -> the improvement trend
- two row_number() partitions per topic               -> first results versus latest results

The queries are plain SQL with bound parameters. The only values placed into the SQL text are
the integer constants below. The user id always comes from the login token.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.analytics import (
    DailyPoint,
    ProgressOut,
    ProgressSummary,
    TopicProgressOut,
    TrendPoint,
)

TREND_WINDOW = 10  # each rolling rate looks at this many submits
TREND_LIMIT = 100  # the chart shows at most this many points
TOPIC_SAMPLE = 3  # first N versus latest N results per topic
MIN_ATTEMPTS_FOR_TREND = 2 * TOPIC_SAMPLE  # so the two samples never overlap
CHANGE_THRESHOLD = 0.2  # a change of 20 percentage points or more counts as a real move

_FINISHED_SUBMITS = (
    "s.user_id = :user_id AND s.kind = 'SUBMIT' AND s.status = 'DONE' "
    "AND s.final_verdict IS NOT NULL AND s.finished_at IS NOT NULL"
)

_SUMMARY_SQL = text(
    f"""
    SELECT count(*) AS submits,
           count(*) FILTER (WHERE s.final_verdict = 'ACCEPTED') AS accepted,
           count(DISTINCT s.problem_id) AS attempted,
           count(DISTINCT s.problem_id) FILTER (WHERE s.final_verdict = 'ACCEPTED') AS solved
    FROM submissions s
    WHERE {_FINISHED_SUBMITS}
    """
)

# The window is computed over the student's WHOLE history, and only then are the rows limited.
_TREND_SQL = text(
    f"""
    WITH ordered AS (
        SELECT s.finished_at,
               s.final_verdict,
               row_number() OVER (ORDER BY s.finished_at, s.id) AS n,
               avg(CAST(s.final_verdict = 'ACCEPTED' AS integer)) OVER (
                   ORDER BY s.finished_at, s.id
                   ROWS BETWEEN {int(TREND_WINDOW) - 1} PRECEDING AND CURRENT ROW
               ) AS rolling_rate
        FROM submissions s
        WHERE {_FINISHED_SUBMITS}
    )
    SELECT n, finished_at, final_verdict, rolling_rate
    FROM ordered
    ORDER BY n DESC
    LIMIT :limit
    """
)

_DAILY_SQL = text(
    f"""
    SELECT CAST(s.finished_at AT TIME ZONE 'UTC' AS date) AS day,
           count(*) AS submits,
           count(*) FILTER (WHERE s.final_verdict = 'ACCEPTED') AS accepted
    FROM submissions s
    WHERE {_FINISHED_SUBMITS} AND s.finished_at >= :since
    GROUP BY 1
    ORDER BY 1
    """
)

_TOPICS_SQL = text(
    f"""
    WITH events AS (
        SELECT t.name AS topic,
               CAST(s.final_verdict = 'ACCEPTED' AS integer) AS ok,
               row_number() OVER (PARTITION BY t.name ORDER BY s.finished_at, s.id) AS from_start,
               row_number() OVER (PARTITION BY t.name ORDER BY s.finished_at DESC, s.id DESC) AS from_end
        FROM submissions s
        JOIN problem_topics pt ON pt.problem_id = s.problem_id
        JOIN topics t ON t.id = pt.topic_id
        WHERE {_FINISHED_SUBMITS}
    )
    SELECT topic,
           count(*) AS attempts,
           avg(ok) FILTER (WHERE from_start <= {int(TOPIC_SAMPLE)}) AS first_rate,
           avg(ok) FILTER (WHERE from_end <= {int(TOPIC_SAMPLE)}) AS latest_rate
    FROM events
    GROUP BY topic
    ORDER BY topic
    """
)


def _rate(value) -> float | None:
    return None if value is None else round(float(value), 3)


def topic_status(attempts: int, first: float | None, latest: float | None) -> str:
    if attempts < MIN_ATTEMPTS_FOR_TREND or first is None or latest is None:
        return "not_enough_data"
    change = round(latest - first, 3)
    if change >= CHANGE_THRESHOLD:
        return "improving"
    if change <= -CHANGE_THRESHOLD:
        return "declining"
    return "steady"


def build_progress(db: Session, user_id: uuid.UUID, days: int) -> ProgressOut:
    row = db.execute(_SUMMARY_SQL, {"user_id": user_id}).mappings().one()
    submits, accepted = int(row["submits"]), int(row["accepted"])
    summary = ProgressSummary(
        submits=submits,
        accepted=accepted,
        acceptance_rate=round(accepted / submits, 3) if submits else None,
        problems_attempted=int(row["attempted"]),
        problems_solved=int(row["solved"]),
    )

    trend_rows = db.execute(_TREND_SQL, {"user_id": user_id, "limit": TREND_LIMIT}).mappings().all()
    trend = [
        TrendPoint(
            n=int(r["n"]),
            finished_at=r["finished_at"],
            verdict=r["final_verdict"],
            rolling_rate=round(float(r["rolling_rate"]), 3),
        )
        for r in reversed(trend_rows)  # the query returns newest first; the chart wants oldest first
    ]

    since = datetime.now(timezone.utc) - timedelta(days=days)
    daily = [
        DailyPoint(day=r["day"], submits=int(r["submits"]), accepted=int(r["accepted"]))
        for r in db.execute(_DAILY_SQL, {"user_id": user_id, "since": since}).mappings().all()
    ]

    topics: list[TopicProgressOut] = []
    for r in db.execute(_TOPICS_SQL, {"user_id": user_id}).mappings().all():
        attempts = int(r["attempts"])
        enough = attempts >= MIN_ATTEMPTS_FOR_TREND
        first = _rate(r["first_rate"]) if enough else None
        latest = _rate(r["latest_rate"]) if enough else None
        topics.append(
            TopicProgressOut(
                topic=r["topic"],
                attempts=attempts,
                first_rate=first,
                latest_rate=latest,
                change=round(latest - first, 3) if first is not None and latest is not None else None,
                status=topic_status(attempts, first, latest), #type: ignore 
            )
        )

    return ProgressOut(
        days=days,
        trend_window=TREND_WINDOW,
        summary=summary,
        trend=trend,
        daily=daily,
        topics=topics,
    )