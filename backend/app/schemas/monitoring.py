"""Repository health analytics, anomaly detection, feedback, and monitoring schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthMetricPoint(BaseModel):
    id: str
    period_start: datetime
    period_end: datetime
    granularity: str
    opened_issues_count: int
    closed_issues_count: int
    reopened_issues_count: int
    pr_opened_count: int
    pr_merged_count: int
    backlog_size: int
    median_resolution_hours: float | None = None
    bug_report_count: int
    category_distribution_json: dict[str, int]

    model_config = {"from_attributes": True}


class RepositoryHealthResponse(BaseModel):
    repository_id: str
    full_name: str
    granularity: str
    summary: dict[str, Any]
    timeseries: list[HealthMetricPoint]


class AnomalyRecordResponse(BaseModel):
    id: str
    repository_id: str
    detected_at: datetime
    metric_name: str
    observed_value: float
    expected_min: float
    expected_max: float
    baseline_median: float
    anomaly_score: float
    severity: str
    diagnostic_context: str
    model_version_id: str | None = None
    model_name: str | None = None
    is_acknowledged: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AnomalyListResponse(BaseModel):
    repository_id: str
    items: list[AnomalyRecordResponse]
    disclaimer: str = (
        "Anomaly alerts highlight statistical or latent deviations from historical baselines; they do not establish root cause."
    )


class FeedbackCreateRequest(BaseModel):
    prediction_id: str | None = None
    issue_id: str | None = None
    feedback_type: str = Field(
        ...,
        pattern="^(classification_correction|duplicate_confirmation|duplicate_rejection|risk_assessment_review|anomaly_review)$",
    )
    original_prediction: str = Field(..., min_length=1, max_length=128)
    corrected_value: str = Field(..., min_length=1, max_length=128)
    is_accurate: bool
    notes: str | None = Field(default=None, max_length=2000)


class FeedbackResponse(BaseModel):
    id: str
    prediction_id: str | None = None
    issue_id: str | None = None
    user_id: str | None = None
    feedback_type: str
    original_prediction: str
    corrected_value: str
    is_accurate: bool
    notes: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class FeedbackListResponse(BaseModel):
    items: list[FeedbackResponse]
    total: int
    agreement_rate: float | None = None


class ModelVersionResponse(BaseModel):
    id: str
    model_name: str
    model_type: str
    version: str
    stage: str
    artifact_sha256: str
    metrics_json: dict[str, Any]
    hyperparameters_json: dict[str, Any]
    dataset_version: str
    promoted_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ExperimentResponse(BaseModel):
    id: str
    mlflow_run_id: str
    experiment_name: str
    model_family: str
    dataset_version: str
    validation_strategy: str
    random_seed: int
    parameters_json: dict[str, Any]
    metrics_json: dict[str, Any]
    training_duration_sec: float
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class MonitoringModelsResponse(BaseModel):
    models: list[ModelVersionResponse]
    experiments: list[ExperimentResponse]


class MonitoringOverviewResponse(BaseModel):
    service_status: str
    total_requests: int
    error_rate: float
    p95_latency_ms: float
    queue_depth: int
    worker_failures: int
    total_predictions: int
    predictions_by_type: dict[str, int]
    average_confidence: float | None = None
    needs_review_rate: float | None = None
    feedback_count: int
    feedback_agreement_rate: float | None = None


class DriftMetricDetail(BaseModel):
    feature_or_target: str
    drift_category: str
    statistic_name: str
    statistic_value: float
    threshold: float
    is_drifted: bool
    interpretation: str


class MonitoringDriftResponse(BaseModel):
    reference_window: str
    current_window: str
    sample_sizes: dict[str, int]
    data_drift: list[DriftMetricDetail]
    prediction_drift: list[DriftMetricDetail]
    concept_drift_note: str
    realized_performance: dict[str, Any]
