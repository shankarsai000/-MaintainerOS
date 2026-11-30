"""Background task definitions (executed via Celery or inline thread pool)."""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.db.models.entities import Repository, User
from app.db.session import session_scope
from app.integrations.github.client import GitHubClient
from app.integrations.github.webhooks import process_webhook_event
from app.services.sync_service import run_repository_sync

settings = get_settings()
celery_app = Celery(
    "maintaineros",
    broker=settings.celery_broker_url or "memory://",
    backend=settings.celery_result_backend or "cache+memory://",
)


@celery_app.task(name="app.workers.tasks.process_webhook_task")
def process_webhook_task(event_id: str) -> str:
    with session_scope() as db:
        return process_webhook_event(db, event_id)


@celery_app.task(name="app.workers.tasks.sync_repository_task")
def sync_repository_task(
    repository_id: str,
    job_id: str,
    max_issues: int = 100,
    user_id: str | None = None,
) -> dict:
    with session_scope() as db:
        token: str | None = None
        if user_id:
            user = db.get(User, user_id)
            if user and user.encrypted_access_token:
                token = decrypt_secret(user.encrypted_access_token)
        if not token:
            repo = db.get(Repository, repository_id)
            if repo and repo.connected_by_user and repo.connected_by_user.encrypted_access_token:
                token = decrypt_secret(repo.connected_by_user.encrypted_access_token)

        client = GitHubClient(access_token=token)
        job = run_repository_sync(
            db,
            repository_id=repository_id,
            github_client=client,
            max_issues=max_issues,
            sync_comments=False,
            job_id=job_id,
        )
        return {
            "job_id": job.id,
            "status": job.status,
            "issues_fetched": job.issues_fetched,
            "issues_created": job.issues_created,
        }
