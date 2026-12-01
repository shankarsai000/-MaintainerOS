"""Repository connection, listing, detail, and sync endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_github_token_for_user, get_optional_current_user, require_current_user
from app.core.exceptions import AuthenticationError, AuthorizationError, ResourceNotFoundError
from app.db.models.entities import (
    Issue,
    Prediction,
    Repository,
    RepositoryHealthMetric,
    RepositorySyncJob,
    User,
)
from app.db.repositories.repo_store import create_sync_job, record_audit_log
from app.db.session import get_db
from app.integrations.github.client import GitHubClient, parse_github_repo_input
from app.schemas.repository import (
    GitHubAccountRepoItem,
    RepositoryConnectRequest,
    RepositoryDetailResponse,
    RepositoryListResponse,
    RepositorySeedDemoRequest,
    RepositorySummaryResponse,
    SyncJobResponse,
)
from app.services.demo_seeder_service import seed_repository_with_sample_issues
from app.services.sync_service import connect_repository_from_github, run_repository_sync
from app.services.workflow_service import execute_repository_onboarding_workflow
from app.workers.queue import submit_background_task
from app.workers.tasks import sync_repository_task

router = APIRouter(prefix="/repositories", tags=["Repositories"])


def _build_repo_summary(db: Session, repo: Repository) -> RepositorySummaryResponse:
    total_ingested = int(
        db.scalar(
            select(func.count(Issue.id)).where(
                Issue.repository_id == repo.id, Issue.is_pull_request.is_(False)
            )
        )
        or 0
    )
    open_ingested = int(
        db.scalar(
            select(func.count(Issue.id)).where(
                Issue.repository_id == repo.id,
                Issue.is_pull_request.is_(False),
                Issue.state == "open",
            )
        )
        or 0
    )
    latest_job = db.scalar(
        select(RepositorySyncJob)
        .where(RepositorySyncJob.repository_id == repo.id)
        .order_by(RepositorySyncJob.created_at.desc())
    )
    return RepositorySummaryResponse(
        id=repo.id,
        github_repo_id=repo.github_repo_id,
        owner=repo.owner,
        name=repo.name,
        full_name=repo.full_name,
        description=repo.description,
        default_branch=repo.default_branch,
        language=repo.language,
        stars_count=repo.stars_count,
        open_issues_count=repo.open_issues_count,
        is_private=repo.is_private,
        last_synced_at=repo.last_synced_at,
        created_at=repo.created_at,
        total_ingested_issues=total_ingested,
        open_ingested_issues=open_ingested,
        latest_sync_status=latest_job.status if latest_job else None,
    )


@router.get("/github/my-repos", response_model=list[GitHubAccountRepoItem])
def list_my_github_repositories(
    max_items: int = Query(default=50, ge=1, le=100),
    user: User = Depends(require_current_user),
) -> list[GitHubAccountRepoItem]:
    """List repositories belonging to or accessible by the signed-in GitHub account."""
    token = get_github_token_for_user(user)
    if not token:
        raise AuthenticationError("Your GitHub session token is unavailable. Please sign in again.")
    gh = GitHubClient(access_token=token)
    raw_repos = gh.list_user_repositories(max_items=max_items)
    items: list[GitHubAccountRepoItem] = []
    for r in raw_repos:
        owner_login = str((r.get("owner") or {}).get("login") or "")
        perms = r.get("permissions") or {}
        items.append(
            GitHubAccountRepoItem(
                github_repo_id=int(r["id"]),
                owner_login=owner_login,
                name=str(r["name"]),
                full_name=str(r["full_name"]),
                html_url=str(r.get("html_url") or f"https://github.com/{r['full_name']}"),
                description=r.get("description"),
                private=bool(r.get("private", False)),
                open_issues_count=int(r.get("open_issues_count") or 0),
                stargazers_count=int(r.get("stargazers_count") or 0),
                permissions={str(k): bool(v) for k, v in perms.items()},
            )
        )
    return items


@router.get("", response_model=RepositoryListResponse)
def list_repositories(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> RepositoryListResponse:
    total = int(db.scalar(select(func.count(Repository.id))) or 0)
    repos = db.scalars(
        select(Repository)
        .order_by(Repository.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [_build_repo_summary(db, r) for r in repos]
    return RepositoryListResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("/connect", response_model=RepositoryDetailResponse)
def connect_repository(
    payload: RepositoryConnectRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_current_user),
) -> RepositoryDetailResponse:
    owner, name = parse_github_repo_input(payload.repo_url, payload.owner, payload.name)
    token = get_github_token_for_user(user)
    gh = GitHubClient(access_token=token)

    repo_meta = gh.get_repository(owner, name)
    repo_owner_login = str((repo_meta.get("owner") or {}).get("login") or owner)
    perms = repo_meta.get("permissions") or {}
    is_owner_or_member = False
    if user is not None:
        is_owner_or_member = (repo_owner_login.lower() == user.username.lower()) or bool(
            perms.get("admin") or perms.get("push") or perms.get("maintain")
        )

    if payload.verify_account_ownership:
        if user is None:
            raise AuthenticationError(
                "Please sign in with your GitHub account first to verify that the repository belongs to your account."
            )
        if not is_owner_or_member:
            raise AuthorizationError(
                f"Repository '{repo_owner_login}/{repo_meta.get('name', name)}' does not belong to the logged-in "
                f"GitHub account '@{user.username}'."
            )

    repo = connect_repository_from_github(
        db,
        owner=owner,
        name=name,
        github_client=gh,
        user_id=user.id if user else None,
    )
    record_audit_log(
        db,
        action="repository_connected",
        resource_type="repository",
        resource_id=repo.id,
        actor_user_id=user.id if user else None,
        details={
            "full_name": repo.full_name,
            "ownership_verified": is_owner_or_member,
            "run_full_workflow": payload.run_full_workflow,
        },
        ip_address=request.client.host if request.client else None,
    )
    if payload.sync_immediately:
        run_repository_sync(
            db,
            repository_id=repo.id,
            github_client=gh,
            max_issues=payload.max_issues,
            sync_comments=False,
        )

    workflow_summary: dict[str, Any] | None = None
    if payload.run_full_workflow:
        workflow_summary = execute_repository_onboarding_workflow(db, repo.id)

    db.commit()
    detail = get_repository_detail(repo.id, db=db)
    detail.ownership_verified = is_owner_or_member
    detail.workflow_summary = workflow_summary
    return detail


@router.post("/seed-demo-issues", response_model=RepositoryDetailResponse)
def seed_demo_issues(
    payload: RepositorySeedDemoRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_current_user),
) -> RepositoryDetailResponse:
    """
    Push 20 diverse sample issues (without pushing any code) into an owned demo repository,
    sync them, and execute the full MaintainerOS ML workflow.
    """
    owner, name = parse_github_repo_input(payload.repo_url)
    token = get_github_token_for_user(user)
    if not token:
        raise AuthenticationError("Your GitHub session token is unavailable. Please sign in again.")

    gh = GitHubClient(access_token=token)
    repo_meta = gh.get_repository(owner, name)
    repo_owner_login = str((repo_meta.get("owner") or {}).get("login") or owner)
    perms = repo_meta.get("permissions") or {}
    is_owner_or_member = (repo_owner_login.lower() == user.username.lower()) or bool(
        perms.get("admin") or perms.get("push") or perms.get("maintain")
    )
    if payload.verify_account_ownership and not is_owner_or_member:
        raise AuthorizationError(
            f"Repository '{repo_owner_login}/{repo_meta.get('name', name)}' does not belong to '@{user.username}'."
        )

    seed_res = seed_repository_with_sample_issues(
        db,
        owner=owner,
        name=name,
        github_client=gh,
        user_id=user.id,
    )
    record_audit_log(
        db,
        action="demo_issues_seeded",
        resource_type="repository",
        resource_id=seed_res["repository_id"],
        actor_user_id=user.id,
        details={
            "full_name": seed_res["full_name"],
            "issues_created_on_github": seed_res["issues_created_on_github"],
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    detail = get_repository_detail(seed_res["repository_id"], db=db)
    detail.ownership_verified = is_owner_or_member
    detail.workflow_summary = seed_res["workflow_summary"]
    detail.seed_summary = {
        "issues_created_on_github": seed_res["issues_created_on_github"],
        "skipped_existing": seed_res["skipped_existing"],
        "comments_added": seed_res["comments_added"],
        "closed_count": seed_res["closed_count"],
        "reopened_count": seed_res["reopened_count"],
    }
    return detail


def _utc_key(dt: datetime) -> datetime:
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


@router.get("/{repository_id}", response_model=RepositoryDetailResponse)
def get_repository_detail(
    repository_id: str,
    db: Session = Depends(get_db),
) -> RepositoryDetailResponse:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise ResourceNotFoundError("Repository", repository_id)

    summary = _build_repo_summary(db, repo)
    jobs = db.scalars(
        select(RepositorySyncJob)
        .where(RepositorySyncJob.repository_id == repo.id)
        .order_by(RepositorySyncJob.created_at.desc())
        .limit(10)
    ).all()

    cls_preds = db.scalars(
        select(Prediction).where(
            Prediction.repository_id == repo.id,
            Prediction.prediction_type == "classification",
        )
    ).all()
    cat_breakdown: dict[str, int] = {}
    seen_cls: set[str] = set()
    for p in sorted(cls_preds, key=lambda x: _utc_key(x.created_at), reverse=True):
        if p.issue_id and p.issue_id in seen_cls:
            continue
        if p.issue_id:
            seen_cls.add(p.issue_id)
        cat_breakdown[p.predicted_label] = cat_breakdown.get(p.predicted_label, 0) + 1

    risk_preds = db.scalars(
        select(Prediction).where(
            Prediction.repository_id == repo.id,
            Prediction.prediction_type == "resolution_risk",
        )
    ).all()
    high_risk_count = 0
    seen_risk: set[str] = set()
    for p in sorted(risk_preds, key=lambda x: _utc_key(x.created_at), reverse=True):
        if p.issue_id and p.issue_id in seen_risk:
            continue
        if p.issue_id:
            seen_risk.add(p.issue_id)
        if p.predicted_label == "high":
            high_risk_count += 1

    latest_health = db.scalar(
        select(RepositoryHealthMetric)
        .where(RepositoryHealthMetric.repository_id == repo.id)
        .order_by(RepositoryHealthMetric.period_start.desc())
    )
    latest_health_dict = (
        {
            "period_start": latest_health.period_start.isoformat(),
            "opened_issues_count": latest_health.opened_issues_count,
            "closed_issues_count": latest_health.closed_issues_count,
            "backlog_size": latest_health.backlog_size,
            "median_resolution_hours": latest_health.median_resolution_hours,
        }
        if latest_health
        else None
    )

    return RepositoryDetailResponse(
        **summary.model_dump(),
        recent_sync_jobs=[SyncJobResponse.model_validate(j) for j in jobs],
        category_breakdown=cat_breakdown,
        high_risk_count=high_risk_count,
        latest_health=latest_health_dict,
    )


@router.post("/{repository_id}/sync", response_model=SyncJobResponse)
def trigger_repository_sync(
    repository_id: str,
    max_issues: int = Query(default=100, ge=10, le=500),
    async_mode: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_current_user),
) -> SyncJobResponse:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise ResourceNotFoundError("Repository", repository_id)

    job_type = "incremental_sync" if repo.sync_cursor_since else "initial_backfill"
    job = create_sync_job(db, repository_id=repo.id, job_type=job_type)
    db.commit()

    if async_mode:
        submit_background_task(
            sync_repository_task,
            repository_id=repo.id,
            job_id=job.id,
            max_issues=max_issues,
            user_id=user.id if user else None,
        )
        db.refresh(job)
        return SyncJobResponse.model_validate(job)

    token = get_github_token_for_user(user)
    gh = GitHubClient(access_token=token)
    job = run_repository_sync(
        db,
        repository_id=repo.id,
        github_client=gh,
        max_issues=max_issues,
        job_id=job.id,
    )
    execute_repository_onboarding_workflow(db, repo.id)
    db.commit()
    return SyncJobResponse.model_validate(job)
