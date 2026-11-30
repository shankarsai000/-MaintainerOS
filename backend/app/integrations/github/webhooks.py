"""GitHub webhook signature verification, idempotent persistence, and event dispatch."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.security import compute_sha256_bytes, verify_github_webhook_signature
from app.db.models.entities import GitHubWebhookEvent, Repository
from app.db.repositories.issue_store import (
    upsert_issue_comment_from_payload,
    upsert_issue_from_payload,
)

logger = get_logger(__name__)

SUPPORTED_WEBHOOK_EVENTS = {"issues", "issue_comment", "pull_request", "ping"}


def record_webhook_delivery(
    db: Session,
    *,
    delivery_id: str,
    event_type: str,
    raw_body: bytes,
    payload: dict[str, Any],
    signature_header: str | None,
    webhook_secret: str,
) -> tuple[GitHubWebhookEvent, bool]:
    """
    Validate HMAC signature and persist webhook delivery idempotently.
    Returns (event_record, is_duplicate).
    """
    sig_valid = verify_github_webhook_signature(raw_body, signature_header, webhook_secret)
    existing = db.scalar(
        select(GitHubWebhookEvent).where(GitHubWebhookEvent.delivery_id == delivery_id)
    )
    if existing is not None:
        return existing, True

    repo_full_name = None
    if isinstance(payload.get("repository"), dict):
        repo_full_name = payload["repository"].get("full_name")

    event = GitHubWebhookEvent(
        delivery_id=delivery_id,
        event_type=event_type,
        action=payload.get("action"),
        repository_full_name=repo_full_name,
        signature_valid=sig_valid,
        processing_status="received" if sig_valid else "rejected_invalid_signature",
        payload_hash=compute_sha256_bytes(raw_body),
        payload_json=payload,
    )
    db.add(event)
    db.flush()
    return event, False


def process_webhook_event(db: Session, event_id: str) -> str:
    """Process a persisted GitHub webhook event asynchronously and update status."""
    event = db.get(GitHubWebhookEvent, event_id)
    if event is None:
        return "missing"
    if event.processing_status == "completed":
        return "already_completed"
    if not event.signature_valid:
        event.processing_status = "failed"
        event.error_message = "Rejected due to invalid webhook signature."
        event.processed_at = datetime.now(UTC)
        db.flush()
        return "rejected"

    event.processing_status = "processing"
    db.flush()

    try:
        payload = event.payload_json
        if event.event_type == "ping":
            event.processing_status = "completed"
            event.processed_at = datetime.now(UTC)
            db.flush()
            return "completed"

        if event.event_type not in SUPPORTED_WEBHOOK_EVENTS:
            event.processing_status = "ignored"
            event.processed_at = datetime.now(UTC)
            db.flush()
            return "ignored"

        repo_name = event.repository_full_name
        repo = (
            db.scalar(select(Repository).where(Repository.full_name == repo_name))
            if repo_name
            else None
        )
        if repo is None:
            event.processing_status = "ignored"
            event.error_message = f"Repository '{repo_name}' is not connected to MaintainerOS."
            event.processed_at = datetime.now(UTC)
            db.flush()
            return "ignored"

        action = str(event.action or "")
        if event.event_type == "issues" and isinstance(payload.get("issue"), dict):
            snap_type = "initial_webhook"
            if action == "edited":
                snap_type = "edit_event"
            elif action in {"closed", "reopened"}:
                snap_type = "state_change"
            upsert_issue_from_payload(
                db,
                repository_id=repo.id,
                payload=payload["issue"],
                snapshot_type=snap_type,
                source_event_id=event.delivery_id,
                is_historical_backfill=False,
            )
        elif event.event_type == "issue_comment" and isinstance(payload.get("issue"), dict):
            issue, _ = upsert_issue_from_payload(
                db,
                repository_id=repo.id,
                payload=payload["issue"],
                snapshot_type="initial_webhook",
                source_event_id=event.delivery_id,
                is_historical_backfill=False,
            )
            if isinstance(payload.get("comment"), dict):
                upsert_issue_comment_from_payload(
                    db,
                    issue_id=issue.id,
                    payload=payload["comment"],
                )
        elif event.event_type == "pull_request" and isinstance(payload.get("pull_request"), dict):
            pr_payload = dict(payload["pull_request"])
            pr_payload["pull_request"] = {"url": pr_payload.get("url")}
            upsert_issue_from_payload(
                db,
                repository_id=repo.id,
                payload=pr_payload,
                snapshot_type="state_change" if action in {"closed", "reopened"} else "initial_webhook",
                source_event_id=event.delivery_id,
                is_historical_backfill=False,
            )

        event.processing_status = "completed"
        event.processed_at = datetime.now(UTC)
        db.flush()
        return "completed"
    except Exception as exc:
        logger.exception("Failed processing webhook event %s", event_id, exc_info=exc)
        event.processing_status = "failed"
        event.error_message = str(exc)
        event.processed_at = datetime.now(UTC)
        db.flush()
        return "failed"
