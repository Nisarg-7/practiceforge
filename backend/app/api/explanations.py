import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.problems import _can_manage
from app.db.session import get_db
from app.models.ai_explanation import AiExplanation, ExplanationSource, ReviewStatus
from app.models.audit_log import AuditOutcome
from app.models.case_result import CaseResult
from app.models.problem import Problem
from app.models.submission import Submission
from app.models.test_case import ProblemTestCase
from app.models.user import User
from app.schemas.explanation import ExplanationOut
from app.services.audit import log_event

router = APIRouter(tags=["explanations"])


@router.get("/submissions/{submission_id}/explanations", response_model=list[ExplanationOut])
def list_explanations(
    submission_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ExplanationOut]:
    """The submitter sees APPROVED explanations only (an approved AI text replaces the
    template). The problem's author and Admins see everything, with its review status."""
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=404, detail="Submission not found")
    problem = db.get(Problem, submission.problem_id)
    manage = problem is not None and _can_manage(user, problem)

    if problem is None or not (submission.user_id == user.id or manage):
        log_event(
            db,
            action="explanation.read",
            outcome=AuditOutcome.DENIED,
            request=request,
            user_id=user.id,
            target_type="submission",
            target_id=str(submission_id),
        )
        # Security: 404, so nobody can probe which submission ids exist.
        raise HTTPException(status_code=404, detail="Submission not found")

    query = (
        select(AiExplanation, ProblemTestCase.position, ProblemTestCase.is_hidden)
        .join(CaseResult, CaseResult.id == AiExplanation.test_result_id)
        .join(ProblemTestCase, ProblemTestCase.id == CaseResult.test_case_id)
        .where(CaseResult.submission_id == submission.id)
    )
    if not manage:
        # Unreviewed or rejected explanations are never shown to the Student.
        query = query.where(AiExplanation.review_status == ReviewStatus.APPROVED)

    rows = db.execute(query.order_by(ProblemTestCase.position, AiExplanation.source)).all()

    if not manage:
        # One text per failed test: an approved AI explanation replaces the template.
        best: dict[uuid.UUID, tuple] = {}
        for entry in rows:
            current = best.get(entry[0].test_result_id)
            if current is None or (
                entry[0].source == ExplanationSource.AI and current[0].source != ExplanationSource.AI
            ):
                best[entry[0].test_result_id] = entry
        rows = sorted(best.values(), key=lambda entry: entry[1])

    return [
        ExplanationOut(
            id=item.id,
            test_position=position,
            is_hidden=is_hidden,
            source=item.source,
            model_name=item.model_name,
            model_version=item.model_version,
            explanation=item.explanation,
            hint=item.hint,
            confidence=item.confidence,
            review_status=item.review_status,
            created_at=item.created_at,
        )
        for item, position, is_hidden in rows
    ]