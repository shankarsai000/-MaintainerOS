"""Normalized relational database entities for MaintainerOS."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, generate_uuid, utc_now
from app.db.types import EmbeddingVectorType


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    github_user_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    email: Mapped[str | None] = mapped_column(String(256), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    encrypted_access_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    role: Mapped[str] = mapped_column(String(32), default="maintainer", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    installations: Mapped[list[GitHubInstallation]] = relationship(back_populates="user")
    repositories: Mapped[list[Repository]] = relationship(back_populates="connected_by_user")


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    github_org_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    login: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    installations: Mapped[list[GitHubInstallation]] = relationship(back_populates="organization")


class GitHubInstallation(Base):
    __tablename__ = "github_installations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    github_installation_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    account_login: Mapped[str] = mapped_column(String(128), nullable=False)
    account_type: Mapped[str] = mapped_column(String(32), default="User", nullable=False)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    organization_id: Mapped[str | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    permissions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    user: Mapped[User | None] = relationship(back_populates="installations")
    organization: Mapped[Organization | None] = relationship(back_populates="installations")
    repositories: Mapped[list[Repository]] = relationship(back_populates="installation")


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    github_repo_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    owner: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    full_name: Mapped[str] = mapped_column(String(256), unique=True, nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_branch: Mapped[str] = mapped_column(String(128), default="main", nullable=False)
    language: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stars_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    open_issues_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_private: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    installation_id: Mapped[str | None] = mapped_column(
        ForeignKey("github_installations.id", ondelete="SET NULL"), nullable=True
    )
    connected_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_cursor_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    installation: Mapped[GitHubInstallation | None] = relationship(back_populates="repositories")
    connected_by_user: Mapped[User | None] = relationship(back_populates="repositories")
    sync_jobs: Mapped[list[RepositorySyncJob]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )
    issues: Mapped[list[Issue]] = relationship(back_populates="repository", cascade="all, delete-orphan")
    health_metrics: Mapped[list[RepositoryHealthMetric]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )
    anomalies: Mapped[list[Anomaly]] = relationship(back_populates="repository", cascade="all, delete-orphan")


class RepositorySyncJob(Base):
    __tablename__ = "repository_sync_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    repository_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_type: Mapped[str] = mapped_column(String(32), default="initial_backfill", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    issues_fetched: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    issues_created: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    issues_updated: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    repository: Mapped[Repository] = relationship(back_populates="sync_jobs")


class Issue(Base):
    __tablename__ = "issues"
    __table_args__ = (
        UniqueConstraint("repository_id", "issue_number", name="uq_repo_issue_number"),
        Index("ix_issues_repo_created", "repository_id", "github_created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    repository_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    github_issue_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    issue_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    state: Mapped[str] = mapped_column(String(16), default="open", nullable=False, index=True)
    author_login: Mapped[str] = mapped_column(String(128), default="unknown", nullable=False)
    author_association: Mapped[str] = mapped_column(String(32), default="NONE", nullable=False)
    labels_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    comments_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_pull_request: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reopened_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_historical_backfill: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    html_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    github_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    github_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    github_closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    repository: Mapped[Repository] = relationship(back_populates="issues")
    snapshots: Mapped[list[IssueSnapshot]] = relationship(
        back_populates="issue", cascade="all, delete-orphan"
    )
    comments: Mapped[list[IssueComment]] = relationship(
        back_populates="issue", cascade="all, delete-orphan"
    )
    embedding: Mapped[IssueEmbedding | None] = relationship(
        back_populates="issue", uselist=False, cascade="all, delete-orphan"
    )
    predictions: Mapped[list[Prediction]] = relationship(
        back_populates="issue", cascade="all, delete-orphan"
    )
    feedback_items: Mapped[list[UserFeedback]] = relationship(
        back_populates="issue", cascade="all, delete-orphan"
    )


class IssueSnapshot(Base):
    """Immutable point-in-time snapshot preserving initial/event payload to guard against leakage."""

    __tablename__ = "issue_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    issue_id: Mapped[str] = mapped_column(ForeignKey("issues.id", ondelete="CASCADE"), nullable=False, index=True)
    snapshot_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    labels_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    author_association: Mapped[str] = mapped_column(String(32), default="NONE", nullable=False)
    raw_payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    source_event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    issue: Mapped[Issue] = relationship(back_populates="snapshots")


class IssueComment(Base):
    __tablename__ = "issue_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    issue_id: Mapped[str] = mapped_column(ForeignKey("issues.id", ondelete="CASCADE"), nullable=False, index=True)
    github_comment_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    author_login: Mapped[str] = mapped_column(String(128), default="unknown", nullable=False)
    author_association: Mapped[str] = mapped_column(String(32), default="NONE", nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    github_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    github_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    issue: Mapped[Issue] = relationship(back_populates="comments")


class GitHubWebhookEvent(Base):
    __tablename__ = "github_webhook_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    delivery_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    repository_full_name: Mapped[str | None] = mapped_column(String(256), nullable=True, index=True)
    signature_valid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    processing_status: Mapped[str] = mapped_column(String(32), default="received", nullable=False, index=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MLExperiment(Base):
    __tablename__ = "ml_experiments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    mlflow_run_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    experiment_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_family: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(64), nullable=False)
    validation_strategy: Mapped[str] = mapped_column(String(64), nullable=False)
    random_seed: Mapped[int] = mapped_column(Integer, default=42, nullable=False)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    artifact_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    training_duration_sec: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    model_versions: Mapped[list[ModelVersion]] = relationship(back_populates="experiment")


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (UniqueConstraint("model_name", "version", name="uq_model_name_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    model_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    model_type: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), default="candidate", nullable=False, index=True)
    artifact_path: Mapped[str] = mapped_column(String(512), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    hyperparameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    feature_schema_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(64), nullable=False)
    experiment_id: Mapped[str | None] = mapped_column(
        ForeignKey("ml_experiments.id", ondelete="SET NULL"), nullable=True
    )
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    experiment: Mapped[MLExperiment | None] = relationship(back_populates="model_versions")
    predictions: Mapped[list[Prediction]] = relationship(back_populates="model_version")


class IssueEmbedding(Base):
    __tablename__ = "issue_embeddings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    issue_id: Mapped[str] = mapped_column(ForeignKey("issues.id", ondelete="CASCADE"), unique=True, nullable=False)
    repository_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True
    )
    embedding_dim: Mapped[int] = mapped_column(Integer, default=384, nullable=False)
    embedding_vector: Mapped[list[float]] = mapped_column(EmbeddingVectorType(384), nullable=False)
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    issue: Mapped[Issue] = relationship(back_populates="embedding")


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (Index("ix_predictions_issue_type", "issue_id", "prediction_type"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    issue_id: Mapped[str | None] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"), nullable=True, index=True
    )
    repository_id: Mapped[str | None] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=True, index=True
    )
    model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    prediction_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    predicted_label: Mapped[str] = mapped_column(String(64), nullable=False)
    predicted_probability: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    horizon_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    feature_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)

    issue: Mapped[Issue | None] = relationship(back_populates="predictions")
    model_version: Mapped[ModelVersion] = relationship(back_populates="predictions")
    explanation: Mapped[PredictionExplanation | None] = relationship(
        back_populates="prediction", uselist=False, cascade="all, delete-orphan"
    )
    feedback_items: Mapped[list[UserFeedback]] = relationship(
        back_populates="prediction", cascade="all, delete-orphan"
    )


class PredictionExplanation(Base):
    __tablename__ = "prediction_explanations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    prediction_id: Mapped[str] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    model_version_id: Mapped[str] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False
    )
    method: Mapped[str] = mapped_column(String(64), nullable=False)
    base_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    top_features_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    global_context_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    disclaimer: Mapped[str] = mapped_column(
        Text,
        default="Feature attributions reflect predictive association in historical data, not causal proof.",
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    prediction: Mapped[Prediction] = relationship(back_populates="explanation")


class RepositoryHealthMetric(Base):
    __tablename__ = "repository_health_metrics"
    __table_args__ = (
        UniqueConstraint("repository_id", "period_start", "granularity", name="uq_repo_health_period"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    repository_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    granularity: Mapped[str] = mapped_column(String(16), default="weekly", nullable=False)
    opened_issues_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    closed_issues_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reopened_issues_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pr_opened_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pr_merged_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    backlog_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    median_resolution_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    bug_report_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    category_distribution_json: Mapped[dict[str, int]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    repository: Mapped[Repository] = relationship(back_populates="health_metrics")
    anomalies: Mapped[list[Anomaly]] = relationship(back_populates="health_metric")


class Anomaly(Base):
    __tablename__ = "anomalies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    repository_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    health_metric_id: Mapped[str | None] = mapped_column(
        ForeignKey("repository_health_metrics.id", ondelete="SET NULL"), nullable=True
    )
    model_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    metric_name: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_value: Mapped[float] = mapped_column(Float, nullable=False)
    expected_min: Mapped[float] = mapped_column(Float, nullable=False)
    expected_max: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_median: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    diagnostic_context: Mapped[str] = mapped_column(Text, nullable=False)
    is_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    repository: Mapped[Repository] = relationship(back_populates="anomalies")
    health_metric: Mapped[RepositoryHealthMetric | None] = relationship(back_populates="anomalies")


class UserFeedback(Base):
    __tablename__ = "user_feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    prediction_id: Mapped[str | None] = mapped_column(
        ForeignKey("predictions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    issue_id: Mapped[str | None] = mapped_column(
        ForeignKey("issues.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    feedback_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    original_prediction: Mapped[str] = mapped_column(String(128), nullable=False)
    corrected_value: Mapped[str] = mapped_column(String(128), nullable=False)
    is_accurate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    prediction: Mapped[Prediction | None] = relationship(back_populates="feedback_items")
    issue: Mapped[Issue | None] = relationship(back_populates="feedback_items")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
