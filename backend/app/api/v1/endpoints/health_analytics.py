"""Repository health analytics and anomaly endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_optional_current_user
from app.core.exceptions import ResourceNotFoundError
from app.db.models.entities import Anomaly, User
from app.db.repositories.repo_store import record_audit_log
from app.db.session import get_db
from app.schemas.monitoring import (
    AnomalyListResponse,
    AnomalyRecordResponse,
    HealthMetricPoint,
    RepositoryHealthResponse,
)
from app.services.health_service import get_or_detect_anomalies, get_repository_health

router = APIRouter(tags=["Repository Health & Anomalies"])


@router.get("/repositories/{repository_id}/health", response_model=RepositoryHealthResponse)
def read_repository_health(
    repository_id: str,
    granularity: str = Query(default="weekly", pattern="^(daily|weekly)$"),
    db: Session = Depends(get_db),
) -> RepositoryHealthResponse:
    data = get_repository_health(db, repository_id, granularity=granularity, recompute=True)
    db.commit()
    return RepositoryHealthResponse(
        repository_id=data["repository_id"],
        full_name=data["full_name"],
        granularity=data["granularity"],
        summary=data["summary"],
        timeseries=[HealthMetricPoint.model_validate(m) for m in data["timeseries"]],
    )


@router.get("/repositories/{repository_id}/anomalies", response_model=AnomalyListResponse)
def read_repository_anomalies(
    repository_id: str,
    db: Session = Depends(get_db),
) -> AnomalyListResponse:
    items = get_or_detect_anomalies(db, repository_id, recompute=True)
    db.commit()
    return AnomalyListResponse(
        repository_id=repository_id,
        items=[AnomalyRecordResponse(**i) for i in items],
    )


@router.post("/anomalies/{anomaly_id}/acknowledge", response_model=AnomalyRecordResponse)
def acknowledge_anomaly(
    anomaly_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_current_user),
) -> AnomalyRecordResponse:
    anomaly = db.get(Anomaly, anomaly_id)
    if anomaly is None:
        raise ResourceNotFoundError("Anomaly", anomaly_id)
    anomaly.is_acknowledged = True
    anomaly.reviewed_by_user_id = user.id if user else None
    record_audit_log(
        db,
        action="anomaly_acknowledged",
        resource_type="anomaly",
        resource_id=anomaly.id,
        actor_user_id=user.id if user else None,
    )
    db.commit()
    return AnomalyRecordResponse(
        id=anomaly.id,
        repository_id=anomaly.repository_id,
        detected_at=anomaly.detected_at,
        metric_name=anomaly.metric_name,
        observed_value=anomaly.observed_value,
        expected_min=anomaly.expected_min,
        expected_max=anomaly.expected_max,
        baseline_median=anomaly.baseline_median,
        anomaly_score=anomaly.anomaly_score,
        severity=anomaly.severity,
        diagnostic_context=anomaly.diagnostic_context,
        model_version_id=anomaly.model_version_id,
        model_name="health_anomaly" if anomaly.model_version_id else "statistical_mad",
        is_acknowledged=anomaly.is_acknowledged,
        created_at=anomaly.created_at,
    )
