"""Creates the explanation for a graded submission. Today: the template fallback only.
Day 26 adds the AI path in front of it; this stays the safety net."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ai_explanation import AiExplanation, ExplanationSource, ReviewStatus
from app.models.case_result import CaseResult
from app.models.submission import Verdict
from app.models.test_case import ProblemTestCase
from app.services.explain_fallback import (
    TEMPLATE_NAME,
    TEMPLATE_VERSION,
    FailureFacts,
    build_fallback,
)


def create_fallback_explanation(db: Session, submission_id: uuid.UUID) -> AiExplanation | None:
    """Explain the FIRST failing test of a submission (the final verdict is the first failure).

    Idempotent: an existing explanation is returned unchanged. Returns None when every test passed.
    Template text is deterministic and safe, so it is stored as APPROVED without review.
    """
    row = db.execute(
        select(CaseResult, ProblemTestCase)
        .join(ProblemTestCase, ProblemTestCase.id == CaseResult.test_case_id)
        .where(CaseResult.submission_id == submission_id, CaseResult.verdict != Verdict.ACCEPTED)
        .order_by(ProblemTestCase.position)
        .limit(1)
    ).first()
    if row is None:
        return None
    result, case = row

    existing = db.scalar(select(AiExplanation).where(AiExplanation.test_result_id == result.id))
    if existing is not None:
        return existing

    draft = build_fallback(
        FailureFacts(
            verdict=result.verdict,
            is_hidden=case.is_hidden,
            input_data=case.input_data,
            expected_output=case.expected_output,
            actual_output=result.actual_output,
            error_output=result.error_output,
        )
    )
    explanation = AiExplanation(
        test_result_id=result.id,
        source=ExplanationSource.FALLBACK,
        model_name=TEMPLATE_NAME,
        model_version=TEMPLATE_VERSION,
        fallback_reason="ai_not_configured",
        explanation=draft.explanation,
        hint=draft.hint,
        confidence=draft.confidence,
        review_status=ReviewStatus.APPROVED,
    )
    db.add(explanation)
    db.commit()
    return explanation