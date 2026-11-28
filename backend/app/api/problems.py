import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_instructor_or_admin
from app.db.session import get_db
from app.models.audit_log import AuditOutcome
from app.models.problem import Difficulty, Problem
from app.models.submission import Submission
from app.models.test_case import ProblemTestCase
from app.models.topic import ProblemTopic, Topic
from app.models.user import Role, User
from app.schemas.problem import (
    ProblemCreate,
    ProblemDetail,
    ProblemPage,
    ProblemSummary,
    TestCaseCreate,
    TestCaseOut,
)
from app.services.audit import log_event

router = APIRouter(tags=["problems"])

MAX_TEST_CASES = 50


# ---------- permission helpers (the object-level rules live here) ----------

def _can_manage(user: User, problem: Problem) -> bool:
    """Only the author or an Admin may change a problem or see its hidden tests."""
    return user.role == Role.ADMIN or problem.author_id == user.id


def _can_view(user: User, problem: Problem) -> bool:
    return problem.is_published or _can_manage(user, problem)


def _visibility_condition(user: User) -> ColumnElement[bool] | None:
    """SQL version of _can_view, so lists are filtered inside the database query."""
    if user.role == Role.ADMIN:
        return None
    if user.role == Role.INSTRUCTOR:
        return or_(Problem.is_published.is_(True), Problem.author_id == user.id)
    return Problem.is_published.is_(True)


def _load_visible(db: Session, problem_id: uuid.UUID, user: User) -> Problem:
    problem = db.get(Problem, problem_id)
    # Security: a problem you may not see is reported as 404, not 403, so its existence leaks nothing.
    if problem is None or not _can_view(user, problem):
        raise HTTPException(status_code=404, detail="Problem not found")
    return problem


def _require_manage(
    db: Session, request: Request, user: User, problem: Problem, action: str
) -> None:
    if _can_manage(user, problem):
        return
    # Security: a visible-but-not-yours object is 403 and the attempt is audited.
    log_event(
        db,
        action=action,
        outcome=AuditOutcome.DENIED,
        request=request,
        user_id=user.id,
        target_type="problem",
        target_id=str(problem.id),
    )
    raise HTTPException(status_code=403, detail="You can only modify your own problems")


def _audit_ok(
    db: Session, request: Request, user: User, action: str, target_type: str, target_id: uuid.UUID
) -> None:
    log_event(
        db,
        action=action,
        outcome=AuditOutcome.ALLOWED,
        request=request,
        user_id=user.id,
        target_type=target_type,
        target_id=str(target_id),
    )


# ---------- query helpers ----------

def _topics_by_problem(db: Session, problem_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    if not problem_ids:
        return {}
    rows = db.execute(
        select(ProblemTopic.problem_id, Topic.name)
        .join(Topic, Topic.id == ProblemTopic.topic_id)
        .where(ProblemTopic.problem_id.in_(problem_ids))
        .order_by(Topic.name)
    ).all()
    result: dict[uuid.UUID, list[str]] = {}
    for problem_id, name in rows:
        result.setdefault(problem_id, []).append(name)
    return result


def _set_topics(db: Session, problem_id: uuid.UUID, names: list[str]) -> None:
    db.execute(delete(ProblemTopic).where(ProblemTopic.problem_id == problem_id))
    for name in names:
        topic = db.scalar(select(Topic).where(Topic.name == name))
        if topic is None:
            topic = Topic(name=name)
            db.add(topic)
            db.flush()
        db.add(ProblemTopic(problem_id=problem_id, topic_id=topic.id))


def _has_visible_test(db: Session, problem_id: uuid.UUID) -> bool:
    count = db.scalar(
        select(func.count())
        .select_from(ProblemTestCase)
        .where(ProblemTestCase.problem_id == problem_id, ProblemTestCase.is_hidden.is_(False))
    )
    return (count or 0) > 0


def _detail(db: Session, problem: Problem, user: User) -> ProblemDetail:
    query = select(ProblemTestCase).where(ProblemTestCase.problem_id == problem.id)
    if not _can_manage(user, problem):
        # Security: hidden tests are filtered out here, on the server, for everyone else.
        query = query.where(ProblemTestCase.is_hidden.is_(False))
    cases = db.scalars(query.order_by(ProblemTestCase.position)).all()

    detail = ProblemDetail.model_validate(problem)
    detail.topics = _topics_by_problem(db, [problem.id]).get(problem.id, [])
    detail.test_cases = [TestCaseOut.model_validate(c) for c in cases]
    return detail


# ---------- problems ----------

@router.get("/problems", response_model=ProblemPage)
def list_problems(
    difficulty: Difficulty | None = None,
    topic: str | None = Query(None, max_length=50),
    mine: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProblemPage:
    conditions: list[ColumnElement[bool]] = []
    visibility = _visibility_condition(user)
    if visibility is not None:
        conditions.append(visibility)
    if difficulty is not None:
        conditions.append(Problem.difficulty == difficulty)
    if topic:
        name = " ".join(topic.strip().lower().split())
        conditions.append(
            Problem.id.in_(
                select(ProblemTopic.problem_id)
                .join(Topic, Topic.id == ProblemTopic.topic_id)
                .where(Topic.name == name)
            )
        )
    if mine:
        conditions.append(Problem.author_id == user.id)

    total = db.scalar(select(func.count()).select_from(Problem).where(*conditions)) or 0
    problems = db.scalars(
        select(Problem)
        .where(*conditions)
        .order_by(Problem.created_at.desc(), Problem.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    topics = _topics_by_problem(db, [p.id for p in problems])
    items = []
    for problem in problems:
        summary = ProblemSummary.model_validate(problem)
        summary.topics = topics.get(problem.id, [])
        items.append(summary)
    return ProblemPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/problems/{problem_id}", response_model=ProblemDetail)
def get_problem(
    problem_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProblemDetail:
    return _detail(db, _load_visible(db, problem_id, user), user)


@router.post("/problems", response_model=ProblemDetail, status_code=201)
def create_problem(
    body: ProblemCreate,
    request: Request,
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> ProblemDetail:
    if body.is_published:
        raise HTTPException(status_code=400, detail="Add test cases before publishing")
    problem = Problem(
        author_id=user.id,  # always the logged-in user, never taken from the request body
        title=body.title,
        statement_md=body.statement_md,
        difficulty=body.difficulty,
        time_limit_ms=body.time_limit_ms,
        memory_limit_mb=body.memory_limit_mb,
        is_published=False,
    )
    db.add(problem)
    db.flush()
    _set_topics(db, problem.id, body.topics)
    db.commit()
    db.refresh(problem)
    _audit_ok(db, request, user, "problem.create", "problem", problem.id)
    return _detail(db, problem, user)


@router.put("/problems/{problem_id}", response_model=ProblemDetail)
def update_problem(
    problem_id: uuid.UUID,
    body: ProblemCreate,
    request: Request,
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> ProblemDetail:
    problem = _load_visible(db, problem_id, user)
    _require_manage(db, request, user, problem, "problem.update")

    if body.is_published and not _has_visible_test(db, problem.id):
        raise HTTPException(
            status_code=400, detail="A published problem needs at least one visible test case"
        )

    problem.title = body.title
    problem.statement_md = body.statement_md
    problem.difficulty = body.difficulty
    problem.time_limit_ms = body.time_limit_ms
    problem.memory_limit_mb = body.memory_limit_mb
    problem.is_published = body.is_published
    _set_topics(db, problem.id, body.topics)
    db.commit()
    db.refresh(problem)
    _audit_ok(db, request, user, "problem.update", "problem", problem.id)
    return _detail(db, problem, user)


@router.delete("/problems/{problem_id}", status_code=204)
def delete_problem(
    problem_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> Response:
    problem = _load_visible(db, problem_id, user)
    _require_manage(db, request, user, problem, "problem.delete")

    has_submissions = db.scalar(
        select(func.count()).select_from(Submission).where(Submission.problem_id == problem.id)
    )
    if has_submissions:
        # Deleting would also wipe students' history, so unpublish instead.
        raise HTTPException(
            status_code=409, detail="Problem has submissions; unpublish it instead of deleting"
        )
    db.delete(problem)
    db.commit()
    _audit_ok(db, request, user, "problem.delete", "problem", problem_id)
    return Response(status_code=204)


# ---------- test cases ----------

@router.post("/problems/{problem_id}/test-cases", response_model=TestCaseOut, status_code=201)
def add_test_case(
    problem_id: uuid.UUID,
    body: TestCaseCreate,
    request: Request,
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> ProblemTestCase:
    problem = _load_visible(db, problem_id, user)
    _require_manage(db, request, user, problem, "problem.add_test_case")

    count = db.scalar(
        select(func.count())
        .select_from(ProblemTestCase)
        .where(ProblemTestCase.problem_id == problem.id)
    ) or 0
    if count >= MAX_TEST_CASES:
        raise HTTPException(status_code=400, detail=f"At most {MAX_TEST_CASES} test cases")

    position = body.position
    if position is None:
        highest = db.scalar(
            select(func.max(ProblemTestCase.position)).where(
                ProblemTestCase.problem_id == problem.id
            )
        )
        position = (highest or 0) + 1

    case = ProblemTestCase(
        problem_id=problem.id,
        input_data=body.input_data,
        expected_output=body.expected_output,
        is_hidden=body.is_hidden,
        position=position,
    )
    db.add(case)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That position is already used")
    db.refresh(case)
    _audit_ok(db, request, user, "problem.add_test_case", "test_case", case.id)
    return case


def _load_case_for_management(
    db: Session, request: Request, user: User, case_id: uuid.UUID, action: str
) -> ProblemTestCase:
    case = db.get(ProblemTestCase, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Test case not found")
    problem = _load_visible(db, case.problem_id, user)
    _require_manage(db, request, user, problem, action)
    return case


@router.put("/test-cases/{case_id}", response_model=TestCaseOut)
def update_test_case(
    case_id: uuid.UUID,
    body: TestCaseCreate,
    request: Request,
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> ProblemTestCase:
    case = _load_case_for_management(db, request, user, case_id, "problem.update_test_case")
    case.input_data = body.input_data
    case.expected_output = body.expected_output
    case.is_hidden = body.is_hidden
    if body.position is not None:
        case.position = body.position
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That position is already used")
    db.refresh(case)
    _audit_ok(db, request, user, "problem.update_test_case", "test_case", case.id)
    return case


@router.delete("/test-cases/{case_id}", status_code=204)
def delete_test_case(
    case_id: uuid.UUID,
    request: Request,
    user: User = Depends(require_instructor_or_admin),
    db: Session = Depends(get_db),
) -> Response:
    case = _load_case_for_management(db, request, user, case_id, "problem.delete_test_case")
    db.delete(case)
    db.commit()
    _audit_ok(db, request, user, "problem.delete_test_case", "test_case", case_id)
    return Response(status_code=204)