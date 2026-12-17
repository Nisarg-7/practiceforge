from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.config import settings
from app.db.session import get_db
from app.models.submission import Submission, SubmissionStatus
from app.models.user import User
from app.schemas.worker import SubmissionCounts, WorkerStatusOut
from app.services.worker_status import read_worker_status

router = APIRouter(prefix="/admin/worker", tags=["admin"])


@router.get("/status", response_model=WorkerStatusOut)
def get_worker_status(
    _admin: User = Depends(require_admin), db: Session = Depends(get_db)
) -> WorkerStatusOut:
    """Admin only. Heartbeat, queue depth and submission counts. Numbers and booleans only."""
    status = read_worker_status()

    counts = {
        row_status: number
        for row_status, number in db.execute(
            select(Submission.status, func.count()).group_by(Submission.status)
        ).all()
    }
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.submission_stale_seconds)
    stale = db.scalar(
        select(func.count())
        .select_from(Submission)
        .where(
            Submission.status == SubmissionStatus.RUNNING,
            func.coalesce(Submission.last_activity_at, Submission.created_at) < cutoff,
        )
    ) or 0

    return WorkerStatusOut(
        redis_ok=status.redis_ok,
        worker_alive=status.worker_alive,
        seconds_since_heartbeat=status.seconds_since_heartbeat,
        queue_depth=status.queue_depth,
        stale_after_seconds=settings.submission_stale_seconds,
        submissions=SubmissionCounts(
            queued=counts.get(SubmissionStatus.QUEUED, 0),
            running=counts.get(SubmissionStatus.RUNNING, 0),
            failed_internal=counts.get(SubmissionStatus.FAILED_INTERNAL, 0),
            stale_running=stale,
        ),
    )