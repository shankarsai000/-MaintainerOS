"""Automated end-to-end onboarding workflow: train/verify models, classify, embed, score risk + SHAP, compute health & anomalies."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models.entities import Issue
from app.db.repositories.ml_store import get_production_model
from app.services.health_service import get_or_detect_anomalies, get_repository_health
from app.services.intelligence_service import (
    ensure_issue_embedding,
    run_classification,
    run_duplicate_retrieval,
    run_resolution_risk,
)

logger = get_logger(__name__)

REQUIRED_MODELS = (
    "issue_classifier",
    "duplicate_embedder",
    "resolution_risk",
    "health_anomaly",
)


def ensure_production_models_ready(db: Session) -> tuple[bool, bool]:
    """
    Ensure all 4 ML model families have active production versions.
    Returns (all_ready, trained_now).
    """
    missing = [name for name in REQUIRED_MODELS if get_production_model(db, name) is None]
    if not missing:
        return True, False

    logger.info("Missing production models %s; running ML training & promotion pipeline.", missing)
    from scripts.train_all_models import run_training_pipeline

    run_training_pipeline(db_session=db, allow_bootstrap_fallback=True)
    return True, True


def execute_repository_onboarding_workflow(
    db: Session,
    repository_id: str,
    *,
    max_issues_to_analyze: int = 50,
) -> dict[str, Any]:
    """
    Execute the full planned MaintainerOS ML workflow on a connected/synced repository:
      1. Ensure all 4 ML models are trained and promoted to production.
      2. Index semantic embeddings for all ingested non-PR issues (Module D).
      3. Run classification, duplicate candidate retrieval, and SHAP-explained resolution risk (Modules C, D, E).
      4. Aggregate weekly repository health metrics and run Statistical MAD + Isolation Forest + VAE anomaly detection (Module F).
    """
    models_ready, trained_now = ensure_production_models_ready(db)

    issues = list(
        db.scalars(
            select(Issue)
            .where(Issue.repository_id == repository_id, Issue.is_pull_request.is_(False))
            .order_by(Issue.github_created_at.desc())
            .limit(max_issues_to_analyze)
        ).all()
    )

    embeddings_indexed = 0
    for issue in issues:
        ensure_issue_embedding(db, issue)
        embeddings_indexed += 1

    classifications_created = 0
    risk_explanations_created = 0
    duplicates_evaluated = 0
    for issue in issues:
        run_classification(db, issue_id=issue.id, persist=True)
        classifications_created += 1
        run_duplicate_retrieval(db, issue_id=issue.id, top_k=5, persist=True)
        duplicates_evaluated += 1
        run_resolution_risk(db, issue_id=issue.id, horizon_days=30, persist=True)
        risk_explanations_created += 1

    health_data = get_repository_health(db, repository_id, granularity="weekly", recompute=True)
    anomalies = get_or_detect_anomalies(db, repository_id, recompute=True)

    active_versions = {}
    for name in REQUIRED_MODELS:
        mv = get_production_model(db, name)
        active_versions[name] = mv.version if mv else None

    return {
        "models_ready": models_ready,
        "trained_models_during_onboarding": trained_now,
        "active_model_versions": active_versions,
        "issues_analyzed": len(issues),
        "embeddings_indexed": embeddings_indexed,
        "classifications_created": classifications_created,
        "duplicates_evaluated": duplicates_evaluated,
        "risk_explanations_created": risk_explanations_created,
        "health_periods_computed": len(health_data.get("timeseries", [])),
        "anomalies_detected": len(anomalies),
    }
