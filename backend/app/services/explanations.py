"""Creates the help for a graded submission.

Always: a template explanation (deterministic, safe), stored APPROVED so the student has help
at once. Also, when a provider is configured and every check passes: an AI explanation,
stored PENDING (students see it only after an Instructor approves it).

Every AI failure ends in the template, with the reason in fallback_reason.
Nothing here can change a verdict.
"""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ai_explanation import AiExplanation, ExplanationSource, ReviewStatus
from app.models.case_result import CaseResult
from app.models.problem import Problem
from app.models.submission import Submission, Verdict
from app.models.test_case import ProblemTestCase
from app.schemas.explanation import ExplanationDraft
from app.services import rate_limit
from app.services.ai_prompt import (
    SYSTEM_PROMPT,
    AiOutputError,
    build_user_prompt,
    parse_ai_response,
)
from app.services.ai_provider import AiProvider, get_provider
from app.services.explain_fallback import (
    TEMPLATE_NAME,
    TEMPLATE_VERSION,
    FailureFacts,
    build_fallback,
)

logger = logging.getLogger(__name__)


def _first_failure(db: Session, submission_id: uuid.UUID):
    """The FIRST failing test (the final verdict is the first failure), or None."""
    return db.execute(
        select(CaseResult, ProblemTestCase)
        .join(ProblemTestCase, ProblemTestCase.id == CaseResult.test_case_id)
        .where(CaseResult.submission_id == submission_id, CaseResult.verdict != Verdict.ACCEPTED)
        .order_by(ProblemTestCase.position)
        .limit(1)
    ).first()


def _call_provider(provider: AiProvider, user_prompt: str) -> str:
    """Run the provider in a thread and stop waiting after the timeout, whatever it does."""
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai")
    future = executor.submit(
        provider.complete,
        SYSTEM_PROMPT,
        user_prompt,
        timeout_seconds=settings.ai_timeout_seconds,
    )
    try:
        return future.result(timeout=settings.ai_timeout_seconds + 1)
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _try_ai(
    provider: AiProvider | None,
    facts: FailureFacts,
    code: str,
    title: str,
    user_id: uuid.UUID,
) -> tuple[ExplanationDraft | None, str | None]:
    """Returns (draft, None) on success, or (None, reason) when the template must be used."""
    if provider is None:
        return None, "ai_not_configured"
    if facts.is_hidden and facts.verdict != Verdict.COMPILE_ERROR:
        return None, "hidden_test"  # hidden test data never goes to a model

    try:
        allowed = rate_limit.check("ai", user_id, settings.rate_limit_ai_per_minute).allowed
    except rate_limit.RateLimiterUnavailable:
        return None, "rate_limit_unavailable"  # fail closed: no AI call without a working limiter
    if not allowed:
        return None, "rate_limited"

    try:
        raw = _call_provider(provider, build_user_prompt(facts, code, title))
    except FuturesTimeout:
        logger.warning("AI provider timed out")
        return None, "timeout"
    except Exception as exc:  # any provider failure: details stay out of the logs and the API
        logger.warning("AI provider failed: %s", type(exc).__name__)
        return None, "provider_error"

    try:
        draft = parse_ai_response(raw)
    except AiOutputError as exc:
        logger.warning("AI answer rejected: %s", exc.reason)
        return None, exc.reason
    if draft.confidence < settings.ai_min_confidence:
        return None, "low_confidence"
    return draft, None


def create_explanation(db: Session, submission_id: uuid.UUID) -> AiExplanation | None:
    """Idempotent: if the failing result already has explanations, they are returned unchanged.
    Returns None when every test passed."""
    row = _first_failure(db, submission_id)
    if row is None:
        return None
    result, case = row

    existing = db.scalars(select(AiExplanation).where(AiExplanation.test_result_id == result.id)).all()
    if existing:
        return next((e for e in existing if e.source == ExplanationSource.AI), existing[0])

    submission = db.get(Submission, submission_id)
    problem = db.get(Problem, submission.problem_id) #type: ignore 
    facts = FailureFacts(
        verdict=result.verdict,
        is_hidden=case.is_hidden,
        input_data=case.input_data,
        expected_output=case.expected_output,
        actual_output=result.actual_output,
        error_output=result.error_output,
    )

    provider = get_provider()
    ai_draft, reason = _try_ai(
        provider, facts, submission.code, problem.title if problem else "", submission.user_id #type: ignore 
    )

    template = build_fallback(facts)
    template_row = AiExplanation(
        test_result_id=result.id,
        source=ExplanationSource.FALLBACK,
        model_name=TEMPLATE_NAME,
        model_version=TEMPLATE_VERSION,
        # If the AI worked, the template is the help until an Instructor reviews the AI text.
        fallback_reason=reason or "awaiting_review",
        explanation=template.explanation,
        hint=template.hint,
        confidence=template.confidence,
        review_status=ReviewStatus.APPROVED,
    )
    db.add(template_row)

    ai_row = None
    if ai_draft is not None and provider is not None:
        ai_row = AiExplanation(
            test_result_id=result.id,
            source=ExplanationSource.AI,
            model_name=provider.name[:100],
            model_version=provider.version[:50],
            fallback_reason=None,
            explanation=ai_draft.explanation,
            hint=ai_draft.hint,
            confidence=ai_draft.confidence,
            review_status=ReviewStatus.PENDING,
        )
        db.add(ai_row)

    db.commit()
    return ai_row or template_row