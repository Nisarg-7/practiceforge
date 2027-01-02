"""The student's own progress report as CSV: one row per finished SUBMIT, oldest first.

Only finished SUBMIT rows with a verdict count (the same rule as mastery and the dashboard).
`n` is the submission's position in the student's whole history, so it matches the dashboard
chart. At most REPORT_LIMIT rows are returned, the newest ones. The user id always comes
from the login token.
"""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.csv_export import build_csv #type: ignore 
from app.services.progress import _FINISHED_SUBMITS

REPORT_LIMIT = 5000
REPORT_HEADER = ["n", "finished_at_utc", "problem", "topics", "verdict"]

_REPORT_SQL = text(
    f"""
    WITH ordered AS (
        SELECT s.id, s.problem_id, s.finished_at, s.final_verdict,
               row_number() OVER (ORDER BY s.finished_at, s.id) AS n
        FROM submissions s
        WHERE {_FINISHED_SUBMITS}
    )
    SELECT o.n, o.finished_at, p.title, o.final_verdict,
           COALESCE(
               (SELECT string_agg(t.name, '; ' ORDER BY t.name)
                FROM problem_topics pt JOIN topics t ON t.id = pt.topic_id
                WHERE pt.problem_id = o.problem_id),
               ''
           ) AS topics
    FROM ordered o
    JOIN problems p ON p.id = o.problem_id
    ORDER BY o.n DESC
    LIMIT :limit
    """
)


def build_student_report(db: Session, user_id: uuid.UUID) -> str:
    rows = db.execute(_REPORT_SQL, {"user_id": user_id, "limit": REPORT_LIMIT}).mappings().all()
    return build_csv(
        REPORT_HEADER,
        (
            [r["n"], r["finished_at"], r["title"], r["topics"], r["final_verdict"]]
            for r in reversed(rows)  # the query returns newest first; the file reads oldest first
        ),
    )