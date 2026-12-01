"""Repository synchronization service for initial backfill and incremental GitHub updates."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models.entities import Issue, Repository, RepositorySyncJob
from app.db.repositories.issue_store import (
    parse_github_datetime,
    upsert_issue_comment_from_payload,
    upsert_issue_from_payload,
)
from app.db.repositories.repo_store import create_sync_job, upsert_repository
from app.integrations.github.client import GitHubClient

logger = get_logger(__name__)


def connect_repository_from_github(
    db: Session,
    *,
    owner: str,
    name: str,
    github_client: GitHubClient,
    user_id: str | None = None,
) -> Repository:
    """Fetch authoritative metadata from GitHub REST API and persist the Repository record."""
    repo_data = github_client.get_repository(owner, name)
    repo = upsert_repository(
        db,
        github_repo_id=int(repo_data["id"]),
        owner=str(repo_data["owner"]["login"]),
        name=str(repo_data["name"]),
        full_name=str(repo_data["full_name"]),
        description=repo_data.get("description"),
        default_branch=str(repo_data.get("default_branch") or "main"),
        language=repo_data.get("language"),
        stars_count=int(repo_data.get("stargazers_count") or 0),
        open_issues_count=int(repo_data.get("open_issues_count") or 0),
        is_private=bool(repo_data.get("private", False)),
        connected_by_user_id=user_id,
    )
    return repo


def run_repository_sync(
    db: Session,
    *,
    repository_id: str,
    github_client: GitHubClient,
    max_issues: int = 100,
    sync_comments: bool = False,
    full_resync: bool = False,
    job_id: str | None = None,
) -> RepositorySyncJob:
    """Execute historical or incremental repository synchronization and persist snapshots."""
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise ValueError(f"Repository {repository_id} not found")

    existing_issue_count = int(
        db.scalar(
            select(func.count(Issue.id)).where(
                Issue.repository_id == repo.id, Issue.is_pull_request.is_(False)
            )
        )
        or 0
    )
    effective_since = None if (full_resync or existing_issue_count == 0) else repo.sync_cursor_since

    job = db.get(RepositorySyncJob, job_id) if job_id else None
    if job is None:
        job_type = "incremental_sync" if effective_since else "initial_backfill"
        job = create_sync_job(db, repository_id=repo.id, job_type=job_type)

    job.status = "running"
    job.started_at = datetime.now(UTC)
    db.flush()

    try:
        # Refresh repository metadata
        repo_meta = github_client.get_repository(repo.owner, repo.name)
        repo.stars_count = int(repo_meta.get("stargazers_count") or repo.stars_count)
        repo.open_issues_count = int(repo_meta.get("open_issues_count") or repo.open_issues_count)
        repo.description = repo_meta.get("description") or repo.description
        repo.language = repo_meta.get("language") or repo.language

        issues_payloads = github_client.list_issues(
            repo.owner,
            repo.name,
            state="all",
            since=effective_since,
            max_items=max_issues,
            include_pull_requests=False,
        )

        # Also ingest recent PRs for repository health analytics (pr_opened / pr_merged)
        pr_payloads = github_client.list_pull_requests(
            repo.owner,
            repo.name,
            state="all",
            max_items=min(50, max_issues),
        )

        created_count = 0
        updated_count = 0
        for item in issues_payloads:
            issue, created = upsert_issue_from_payload(
                db,
                repository_id=repo.id,
                payload=item,
                snapshot_type="historical_backfill",
                is_historical_backfill=True,
            )
            if created:
                created_count += 1
            else:
                updated_count += 1

            if sync_comments and int(item.get("comments") or 0) > 0:
                comments = github_client.list_issue_comments(
                    repo.owner, repo.name, int(item["number"]), max_items=10
                )
                for c in comments:
                    upsert_issue_comment_from_payload(db, issue_id=issue.id, payload=c)

        for pr_item in pr_payloads:
            pr_normalized = dict(pr_item)
            pr_normalized["pull_request"] = {"url": pr_item.get("url")}
            upsert_issue_from_payload(
                db,
                repository_id=repo.id,
                payload=pr_normalized,
                snapshot_type="historical_backfill",
                is_historical_backfill=True,
            )

        now = datetime.now(UTC)
        repo.last_synced_at = now
        if issues_payloads:
            max_updated = max(
                (parse_github_datetime(item.get("updated_at")) or now) for item in issues_payloads
            )
            repo.sync_cursor_since = max_updated

        job.issues_fetched = len(issues_payloads)
        job.issues_created = created_count
        job.issues_updated = updated_count
        job.status = "completed"
        job.completed_at = now
        db.flush()
        return job
    except Exception as exc:
        logger.exception("Repository sync failed for %s", repo.full_name, exc_info=exc)
        job.status = "failed"
        job.error_message = str(exc)
        job.completed_at = datetime.now(UTC)
        db.flush()
        raise
