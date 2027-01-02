from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.audit_log import AuditOutcome
from app.models.topic import Topic
from app.models.topic_mastery import TopicMastery
from app.models.user import User
from app.schemas.analytics import MasteryOut, ProgressOut, TopicMasteryOut
from app.services.audit import log_event
from app.services.csv_export import csv_response #type: ignore 
from app.services.mastery import level_for
from app.services.progress import build_progress
from app.services.reports import build_student_report

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/mastery", response_model=MasteryOut)
def get_mastery(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> MasteryOut:
    """Your own mastery per topic, weakest first. The filter is on the logged-in user,
    so there is no way to ask for someone else's data."""
    rows = db.execute(
        select(TopicMastery, Topic.name)
        .join(Topic, Topic.id == TopicMastery.topic_id)
        .where(TopicMastery.user_id == user.id)
        .order_by(TopicMastery.mastery_score.asc(), Topic.name)  # uses ix_topic_mastery_user_score
    ).all()

    items = [
        TopicMasteryOut(
            topic=name,
            attempts=row.attempts,
            failures=row.failures,
            mastery_score=round(row.mastery_score, 1),
            level=level_for(row.attempts, row.mastery_score),
            updated_at=row.updated_at,
        )
        for row, name in rows
    ]
    weakest = next((item.topic for item in items if item.level != "not_enough_data"), None)
    return MasteryOut(topics=items, weakest_topic=weakest)


@router.get("/progress", response_model=ProgressOut)
def get_progress(
    days: int = Query(30, ge=7, le=365),  # only the window of the daily activity list
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProgressOut:
    """Your own progress: totals, a rolling success-rate trend, daily activity and, per topic,
    your first results compared with your latest. Computed in SQL for the logged-in user only."""
    return build_progress(db, user.id, days)


@router.get("/report.csv", response_class=Response)
def download_report(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Your own graded submissions as a CSV file (at most 5,000 rows, newest kept).
    There is no parameter for a user id, so nobody else's data can be requested."""
    content = build_student_report(db, user.id)
    log_event(
        db,
        action="report.export",
        outcome=AuditOutcome.ALLOWED,
        request=request,
        user_id=user.id,
        target_type="report",
        target_id="progress",
    )
    return csv_response(content, "practiceforge-progress.csv")