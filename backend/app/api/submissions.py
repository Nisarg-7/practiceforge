import uuid

from app.services.submission_runner import process_submission

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

import logging
from datetime import datetime, timezone

from app.core.config import settings
from app.services.queue import QueueUnavailable, enqueue_submission

from app.api.deps import get_current_user
from app.api.problems import _can_manage, _load_visible
from app.db.session import get_db
from app.models.audit_log import AuditOutcome
from app.models.case_result import CaseResult
from app.models.problem import Problem
from app.models.submission import Submission, SubmissionKind, SubmissionStatus
from app.models.test_case import ProblemTestCase
from app.models.user import Role, User
from app.schemas.submission import (
    CaseResultOut,
    SubmissionCreate,
    SubmissionDetail,
    SubmissionPage,
    SubmissionSummary,
)
from app.services.audit import log_event

router = APIRouter(tags=["submissions"])

logger = logging.getLogger(__name__)


def _summary(submission: Submission, title: str) -> SubmissionSummary:
    return SubmissionSummary(
        id=submission.id,
        problem_id=submission.problem_id,
        problem_title=title,
        kind=submission.kind,
        status=submission.status,
        final_verdict=submission.final_verdict,
        created_at=submission.created_at,
        finished_at=submission.finished_at,
    )


def _detail(db: Session, submission: Submission, problem: Problem, user: User) -> SubmissionDetail:
    # Only the problem's author and Admins may see hidden test data. The submitter may not.
    reveal = _can_manage(user, problem)
    rows = db.execute(
        select(CaseResult, ProblemTestCase)
        .join(ProblemTestCase, ProblemTestCase.id == CaseResult.test_case_id)
        .where(CaseResult.submission_id == submission.id)
        .order_by(ProblemTestCase.position)
    ).all()

    results = []
    for result, case in rows:
        masked = case.is_hidden and not reveal
        results.append(
            CaseResultOut(
                position=case.position,
                is_hidden=case.is_hidden,
                verdict=result.verdict,
                time_ms=result.time_ms,
                memory_kb=result.memory_kb,
                input_data=None if masked else case.input_data,
                expected_output=None if masked else case.expected_output,
                actual_output=None if masked else result.actual_output,
                error_output=None if masked else result.error_output,
            )
        )
    summary = _summary(submission, problem.title)
    return SubmissionDetail(
        **summary.model_dump(), code=submission.code, attempts=submission.attempts, results=results
    )


def _create_submission(
    db: Session,
    request: Request,
    user: User,
    problem_id: uuid.UUID,
    code: str,
    kind: SubmissionKind,
) -> SubmissionDetail:
    # Same visibility rule as the problem pages: a problem you cannot see is a 404.
    problem = _load_visible(db, problem_id, user)

    count_query = (
        select(func.count()).select_from(ProblemTestCase).where(ProblemTestCase.problem_id == problem.id)
    )
    if kind == SubmissionKind.RUN:
        count_query = count_query.where(ProblemTestCase.is_hidden.is_(False))
    if not (db.scalar(count_query) or 0):
        raise HTTPException(status_code=400, detail="This problem has no tests to run against")

    # 1. Store the submission as QUEUED (the database is the source of truth).
    submission = Submission(
        user_id=user.id,
        problem_id=problem.id,
        code=code,
        kind=kind,
        status=SubmissionStatus.QUEUED,
        attempts=0,
    )
    db.add(submission)
    db.commit()

    log_event(
        db,
        action="submission.create",
        outcome=AuditOutcome.ALLOWED,
        request=request,
        user_id=user.id,
        target_type="submission",
        target_id=str(submission.id),
    )

    # 2. Hand it over for grading.
    if settings.grading_mode == "inline":
        # Dev/test fallback: grade inside the request, like before.
        process_submission(db, submission.id)
    else:
        try:
            enqueue_submission(submission.id)
        except QueueUnavailable as exc:
            # Not the student's fault: no verdict, and the details stay in the server log.
            logger.error("Could not queue submission %s: %s", submission.id, exc)
            submission.status = SubmissionStatus.FAILED_INTERNAL
            submission.finished_at = datetime.now(timezone.utc)
            db.commit()
            raise HTTPException(
                status_code=503, detail="The grading queue is unavailable. Please try again."
            )

    db.refresh(submission)
    return _detail(db, submission, problem, user)


@router.post("/problems/{problem_id}/run", response_model=SubmissionDetail, status_code=202)
def run_code(
    problem_id: uuid.UUID,
    body: SubmissionCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SubmissionDetail:
    return _create_submission(db, request, user, problem_id, body.code, SubmissionKind.RUN)


@router.post("/problems/{problem_id}/submit", response_model=SubmissionDetail, status_code=202)
def submit_code(
    problem_id: uuid.UUID,
    body: SubmissionCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SubmissionDetail:
    return _create_submission(db, request, user, problem_id, body.code, SubmissionKind.SUBMIT)


@router.get("/submissions", response_model=SubmissionPage)
def list_submissions(
    problem_id: uuid.UUID | None = None,
    kind: SubmissionKind | None = None,
    mine: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SubmissionPage:
    conditions: list[ColumnElement[bool]] = []
    owned = Submission.user_id == user.id

    # Scope is decided here, inside the SQL query, so other people's rows are never loaded.
    if mine or user.role == Role.STUDENT:
        conditions.append(owned)
    elif user.role == Role.INSTRUCTOR:
        authored = select(Problem.id).where(Problem.author_id == user.id)
        conditions.append(or_(owned, Submission.problem_id.in_(authored)))
    # Admin without "mine": no restriction.

    if problem_id is not None:
        conditions.append(Submission.problem_id == problem_id)
    if kind is not None:
        conditions.append(Submission.kind == kind)

    total = db.scalar(select(func.count()).select_from(Submission).where(*conditions)) or 0
    rows = db.execute(
        select(Submission, Problem.title)
        .join(Problem, Problem.id == Submission.problem_id)
        .where(*conditions)
        .order_by(Submission.created_at.desc(), Submission.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return SubmissionPage(
        items=[_summary(submission, title) for submission, title in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/submissions/{submission_id}", response_model=SubmissionDetail)
def get_submission(
    submission_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SubmissionDetail:
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=404, detail="Submission not found")
    problem = db.get(Problem, submission.problem_id)

    # Allowed: the owner, the problem's author, or an Admin.
    if problem is None or not (submission.user_id == user.id or _can_manage(user, problem)):
        log_event(
            db,
            action="submission.read",
            outcome=AuditOutcome.DENIED,
            request=request,
            user_id=user.id,
            target_type="submission",
            target_id=str(submission_id),
        )
        # Security: 404, not 403, so nobody can probe which submission ids exist.
        raise HTTPException(status_code=404, detail="Submission not found")
    return _detail(db, submission, problem, user)