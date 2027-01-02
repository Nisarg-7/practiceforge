import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_instructor_or_admin
from app.api.problems import _can_manage
from app.db.session import get_db
from app.models.audit_log import AuditOutcome
from app.models.notification import NotificationType
from app.models.problem import Problem
from app.models.review_comment import ReviewComment
from app.models.submission import Submission
from app.models.user import Role, User
from app.schemas.comment import CommentCreate, CommentList, CommentOut
from app.services.audit import log_event
from app.services.notifications import comment_message, notify_best_effort

router = APIRouter(tags=["comments"])

MAX_COMMENTS_PER_SUBMISSION = 100


def _audit(db: Session, request: Request, user: User, action: str, outcome: AuditOutcome, target: str) -> None:
    log_event(
        db,
        action=action,
        outcome=outcome,
        request=request,
        user_id=user.id,
        target_type="comment",
        target_id=target,
    )


def _load_submission(
    db: Session,
    request: Request,
    user: User,
    submission_id: uuid.UUID,
    action: str,
    not_found: str = "Submission not found",
):
    """Returns (submission, problem, may_comment). Visible to the owner, the problem's author and Admins."""
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=404, detail=not_found)
    problem = db.get(Problem, submission.problem_id)
    manage = problem is not None and _can_manage(user, problem)
    if problem is None or not (submission.user_id == user.id or manage):
        _audit(db, request, user, action, AuditOutcome.DENIED, str(submission_id))
        # Security: 404, so nobody can probe which ids exist.
        raise HTTPException(status_code=404, detail=not_found)
    return submission, problem, manage


def _out(comment: ReviewComment, author_role: Role | None, viewer: User) -> CommentOut:
    return CommentOut(
        id=comment.id,
        submission_id=comment.submission_id,
        line_number=comment.line_number,
        body=comment.body,
        author_role=author_role.value if author_role else "REVIEWER",
        created_at=comment.created_at,
        can_delete=viewer.role == Role.ADMIN or comment.author_id == viewer.id,
    )


@router.get("/submissions/{submission_id}/comments", response_model=CommentList)
def list_comments(
    submission_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CommentList:
    submission, _, manage = _load_submission(db, request, user, submission_id, "comment.read")
    rows = db.execute(
        select(ReviewComment, User.role)
        .outerjoin(User, User.id == ReviewComment.author_id)
        .where(ReviewComment.submission_id == submission.id)
        .order_by(ReviewComment.line_number, ReviewComment.created_at, ReviewComment.id)
    ).all()
    return CommentList(can_comment=manage, items=[_out(c, role, user) for c, role in rows])


@router.post("/submissions/{submission_id}/comments", response_model=CommentOut, status_code=201)
def create_comment(
    submission_id: uuid.UUID,
    body: CommentCreate,
    request: Request,
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> CommentOut:
    submission, problem, manage = _load_submission(db, request, user, submission_id, "comment.create")
    if not manage:
        # An Instructor who owns this submission but not the problem may read, not write.
        _audit(db, request, user, "comment.create", AuditOutcome.DENIED, str(submission_id))
        raise HTTPException(status_code=403, detail="Only the problem's author can comment")

    if body.line_number > submission.code.count("\n") + 1:
        raise HTTPException(status_code=400, detail="That line does not exist in this submission")
    existing = db.scalar(
        select(func.count()).select_from(ReviewComment).where(ReviewComment.submission_id == submission.id)
    ) or 0
    if existing >= MAX_COMMENTS_PER_SUBMISSION:
        raise HTTPException(status_code=400, detail="This submission has the maximum number of comments")

    comment = ReviewComment(
        submission_id=submission.id,
        author_id=user.id,  # always the logged-in user, never taken from the request body
        line_number=body.line_number,
        body=body.body,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    _audit(db, request, user, "comment.create", AuditOutcome.ALLOWED, str(comment.id))

    if submission.user_id != user.id:
        # One unread notification per submission, however many comments arrive (dedupe key).
        notify_best_effort(
            db,
            user_id=submission.user_id,
            type=NotificationType.REVIEW_COMMENT,
            message=comment_message(problem.title),
            link=f"/submissions/{submission.id}",
            dedupe_key=f"comment:{submission.id}",
        )
    return _out(comment, user.role, user)


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(
    comment_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    comment = db.get(ReviewComment, comment_id)
    if comment is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    # Same message for "missing" and "not yours to see", so existence leaks nothing.
    _load_submission(db, request, user, comment.submission_id, "comment.delete", "Comment not found")

    if not (user.role == Role.ADMIN or comment.author_id == user.id):
        _audit(db, request, user, "comment.delete", AuditOutcome.DENIED, str(comment_id))
        raise HTTPException(status_code=403, detail="You can only delete your own comments")
    db.delete(comment)
    db.commit()
    _audit(db, request, user, "comment.delete", AuditOutcome.ALLOWED, str(comment_id))
    return Response(status_code=204)