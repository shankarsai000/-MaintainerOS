"""Repository and synchronization schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RepositoryConnectRequest(BaseModel):
    repo_url: str | None = Field(
        default=None,
        max_length=512,
        description="GitHub repository URL (https://github.com/owner/repo) or owner/name shorthand.",
    )
    owner: str | None = Field(default=None, max_length=128)
    name: str | None = Field(default=None, max_length=128)
    verify_account_ownership: bool = False
    run_full_workflow: bool = True
    sync_immediately: bool = True
    max_issues: int = Field(default=100, ge=10, le=1000)


class RepositorySeedDemoRequest(BaseModel):
    repo_url: str = Field(..., min_length=3, max_length=512)
    verify_account_ownership: bool = True


class GitHubAccountRepoItem(BaseModel):
    github_repo_id: int
    owner_login: str
    name: str
    full_name: str
    html_url: str
    description: str | None = None
    private: bool = False
    open_issues_count: int = 0
    stargazers_count: int = 0
    permissions: dict[str, bool] = Field(default_factory=dict)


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
    ownership_verified: bool = False
    workflow_summary: dict[str, Any] | None = None
    seed_summary: dict[str, Any] | None = None


class RepositoryListResponse(BaseModel):
    items: list[RepositorySummaryResponse]
    total: int
    page: int
    page_size: int
