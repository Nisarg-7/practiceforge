"""Weakness tracking: one row per (student, topic), updated after every graded SUBMIT.

Rules:
- Only SUBMIT counts (Run is practice). Only a finished submission with a verdict counts
  (FAILED_INTERNAL gave the student no verdict, so it is never counted).
- Accepted moves the score 30% of the way to 100. Any other verdict moves it 30% of the way
  to 0. It starts at 50. Recent results therefore count more, and a fixed topic recovers.
- Every topic of the problem gets the same result (a problem can have up to 5 topics).
- apply_submission is called inside the transaction that marks the submission DONE, so a
  submission can never be counted twice or counted without a verdict.
- rebuild_mastery recomputes everything from the stored submissions (same formula, same order).
"""

import uuid
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.submission import Submission, SubmissionKind, SubmissionStatus, Verdict
from app.models.topic import ProblemTopic
from app.models.topic_mastery import START_SCORE, TopicMastery

ALPHA = 0.3  # how far one result moves the score
MIN_ATTEMPTS_FOR_LEVEL = 3  # fewer attempts: not enough data to call a topic weak or strong
WEAK_BELOW = 40.0
STRONG_FROM = 70.0

Level = Literal["not_enough_data", "weak", "developing", "strong"]


def next_score(score: float, success: bool) -> float:
    target = 100.0 if success else 0.0
    return round(score + ALPHA * (target - score), 4)


def level_for(attempts: int, score: float) -> Level:
    if attempts < MIN_ATTEMPTS_FOR_LEVEL:
        return "not_enough_data"
    if score < WEAK_BELOW:
        return "weak"
    if score >= STRONG_FROM:
        return "strong"
    return "developing"


def apply_submission(db: Session, submission: Submission) -> int:
    """Count one finished submission. Returns how many topic rows were updated.
    The caller commits (or rolls back)."""
    if (
        submission.kind != SubmissionKind.SUBMIT
        or submission.status != SubmissionStatus.DONE
        or submission.final_verdict is None
    ):
        return 0

    success = submission.final_verdict == Verdict.ACCEPTED
    # Always the same order, so two workers can never lock the same rows in opposite orders.
    topic_ids = sorted(
        db.scalars(select(ProblemTopic.topic_id).where(ProblemTopic.problem_id == submission.problem_id)).all()
    )
    for topic_id in topic_ids:
        db.execute(
            pg_insert(TopicMastery)
            .values(
                user_id=submission.user_id,
                topic_id=topic_id,
                attempts=0,
                failures=0,
                mastery_score=START_SCORE,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "topic_id"])
        )
        # Lock the row while it is updated, and re-read it so a concurrent change is not lost.
        row = db.execute(
            select(TopicMastery)
            .where(TopicMastery.user_id == submission.user_id, TopicMastery.topic_id == topic_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one()
        row.attempts += 1
        if not success:
            row.failures += 1
        row.mastery_score = next_score(row.mastery_score, success)
    db.flush()
    return len(topic_ids)


def rebuild_mastery(db: Session, user_id: uuid.UUID | None = None) -> int:
    """Recompute mastery from the stored submissions (one user, or everyone).
    Returns the number of (student, topic) rows written. Run it when no grading is happening."""
    delete_stmt = delete(TopicMastery)
    query = (
        select(Submission.user_id, ProblemTopic.topic_id, Submission.final_verdict)
        .join(ProblemTopic, ProblemTopic.problem_id == Submission.problem_id)
        .where(
            Submission.kind == SubmissionKind.SUBMIT,
            Submission.status == SubmissionStatus.DONE,
            Submission.final_verdict.is_not(None),
        )
    )
    if user_id is not None:
        delete_stmt = delete_stmt.where(TopicMastery.user_id == user_id)
        query = query.where(Submission.user_id == user_id)

    # Oldest first: the formula depends on the order of results.
    rows = db.execute(
        query.order_by(Submission.finished_at, Submission.created_at, Submission.id, ProblemTopic.topic_id)
    ).all()

    state: dict[tuple[uuid.UUID, uuid.UUID], list] = {}
    for owner_id, topic_id, verdict in rows:
        item = state.setdefault((owner_id, topic_id), [0, 0, START_SCORE])
        success = verdict == Verdict.ACCEPTED
        item[0] += 1
        item[1] += 0 if success else 1
        item[2] = next_score(item[2], success)

    db.execute(delete_stmt)
    db.add_all(
        TopicMastery(user_id=owner_id, topic_id=topic_id, attempts=attempts, failures=failures, mastery_score=score)
        for (owner_id, topic_id), (attempts, failures, score) in state.items()
    )
    db.commit()
    return len(state)