"""Issue listing and detail endpoints with latest ML prediction overlays."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.db.models.entities import Issue, IssueComment, IssueSnapshot, Prediction, Repository
from app.db.session import get_db
from app.schemas.issue import (
    IssueCommentResponse,
    IssueDetailResponse,
    IssueListResponse,
    IssueSnapshotResponse,
    IssueSummaryResponse,
)

router = APIRouter(tags=["Issues"])


def _latest_predictions_for_issues(
    db: Session, issue_ids: list[str]
) -> dict[str, dict[str, Prediction]]:
    if not issue_ids:
        return {}
    preds = db.scalars(
        select(Prediction)
        .where(
            Prediction.issue_id.in_(issue_ids),
            Prediction.prediction_type.in_(["classification", "resolution_risk"]),
        )
        .order_by(Prediction.created_at.desc())
    ).all()
    mapped: dict[str, dict[str, Prediction]] = {}
    for p in preds:
        if not p.issue_id:
            continue
        bucket = mapped.setdefault(p.issue_id, {})
        if p.prediction_type not in bucket:
            bucket[p.prediction_type] = p
    return mapped


def _to_issue_summary(issue: Issue, pred_map: dict[str, Prediction]) -> IssueSummaryResponse:
    cls_p = pred_map.get("classification")
    risk_p = pred_map.get("resolution_risk")
    return IssueSummaryResponse(
        id=issue.id,
        repository_id=issue.repository_id,
        github_issue_id=issue.github_issue_id,
        issue_number=issue.issue_number,
        title=issue.title,
        state=issue.state,
        author_login=issue.author_login,
        author_association=issue.author_association,
        labels_json=list(issue.labels_json or []),
        comments_count=issue.comments_count,
        reopened_count=issue.reopened_count,
        is_historical_backfill=issue.is_historical_backfill,
        html_url=issue.html_url,
        github_created_at=issue.github_created_at,
        github_updated_at=issue.github_updated_at,
        github_closed_at=issue.github_closed_at,
        predicted_category=cls_p.predicted_label if cls_p else None,
        classification_confidence=cls_p.confidence_score if cls_p else None,
        needs_review=cls_p.needs_review if cls_p else False,
        risk_probability=risk_p.predicted_probability if risk_p else None,
        risk_level=risk_p.predicted_label if risk_p else None,
    )


@router.get("/repositories/{repository_id}/issues", response_model=IssueListResponse)
def list_repository_issues(
    repository_id: str,
    state: str | None = Query(default=None, pattern="^(open|closed)$"),
    category: str | None = Query(default=None),
    risk_level: str | None = Query(default=None, pattern="^(low|medium|high)$"),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> IssueListResponse:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise ResourceNotFoundError("Repository", repository_id)

    stmt = select(Issue).where(
        Issue.repository_id == repository_id,
        Issue.is_pull_request.is_(False),
    )
    if state:
        stmt = stmt.where(Issue.state == state)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(Issue.title.ilike(pattern) | Issue.body.ilike(pattern))

    all_matching = db.scalars(stmt.order_by(Issue.github_created_at.desc())).all()
    pred_lookup = _latest_predictions_for_issues(db, [i.id for i in all_matching])

    summaries = [_to_issue_summary(i, pred_lookup.get(i.id, {})) for i in all_matching]
    if category:
        summaries = [s for s in summaries if s.predicted_category == category]
    if risk_level:
        summaries = [s for s in summaries if s.risk_level == risk_level]

    total = len(summaries)
    start = (page - 1) * page_size
    paginated = summaries[start : start + page_size]

    return IssueListResponse(
        items=paginated,
        total=total,
        page=page,
        page_size=page_size,
        filters_applied={
            "state": state,
            "category": category,
            "risk_level": risk_level,
            "search": search,
        },
    )


@router.get("/issues/{issue_id}", response_model=IssueDetailResponse)
def get_issue_detail(
    issue_id: str,
    db: Session = Depends(get_db),
) -> IssueDetailResponse:
    issue = db.get(Issue, issue_id)
    if issue is None:
        raise ResourceNotFoundError("Issue", issue_id)

    pred_lookup = _latest_predictions_for_issues(db, [issue.id])
    summary = _to_issue_summary(issue, pred_lookup.get(issue.id, {}))
    snapshots = db.scalars(
        select(IssueSnapshot)
        .where(IssueSnapshot.issue_id == issue.id)
        .order_by(IssueSnapshot.captured_at.asc())
    ).all()
    comments = db.scalars(
        select(IssueComment)
        .where(IssueComment.issue_id == issue.id)
        .order_by(IssueComment.github_created_at.asc())
    ).all()

    return IssueDetailResponse(
        **summary.model_dump(),
        body=issue.body or "",
        snapshots=[IssueSnapshotResponse.model_validate(s) for s in snapshots],
        comments=[IssueCommentResponse.model_validate(c) for c in comments],
    )
