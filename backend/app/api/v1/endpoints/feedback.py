"""Human-in-the-loop feedback endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_optional_current_user
from app.core.exceptions import ResourceNotFoundError
from app.db.models.entities import Issue, Prediction, User, UserFeedback
from app.db.repositories.repo_store import record_audit_log
from app.db.session import get_db
from app.schemas.monitoring import FeedbackCreateRequest, FeedbackListResponse, FeedbackResponse

router = APIRouter(prefix="/feedback", tags=["Feedback"])


@router.post("", response_model=FeedbackResponse)
def submit_feedback(
    payload: FeedbackCreateRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_current_user),
) -> FeedbackResponse:
    if payload.prediction_id and db.get(Prediction, payload.prediction_id) is None:
        raise ResourceNotFoundError("Prediction", payload.prediction_id)
    if payload.issue_id and db.get(Issue, payload.issue_id) is None:
        raise ResourceNotFoundError("Issue", payload.issue_id)

    fb = UserFeedback(
        prediction_id=payload.prediction_id,
        issue_id=payload.issue_id,
        user_id=user.id if user else None,
        feedback_type=payload.feedback_type,
        original_prediction=payload.original_prediction,
        corrected_value=payload.corrected_value,
        is_accurate=payload.is_accurate,
        notes=payload.notes,
    )
    db.add(fb)
    db.flush()
    record_audit_log(
        db,
        action="feedback_submitted",
        resource_type="user_feedback",
        resource_id=fb.id,
        actor_user_id=user.id if user else None,
        details={"feedback_type": fb.feedback_type, "is_accurate": fb.is_accurate},
    )
    db.commit()
    return FeedbackResponse.model_validate(fb)


@router.get("", response_model=FeedbackListResponse)
def list_feedback(
    feedback_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> FeedbackListResponse:
    stmt = select(UserFeedback).order_by(UserFeedback.created_at.desc())
    if feedback_type:
        stmt = stmt.where(UserFeedback.feedback_type == feedback_type)
    all_rows = db.scalars(stmt).all()
    total = len(all_rows)
    accurate_count = sum(1 for r in all_rows if r.is_accurate)
    agreement = round(accurate_count / total, 4) if total > 0 else None
    return FeedbackListResponse(
        items=[FeedbackResponse.model_validate(r) for r in all_rows[:limit]],
        total=total,
        agreement_rate=agreement,
    )
