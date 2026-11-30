"""Repository and sync job data-access helpers."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.entities import AuditLog, Repository, RepositorySyncJob, User


def upsert_repository(
    db: Session,
    *,
    github_repo_id: int,
    owner: str,
    name: str,
    full_name: str,
    description: str | None = None,
    default_branch: str = "main",
    language: str | None = None,
    stars_count: int = 0,
    open_issues_count: int = 0,
    is_private: bool = False,
    connected_by_user_id: str | None = None,
) -> Repository:
    repo = db.scalar(select(Repository).where(Repository.github_repo_id == github_repo_id))
    if repo is None:
        repo = db.scalar(select(Repository).where(Repository.full_name == full_name))
    if repo is None:
        repo = Repository(
            github_repo_id=github_repo_id,
            owner=owner,
            name=name,
            full_name=full_name,
            description=description,
            default_branch=default_branch,
            language=language,
            stars_count=stars_count,
            open_issues_count=open_issues_count,
            is_private=is_private,
            connected_by_user_id=connected_by_user_id,
        )
        db.add(repo)
    else:
        repo.owner = owner
        repo.name = name
        repo.full_name = full_name
        repo.description = description
        repo.default_branch = default_branch
        repo.language = language
        repo.stars_count = stars_count
        repo.open_issues_count = open_issues_count
        repo.is_private = is_private
        if connected_by_user_id and not repo.connected_by_user_id:
            repo.connected_by_user_id = connected_by_user_id
    db.flush()
    return repo


def create_sync_job(db: Session, repository_id: str, job_type: str = "initial_backfill") -> RepositorySyncJob:
    job = RepositorySyncJob(
        repository_id=repository_id,
        job_type=job_type,
        status="pending",
    )
    db.add(job)
    db.flush()
    return job


def record_audit_log(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor_user_id: str | None = None,
    details: dict | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details_json=details or {},
        ip_address=ip_address,
    )
    db.add(entry)
    db.flush()
    return entry


def get_or_create_user(
    db: Session,
    *,
    github_user_id: int,
    username: str,
    email: str | None = None,
    avatar_url: str | None = None,
    encrypted_access_token: str | None = None,
) -> User:
    user = db.scalar(select(User).where(User.github_user_id == github_user_id))
    if user is None:
        user = User(
            github_user_id=github_user_id,
            username=username,
            email=email,
            avatar_url=avatar_url,
            encrypted_access_token=encrypted_access_token,
        )
        db.add(user)
    else:
        user.username = username
        if email is not None:
            user.email = email
        if avatar_url is not None:
            user.avatar_url = avatar_url
        if encrypted_access_token is not None:
            user.encrypted_access_token = encrypted_access_token
        user.updated_at = datetime.now(UTC)
    db.flush()
    return user


def count_repositories(db: Session) -> int:
    return int(db.scalar(select(func.count(Repository.id))) or 0)
