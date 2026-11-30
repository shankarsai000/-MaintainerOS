"""Monitoring, drift analysis, model registry, and promotion/rollback endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_optional_current_user
from app.db.models.entities import MLExperiment, ModelVersion, Prediction, User, UserFeedback
from app.db.session import get_db
from app.monitoring.drift import compute_drift_report
from app.monitoring.metrics import telemetry
from app.schemas.monitoring import (
    ExperimentResponse,
    ModelVersionResponse,
    MonitoringDriftResponse,
    MonitoringModelsResponse,
    MonitoringOverviewResponse,
)
from app.services.model_registry_service import (
    promote_candidate_model,
    rollback_to_model_version,
)
from app.workers.queue import get_queue_stats

router = APIRouter(prefix="/monitoring", tags=["Monitoring & Model Registry"])


@router.get("/overview", response_model=MonitoringOverviewResponse)
def monitoring_overview(db: Session = Depends(get_db)) -> MonitoringOverviewResponse:
    snap = telemetry.snapshot()
    q_stats = get_queue_stats()

    preds = db.scalars(select(Prediction)).all()
    by_type: dict[str, int] = {}
    confs: list[float] = []
    review_count = 0
    for p in preds:
        by_type[p.prediction_type] = by_type.get(p.prediction_type, 0) + 1
        confs.append(float(p.confidence_score))
        if p.needs_review:
            review_count += 1

    fb_items = db.scalars(select(UserFeedback)).all()
    fb_total = len(fb_items)
    fb_acc = sum(1 for f in fb_items if f.is_accurate)

    return MonitoringOverviewResponse(
        service_status="healthy",
        total_requests=int(snap["total_requests"]),
        error_rate=float(snap["error_rate"]),
        p95_latency_ms=float(snap["p95_latency_ms"]),
        queue_depth=q_stats["queue_depth"],
        worker_failures=q_stats["worker_failures"],
        total_predictions=len(preds),
        predictions_by_type=by_type,
        average_confidence=round(sum(confs) / len(confs), 4) if confs else None,
        needs_review_rate=round(review_count / len(preds), 4) if preds else None,
        feedback_count=fb_total,
        feedback_agreement_rate=round(fb_acc / fb_total, 4) if fb_total > 0 else None,
    )


@router.get("/models", response_model=MonitoringModelsResponse)
def monitoring_models(db: Session = Depends(get_db)) -> MonitoringModelsResponse:
    models = db.scalars(
        select(ModelVersion).order_by(ModelVersion.model_name.asc(), ModelVersion.created_at.desc())
    ).all()
    exps = db.scalars(
        select(MLExperiment).order_by(MLExperiment.created_at.desc()).limit(30)
    ).all()
    return MonitoringModelsResponse(
        models=[ModelVersionResponse.model_validate(m) for m in models],
        experiments=[ExperimentResponse.model_validate(e) for e in exps],
    )


@router.post("/models/{model_version_id}/promote", response_model=ModelVersionResponse)
def promote_model(
    model_version_id: str,
    bypass_gate: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_current_user),
) -> ModelVersionResponse:
    mv = promote_candidate_model(
        db,
        model_version_id,
        actor_user_id=user.id if user else None,
        bypass_gate=bypass_gate,
    )
    db.commit()
    return ModelVersionResponse.model_validate(mv)


@router.post("/models/{model_version_id}/rollback", response_model=ModelVersionResponse)
def rollback_model(
    model_version_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_current_user),
) -> ModelVersionResponse:
    mv = rollback_to_model_version(
        db,
        model_version_id,
        actor_user_id=user.id if user else None,
    )
    db.commit()
    return ModelVersionResponse.model_validate(mv)


@router.get("/drift", response_model=MonitoringDriftResponse)
def monitoring_drift(db: Session = Depends(get_db)) -> MonitoringDriftResponse:
    report = compute_drift_report(db)
    return MonitoringDriftResponse(**report)
