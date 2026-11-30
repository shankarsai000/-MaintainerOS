"""ML prediction, duplicate retrieval, and SHAP explanation schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ClassifyRequest(BaseModel):
    issue_id: str | None = None
    repository_id: str | None = None
    title: str | None = Field(default=None, max_length=512)
    body: str | None = Field(default="")
    labels: list[str] = Field(default_factory=list)


class ClassificationResponse(BaseModel):
    prediction_id: str | None = None
    issue_id: str | None = None
    predicted_category: str
    confidence: float
    needs_review: bool
    uncertainty_threshold: float
    class_probabilities: dict[str, float]
    model_version: str
    model_type: str
    latency_ms: float
    created_at: datetime


class DuplicateSearchRequest(BaseModel):
    issue_id: str | None = None
    repository_id: str | None = None
    title: str | None = Field(default=None, max_length=512)
    body: str | None = Field(default="")
    top_k: int = Field(default=5, ge=1, le=20)
    min_similarity: float = Field(default=0.15, ge=0.0, le=1.0)


class DuplicateCandidate(BaseModel):
    issue_id: str
    repository_id: str
    issue_number: int
    title: str
    state: str
    similarity_score: float
    html_url: str | None = None
    github_created_at: datetime
    labels: list[str] = Field(default_factory=list)


class DuplicateSearchResponse(BaseModel):
    prediction_id: str | None = None
    issue_id: str | None = None
    candidates: list[DuplicateCandidate]
    model_version: str
    latency_ms: float
    disclaimer: str = (
        "Candidate matches indicate semantic text similarity, not confirmed duplication. Human review is required."
    )
    created_at: datetime


class RiskPredictionRequest(BaseModel):
    issue_id: str | None = None
    repository_id: str | None = None
    title: str | None = Field(default=None, max_length=512)
    body: str | None = Field(default="")
    labels: list[str] = Field(default_factory=list)
    author_association: str = "NONE"
    horizon_days: int = Field(default=30, ge=7, le=90)


class ShapFeatureContribution(BaseModel):
    feature_name: str
    display_name: str
    feature_value: float | str
    shap_value: float
    direction: str


class RiskExplanationResponse(BaseModel):
    method: str
    base_value: float | None = None
    top_features: list[ShapFeatureContribution]
    global_top_features: list[dict[str, Any]] = Field(default_factory=list)
    disclaimer: str = (
        "Feature attributions reflect predictive association in historical data, not causal proof."
    )


class RiskPredictionResponse(BaseModel):
    prediction_id: str | None = None
    issue_id: str | None = None
    horizon_days: int
    unresolved_probability: float
    risk_level: str
    risk_threshold: float
    predicted_unresolved: bool
    model_version: str
    model_type: str
    explanation: RiskExplanationResponse
    latency_ms: float
    created_at: datetime


class IssueIntelligenceBundle(BaseModel):
    issue_id: str
    classification: ClassificationResponse
    duplicates: DuplicateSearchResponse
    resolution_risk: RiskPredictionResponse
