from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.topic import Topic
from app.models.topic_mastery import TopicMastery
from app.models.user import User
from app.schemas.analytics import MasteryOut, TopicMasteryOut
from app.services.mastery import level_for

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