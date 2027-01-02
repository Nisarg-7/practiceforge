import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_instructor_or_admin
from app.api.problems import _can_manage
from app.db.session import get_db
from app.models.ai_explanation import AiExplanation, ExplanationSource, ReviewStatus
from app.models.audit_log import AuditOutcome
from app.models.case_result import CaseResult
from app.models.notification import NotificationType
from app.models.problem import Problem
from app.models.submission import Submission
from app.models.test_case import ProblemTestCase
from app.models.user import Role, User
from app.schemas.review import ReviewDecision, ReviewDetail, ReviewItem, ReviewPage
from app.services.audit import log_event
from app.services.notifications import approved_message, notify_best_effort

router = APIRouter(prefix="/review", tags=["review"])


def _joined(query):
    """explanation -> test result -> test case -> submission -> problem."""
    return (
        query.join(CaseResult, CaseResult.id == AiExplanation.test_result_id)
        .join(ProblemTestCase, ProblemTestCase.id == CaseResult.test_case_id)
        .join(Submission, Submission.id == CaseResult.submission_id)
        .join(Problem, Problem.id == Submission.problem_id)
    )


def _full_select():
    return _joined(
        select(AiExplanation, CaseResult, ProblemTestCase, Submission, Problem).select_from(AiExplanation)
    )


def _item(exp: AiExplanation, result: CaseResult, case: ProblemTestCase, submission: Submission, problem: Problem) -> ReviewItem:
    return ReviewItem(
        id=exp.id,
        submission_id=submission.id,
        problem_id=problem.id,
        problem_title=problem.title,
        test_position=case.position,
        is_hidden=case.is_hidden,
        verdict=result.verdict,
        model_name=exp.model_name,
        model_version=exp.model_version,
        explanation=exp.explanation,
        hint=exp.hint,
        confidence=exp.confidence,
        review_status=exp.review_status,
        created_at=exp.created_at,
        reviewed_at=exp.reviewed_at,
    )


def _load(db: Session, request: Request, user: User, explanation_id: uuid.UUID, action: str):
    row = db.execute(_full_select().where(AiExplanation.id == explanation_id)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Explanation not found")
    problem = row[4]
    if not _can_manage(user, problem):
        log_event(
            db,
            action=action,
            outcome=AuditOutcome.DENIED,
            request=request,
            user_id=user.id,
            target_type="explanation",
            target_id=str(explanation_id),
        )
        # Security: 404, so nobody can probe which explanation ids exist.
        raise HTTPException(status_code=404, detail="Explanation not found")
    return row


@router.get("/explanations", response_model=ReviewPage)
def list_queue(
    status: ReviewStatus = ReviewStatus.PENDING,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> ReviewPage:
    """AI explanations on the problems you wrote (an Admin sees all). Template rows are not listed."""
    conditions = [AiExplanation.source == ExplanationSource.AI, AiExplanation.review_status == status]
    if user.role != Role.ADMIN:
        # Scope lives in the SQL query, so other people's rows are never loaded.
        conditions.append(Problem.author_id == user.id)

    total = db.scalar(_joined(select(func.count()).select_from(AiExplanation)).where(*conditions)) or 0
    if status == ReviewStatus.PENDING:
        order = (AiExplanation.created_at.asc(), AiExplanation.id)  # oldest first, like a queue
    else:
        order = (AiExplanation.reviewed_at.desc().nulls_last(), AiExplanation.id)
    rows = db.execute(
        _full_select().where(*conditions).order_by(*order).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return ReviewPage(
        items=[_item(*row) for row in rows], total=total, page=page, page_size=page_size
    )


@router.get("/explanations/{explanation_id}", response_model=ReviewDetail)
def get_review_item(
    explanation_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> ReviewDetail:
    exp, result, case, submission, problem = _load(db, request, user, explanation_id, "explanation.review_read")
    return ReviewDetail(
        **_item(exp, result, case, submission, problem).model_dump(),
        code=submission.code,
        input_data=case.input_data,
        expected_output=case.expected_output,
        actual_output=result.actual_output,
        error_output=result.error_output,
    )


@router.patch("/explanations/{explanation_id}", response_model=ReviewItem)
def decide(
    explanation_id: uuid.UUID,
    body: ReviewDecision,
    request: Request,
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> ReviewItem:
    exp, result, case, submission, problem = _load(db, request, user, explanation_id, "explanation.review")
    if exp.source != ExplanationSource.AI:
        raise HTTPException(status_code=409, detail="Only AI explanations are reviewed")

    new_status = ReviewStatus.APPROVED if body.decision == "APPROVE" else ReviewStatus.REJECTED
    if exp.review_status != new_status:  # repeating a decision changes nothing and is not logged
        exp.review_status = new_status
        exp.reviewed_by = user.id
        exp.reviewed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(exp)
        log_event(
            db,
            action="explanation.approve" if new_status == ReviewStatus.APPROVED else "explanation.reject",
            outcome=AuditOutcome.ALLOWED,
            request=request,
            user_id=user.id,
            target_type="explanation",
            target_id=str(exp.id),
        )
        # Only an approval is news for the student (they now see the AI text). A rejection is silent.
        if new_status == ReviewStatus.APPROVED and submission.user_id != user.id:
            notify_best_effort(
                db,
                user_id=submission.user_id,
                type=NotificationType.EXPLANATION_APPROVED,
                message=approved_message(problem.title),
                link=f"/submissions/{submission.id}",
                dedupe_key=f"approved:{exp.id}",
            )
    return _item(exp, result, case, submission, problem)