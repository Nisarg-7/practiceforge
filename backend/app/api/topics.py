from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.topic import Topic
from app.models.user import User
from app.schemas.problem import TopicOut

router = APIRouter(tags=["topics"])


@router.get("/topics", response_model=list[TopicOut])
def list_topics(
    _user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[Topic]:
    return list(db.scalars(select(Topic).order_by(Topic.name)).all())