"""ML experiment, model version, and prediction persistence helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.entities import MLExperiment, ModelVersion, Prediction, PredictionExplanation


def get_production_model(db: Session, model_name: str) -> ModelVersion | None:
    return db.scalar(
        select(ModelVersion)
        .where(ModelVersion.model_name == model_name, ModelVersion.stage == "production")
        .order_by(ModelVersion.promoted_at.desc(), ModelVersion.created_at.desc())
    )


def register_experiment(
    db: Session,
    *,
    mlflow_run_id: str,
    experiment_name: str,
    model_family: str,
    dataset_version: str,
    validation_strategy: str,
    random_seed: int,
    parameters: dict[str, Any],
    metrics: dict[str, Any],
    artifact_uri: str | None,
    training_duration_sec: float,
) -> MLExperiment:
    existing = db.scalar(select(MLExperiment).where(MLExperiment.mlflow_run_id == mlflow_run_id))
    if existing is not None:
        return existing
    exp = MLExperiment(
        mlflow_run_id=mlflow_run_id,
        experiment_name=experiment_name,
        model_family=model_family,
        dataset_version=dataset_version,
        validation_strategy=validation_strategy,
        random_seed=random_seed,
        parameters_json=parameters,
        metrics_json=metrics,
        artifact_uri=artifact_uri,
        training_duration_sec=training_duration_sec,
        status="completed",
    )
    db.add(exp)
    db.flush()
    return exp


def register_model_version(
    db: Session,
    *,
    model_name: str,
    model_type: str,
    version: str,
    artifact_path: str,
    artifact_sha256: str,
    metrics: dict[str, Any],
    hyperparameters: dict[str, Any],
    feature_schema: dict[str, Any],
    dataset_version: str,
    experiment_id: str | None = None,
    stage: str = "candidate",
) -> ModelVersion:
    existing = db.scalar(
        select(ModelVersion).where(
            ModelVersion.model_name == model_name,
            ModelVersion.version == version,
        )
    )
    if existing is not None:
        return existing

    mv = ModelVersion(
        model_name=model_name,
        model_type=model_type,
        version=version,
        stage=stage,
        artifact_path=artifact_path,
        artifact_sha256=artifact_sha256,
        metrics_json=metrics,
        hyperparameters_json=hyperparameters,
        feature_schema_json=feature_schema,
        dataset_version=dataset_version,
        experiment_id=experiment_id,
        promoted_at=datetime.now(UTC) if stage == "production" else None,
    )
    db.add(mv)
    db.flush()
    return mv


def promote_model_version(db: Session, model_version_id: str) -> ModelVersion:
    target = db.get(ModelVersion, model_version_id)
    if target is None:
        raise ValueError(f"ModelVersion {model_version_id} not found")

    current_prod = db.scalars(
        select(ModelVersion).where(
            ModelVersion.model_name == target.model_name,
            ModelVersion.stage == "production",
            ModelVersion.id != target.id,
        )
    ).all()
    for prev in current_prod:
        prev.stage = "archived"

    target.stage = "production"
    target.promoted_at = datetime.now(UTC)
    db.flush()
    return target


def save_prediction_with_explanation(
    db: Session,
    *,
    issue_id: str | None,
    repository_id: str | None,
    model_version_id: str,
    prediction_type: str,
    predicted_label: str,
    predicted_probability: float | None,
    confidence_score: float,
    needs_review: bool,
    horizon_days: int | None,
    output_payload: dict[str, Any],
    feature_snapshot: dict[str, Any],
    latency_ms: float,
    explanation_data: dict[str, Any] | None = None,
) -> Prediction:
    pred = Prediction(
        issue_id=issue_id,
        repository_id=repository_id,
        model_version_id=model_version_id,
        prediction_type=prediction_type,
        predicted_label=predicted_label,
        predicted_probability=predicted_probability,
        confidence_score=confidence_score,
        needs_review=needs_review,
        horizon_days=horizon_days,
        output_payload_json=output_payload,
        feature_snapshot_json=feature_snapshot,
        latency_ms=latency_ms,
    )
    db.add(pred)
    db.flush()

    if explanation_data is not None:
        exp = PredictionExplanation(
            prediction_id=pred.id,
            model_version_id=model_version_id,
            method=str(explanation_data.get("method", "shap")),
            base_value=explanation_data.get("base_value"),
            top_features_json=explanation_data.get("top_features", []),
            global_context_json=explanation_data.get("global_context", {}),
        )
        db.add(exp)
        db.flush()

    return pred
