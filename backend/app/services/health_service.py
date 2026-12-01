"""Repository health analytics and anomaly detection service."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ResourceNotFoundError
from app.db.models.entities import Anomaly, Issue, Repository, RepositoryHealthMetric
from app.ml.anomaly.detectors import detect_health_anomalies
from app.ml.anomaly.metrics_aggregator import compute_and_persist_health_metrics
from app.services.model_registry_service import get_active_model_bundle


def get_repository_health(
    db: Session,
    repository_id: str,
    *,
    granularity: str = "weekly",
    recompute: bool = True,
) -> dict[str, Any]:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise ResourceNotFoundError("Repository", repository_id)

    if recompute:
        metrics = compute_and_persist_health_metrics(db, repository_id, granularity=granularity)
    else:
        metrics = list(
            db.scalars(
                select(RepositoryHealthMetric)
                .where(
                    RepositoryHealthMetric.repository_id == repository_id,
                    RepositoryHealthMetric.granularity == granularity,
                )
                .order_by(RepositoryHealthMetric.period_start.asc())
            ).all()
        )
        if not metrics:
            metrics = compute_and_persist_health_metrics(db, repository_id, granularity=granularity)

    total_issues = len(
        db.scalars(
            select(Issue.id).where(Issue.repository_id == repository_id, Issue.is_pull_request.is_(False))
        ).all()
    )
    open_issues = len(
        db.scalars(
            select(Issue.id).where(
                Issue.repository_id == repository_id,
                Issue.is_pull_request.is_(False),
                Issue.state == "open",
            )
        ).all()
    )

    latest = metrics[-1] if metrics else None
    res_hours = [m.median_resolution_hours for m in metrics if m.median_resolution_hours is not None]
    avg_median_res = round(sum(res_hours) / len(res_hours), 2) if res_hours else None

    return {
        "repository_id": repo.id,
        "full_name": repo.full_name,
        "granularity": granularity,
        "summary": {
            "total_ingested_issues": total_issues,
            "current_open_issues": open_issues,
            "periods_tracked": len(metrics),
            "latest_backlog_size": latest.backlog_size if latest else open_issues,
            "latest_opened_count": latest.opened_issues_count if latest else 0,
            "latest_closed_count": latest.closed_issues_count if latest else 0,
            "average_median_resolution_hours": avg_median_res,
        },
        "timeseries": metrics,
    }


def get_or_detect_anomalies(
    db: Session,
    repository_id: str,
    *,
    recompute: bool = True,
) -> list[dict[str, Any]]:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise ResourceNotFoundError("Repository", repository_id)

    health_data = get_repository_health(db, repository_id, granularity="weekly", recompute=True)
    series: list[RepositoryHealthMetric] = health_data["timeseries"]

    if recompute and len(series) >= 4:
        settings = get_settings()
        z_thresh = float(settings.load_ml_config()["anomaly_detection"]["zscore_threshold"])
        mv_id: str | None = None
        bundle = None
        try:
            mv, bundle = get_active_model_bundle(db, "health_anomaly")
            mv_id = mv.id
        except Exception:
            bundle = None

        rows = [
            {
                "id": m.id,
                "period_start": m.period_start,
                "opened_issues_count": m.opened_issues_count,
                "closed_issues_count": m.closed_issues_count,
                "reopened_issues_count": m.reopened_issues_count,
                "backlog_size": m.backlog_size,
                "median_resolution_hours": m.median_resolution_hours or 0.0,
                "bug_report_count": m.bug_report_count,
            }
            for m in series
        ]
        detected = detect_health_anomalies(rows, bundle=bundle, zscore_threshold=z_thresh)

        existing_anoms = db.scalars(
            select(Anomaly).where(Anomaly.repository_id == repository_id)
        ).all()
        from app.ml.anomaly.metrics_aggregator import _as_utc

        existing_keys = {
            (_as_utc(a.detected_at), a.metric_name) for a in existing_anoms
        }

        for item in detected:
            det_dt = _as_utc(item["detected_at"])
            if (det_dt, item["metric_name"]) not in existing_keys:
                existing_keys.add((det_dt, item["metric_name"]))
                db.add(
                    Anomaly(
                        repository_id=repository_id,
                        health_metric_id=item["health_metric_id"],
                        model_version_id=mv_id,
                        detected_at=det_dt,
                        metric_name=item["metric_name"],
                        observed_value=item["observed_value"],
                        expected_min=item["expected_min"],
                        expected_max=item["expected_max"],
                        baseline_median=item["baseline_median"],
                        anomaly_score=item["anomaly_score"],
                        severity=item["severity"],
                        diagnostic_context=item["diagnostic_context"],
                    )
                )
        db.flush()

    records = db.scalars(
        select(Anomaly)
        .where(Anomaly.repository_id == repository_id)
        .order_by(Anomaly.detected_at.desc(), Anomaly.anomaly_score.desc())
    ).all()

    return [
        {
            "id": a.id,
            "repository_id": a.repository_id,
            "detected_at": a.detected_at,
            "metric_name": a.metric_name,
            "observed_value": a.observed_value,
            "expected_min": a.expected_min,
            "expected_max": a.expected_max,
            "baseline_median": a.baseline_median,
            "anomaly_score": a.anomaly_score,
            "severity": a.severity,
            "diagnostic_context": a.diagnostic_context,
            "model_version_id": a.model_version_id,
            "model_name": "health_anomaly" if a.model_version_id else "statistical_mad",
            "is_acknowledged": a.is_acknowledged,
            "created_at": a.created_at,
        }
        for a in records
    ]
