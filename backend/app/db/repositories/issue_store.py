"""Issue, snapshot, and comment persistence helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.entities import Issue, IssueComment, IssueSnapshot


def parse_github_datetime(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    cleaned = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def extract_label_names(raw_labels: list[Any] | None) -> list[str]:
    if not raw_labels:
        return []
    names: list[str] = []
    for item in raw_labels:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict) and item.get("name"):
            names.append(str(item["name"]))
    return names


def upsert_issue_from_payload(
    db: Session,
    *,
    repository_id: str,
    payload: dict[str, Any],
    snapshot_type: str = "historical_backfill",
    source_event_id: str | None = None,
    is_historical_backfill: bool = True,
) -> tuple[Issue, bool]:
    """Upsert an Issue and preserve an immutable IssueSnapshot when newly seen or mutated."""
    github_issue_id = int(payload["id"])
    issue_number = int(payload["number"])
    title = str(payload.get("title") or "")[:512]
    body = str(payload.get("body") or "")
    state = str(payload.get("state") or "open").lower()
    user_obj = payload.get("user") or {}
    author_login = str(user_obj.get("login") or payload.get("author_login") or "unknown")
    author_association = str(payload.get("author_association") or "NONE")
    labels = extract_label_names(payload.get("labels"))
    comments_count = int(payload.get("comments") or 0)
    is_pr = bool("pull_request" in payload or payload.get("is_pull_request", False))
    html_url = payload.get("html_url")
    gh_created = parse_github_datetime(payload.get("created_at")) or datetime.now(UTC)
    gh_updated = parse_github_datetime(payload.get("updated_at")) or gh_created
    gh_closed = parse_github_datetime(payload.get("closed_at"))

    issue = db.scalar(select(Issue).where(Issue.github_issue_id == github_issue_id))
    created = False
    if issue is None:
        issue = Issue(
            repository_id=repository_id,
            github_issue_id=github_issue_id,
            issue_number=issue_number,
            title=title,
            body=body,
            state=state,
            author_login=author_login,
            author_association=author_association,
            labels_json=labels,
            comments_count=comments_count,
            is_pull_request=is_pr,
            reopened_count=0,
            is_historical_backfill=is_historical_backfill,
            html_url=html_url,
            github_created_at=gh_created,
            github_updated_at=gh_updated,
            github_closed_at=gh_closed,
        )
        db.add(issue)
        db.flush()
        created = True

        # Always preserve the initial snapshot when first received
        snapshot = IssueSnapshot(
            issue_id=issue.id,
            snapshot_type=snapshot_type,
            title=title,
            body=body,
            state=state,
            labels_json=labels,
            author_association=author_association,
            raw_payload_json=payload,
            source_event_id=source_event_id,
        )
        db.add(snapshot)
    else:
        prev_state = issue.state
        issue.title = title
        issue.body = body
        issue.state = state
        issue.labels_json = labels
        issue.comments_count = max(issue.comments_count, comments_count)
        issue.html_url = html_url or issue.html_url
        issue.github_updated_at = gh_updated
        issue.github_closed_at = gh_closed
        if prev_state == "closed" and state == "open":
            issue.reopened_count += 1
        if snapshot_type in {"edit_event", "state_change"}:
            snapshot = IssueSnapshot(
                issue_id=issue.id,
                snapshot_type=snapshot_type,
                title=title,
                body=body,
                state=state,
                labels_json=labels,
                author_association=author_association,
                raw_payload_json=payload,
                source_event_id=source_event_id,
            )
            db.add(snapshot)

    db.flush()
    return issue, created


def upsert_issue_comment_from_payload(
    db: Session,
    *,
    issue_id: str,
    payload: dict[str, Any],
) -> IssueComment:
    gh_comment_id = int(payload["id"])
    comment = db.scalar(select(IssueComment).where(IssueComment.github_comment_id == gh_comment_id))
    user_obj = payload.get("user") or {}
    author_login = str(user_obj.get("login") or "unknown")
    author_association = str(payload.get("author_association") or "NONE")
    body = str(payload.get("body") or "")
    gh_created = parse_github_datetime(payload.get("created_at")) or datetime.now(UTC)
    gh_updated = parse_github_datetime(payload.get("updated_at")) or gh_created

    if comment is None:
        comment = IssueComment(
            issue_id=issue_id,
            github_comment_id=gh_comment_id,
            author_login=author_login,
            author_association=author_association,
            body=body,
            github_created_at=gh_created,
            github_updated_at=gh_updated,
        )
        db.add(comment)
    else:
        comment.body = body
        comment.github_updated_at = gh_updated
    db.flush()
    return comment
