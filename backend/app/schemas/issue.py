"""Issue, snapshot, and comment schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class IssueCommentResponse(BaseModel):
    id: str
    github_comment_id: int
    author_login: str
    author_association: str
    body: str
    github_created_at: datetime

    model_config = {"from_attributes": True}


class IssueSnapshotResponse(BaseModel):
    id: str
    snapshot_type: str
    title: str
    state: str
    labels_json: list[str]
    captured_at: datetime
    source_event_id: str | None = None

    model_config = {"from_attributes": True}


class IssueSummaryResponse(BaseModel):
    id: str
    repository_id: str
    github_issue_id: int
    issue_number: int
    title: str
    state: str
    author_login: str
    author_association: str
    labels_json: list[str]
    comments_count: int
    reopened_count: int
    is_historical_backfill: bool
    html_url: str | None = None
    github_created_at: datetime
    github_updated_at: datetime
    github_closed_at: datetime | None = None
    predicted_category: str | None = None
    classification_confidence: float | None = None
    needs_review: bool = False
    risk_probability: float | None = None
    risk_level: str | None = None

    model_config = {"from_attributes": True}


class IssueDetailResponse(IssueSummaryResponse):
    body: str
    snapshots: list[IssueSnapshotResponse] = Field(default_factory=list)
    comments: list[IssueCommentResponse] = Field(default_factory=list)
    provenance_note: str = (
        "Historical API snapshots may reflect labels or edits applied after initial creation; "
        "point-in-time feature extraction strictly restricts features to information available at prediction time."
    )


class IssueListResponse(BaseModel):
    items: list[IssueSummaryResponse]
    total: int
    page: int
    page_size: int
    filters_applied: dict[str, Any] = Field(default_factory=dict)
