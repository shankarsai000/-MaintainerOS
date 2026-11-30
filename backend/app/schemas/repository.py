"""Repository and synchronization schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RepositoryConnectRequest(BaseModel):
    owner: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=128)
    sync_immediately: bool = True
    max_issues: int = Field(default=100, ge=10, le=1000)


class SyncJobResponse(BaseModel):
    id: str
    repository_id: str
    job_type: str
    status: str
    issues_fetched: int
    issues_created: int
    issues_updated: int
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class RepositorySummaryResponse(BaseModel):
    id: str
    github_repo_id: int
    owner: str
    name: str
    full_name: str
    description: str | None = None
    default_branch: str
    language: str | None = None
    stars_count: int
    open_issues_count: int
    is_private: bool
    last_synced_at: datetime | None = None
    created_at: datetime
    total_ingested_issues: int = 0
    open_ingested_issues: int = 0
    latest_sync_status: str | None = None

    model_config = {"from_attributes": True}


class RepositoryDetailResponse(RepositorySummaryResponse):
    recent_sync_jobs: list[SyncJobResponse] = Field(default_factory=list)
    category_breakdown: dict[str, int] = Field(default_factory=dict)
    high_risk_count: int = 0
    latest_health: dict[str, Any] | None = None


class RepositoryListResponse(BaseModel):
    items: list[RepositorySummaryResponse]
    total: int
    page: int
    page_size: int
