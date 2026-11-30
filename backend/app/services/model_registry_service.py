"""Model Registry service: trusted artifact loading, promotion gates, and rollback."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ModelUnavailableError, ResourceNotFoundError, ValidationDomainError
from app.db.models.entities import ModelVersion
from app.db.repositories.ml_store import get_production_model, promote_model_version
from app.db.repositories.repo_store import record_audit_log
from app.ml.tracking.artifact_verifier import load_verified_artifact

_MODEL_CACHE: dict[str, tuple[str, Any]] = {}


def invalidate_model_cache(model_name: str | None = None) -> None:
    if model_name is None:
        _MODEL_CACHE.clear()
    else:
        _MODEL_CACHE.pop(model_name, None)


def get_active_model_bundle(db: Session, model_name: str) -> tuple[ModelVersion, Any]:
    """Load the active production ModelVersion after verifying its SHA-256 digest."""
    mv = get_production_model(db, model_name)
    if mv is None:
        raise ModelUnavailableError(model_name)

    cached = _MODEL_CACHE.get(model_name)
    if cached is not None and cached[0] == mv.id:
        return mv, cached[1]

    bundle = load_verified_artifact(mv.artifact_path, mv.artifact_sha256, model_name)
    _MODEL_CACHE[model_name] = (mv.id, bundle)
    return mv, bundle


def check_promotion_gate(mv: ModelVersion) -> tuple[bool, str]:
    """Verify candidate model satisfies quality thresholds from config.yaml before promotion."""
    ml_cfg = get_settings().load_ml_config()
    metrics = mv.metrics_json or {}

    if mv.model_name == "issue_classifier":
        min_f1 = float(ml_cfg["classification"]["promotion_gate"]["min_macro_f1"])
        val_f1 = float(metrics.get("macro_f1") or 0.0)
        if val_f1 < min_f1:
            return False, f"macro_f1={val_f1:.4f} is below promotion gate {min_f1:.4f}."
    elif mv.model_name == "resolution_risk":
        min_pr = float(ml_cfg["resolution_risk"]["promotion_gate"]["min_pr_auc"])
        max_brier = float(ml_cfg["resolution_risk"]["promotion_gate"]["max_brier_score"])
        pr_auc = float(metrics.get("pr_auc") or 0.0)
        brier = float(metrics.get("brier_score") or 1.0)
        if pr_auc < min_pr:
            return False, f"pr_auc={pr_auc:.4f} is below promotion gate {min_pr:.4f}."
        if brier > max_brier:
            return False, f"brier_score={brier:.4f} exceeds max gate {max_brier:.4f}."

    return True, "All configured quality gates passed."


def promote_candidate_model(
    db: Session,
    model_version_id: str,
    *,
    actor_user_id: str | None = None,
    bypass_gate: bool = False,
) -> ModelVersion:
    mv = db.get(ModelVersion, model_version_id)
    if mv is None:
        raise ResourceNotFoundError("ModelVersion", model_version_id)

    if not bypass_gate:
        ok, reason = check_promotion_gate(mv)
        if not ok:
            raise ValidationDomainError(f"Promotion blocked: {reason}")

    # Verify artifact exists and matches SHA-256 before promoting
    load_verified_artifact(mv.artifact_path, mv.artifact_sha256, mv.model_name)

    promoted = promote_model_version(db, model_version_id)
    invalidate_model_cache(promoted.model_name)
    record_audit_log(
        db,
        action="model_promoted",
        resource_type="model_version",
        resource_id=promoted.id,
        actor_user_id=actor_user_id,
        details={"model_name": promoted.model_name, "version": promoted.version},
    )
    return promoted


def rollback_to_model_version(
    db: Session,
    model_version_id: str,
    *,
    actor_user_id: str | None = None,
) -> ModelVersion:
    mv = db.get(ModelVersion, model_version_id)
    if mv is None:
        raise ResourceNotFoundError("ModelVersion", model_version_id)

    # Verify target artifact integrity before rollback
    load_verified_artifact(mv.artifact_path, mv.artifact_sha256, mv.model_name)

    current_prods = db.scalars(
        select(ModelVersion).where(
            ModelVersion.model_name == mv.model_name,
            ModelVersion.stage == "production",
            ModelVersion.id != mv.id,
        )
    ).all()
    for p in current_prods:
        p.stage = "archived"

    mv.stage = "production"
    mv.promoted_at = datetime.now(UTC)
    db.flush()
    invalidate_model_cache(mv.model_name)
    record_audit_log(
        db,
        action="model_rollback",
        resource_type="model_version",
        resource_id=mv.id,
        actor_user_id=actor_user_id,
        details={"model_name": mv.model_name, "version": mv.version},
    )
    return mv
