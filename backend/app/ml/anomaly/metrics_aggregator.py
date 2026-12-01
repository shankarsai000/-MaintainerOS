"""Module F: Repository time-series health metrics aggregator (daily and weekly)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models.entities import Issue, Prediction, RepositoryHealthMetric
from app.ml.data.dataset_builder import map_issue_to_category


def _as_utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def _floor_period(dt: datetime, granularity: str) -> datetime:
    d = _as_utc(dt)
    if granularity == "daily":
        return d.replace(hour=0, minute=0, second=0, microsecond=0)
    # Weekly starts on Monday 00:00 UTC
    monday = d - timedelta(days=d.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


def _step_period(period_start: datetime, granularity: str) -> datetime:
    return period_start + (timedelta(days=1) if granularity == "daily" else timedelta(days=7))


def compute_and_persist_health_metrics(
    db: Session,
    repository_id: str,
    *,
    granularity: str = "weekly",
) -> list[RepositoryHealthMetric]:
    """Aggregate repository issues and PRs into persisted time-series health buckets."""
    settings = get_settings()
    label_mapping = settings.load_ml_config()["classification"]["label_mapping"]

    all_items = db.scalars(
        select(Issue)
        .where(Issue.repository_id == repository_id)
        .order_by(Issue.github_created_at.asc())
    ).all()

    if not all_items:
        return []

    # Map existing classification predictions to issues where available
    cls_preds = db.scalars(
        select(Prediction)
        .where(
            Prediction.repository_id == repository_id,
            Prediction.prediction_type == "classification",
        )
        .order_by(Prediction.created_at.desc())
    ).all()
    pred_cat_by_issue: dict[str, str] = {}
    for p in cls_preds:
        if p.issue_id and p.issue_id not in pred_cat_by_issue:
            pred_cat_by_issue[p.issue_id] = p.predicted_label

    min_dt = min(_as_utc(item.github_created_at) for item in all_items)
    max_dt = max(
        max(
            _as_utc(item.github_created_at),
            _as_utc(item.github_closed_at) if item.github_closed_at else _as_utc(item.github_created_at),
        )
        for item in all_items
    )

    existing_rows = db.scalars(
        select(RepositoryHealthMetric).where(
            RepositoryHealthMetric.repository_id == repository_id,
            RepositoryHealthMetric.granularity == granularity,
        )
    ).all()
    existing_by_period: dict[datetime, RepositoryHealthMetric] = {
        _as_utc(m.period_start): m for m in existing_rows
    }

    cur = _floor_period(min_dt, granularity)
    end_bound = _floor_period(max_dt, granularity)

    # Cap horizon to latest 52 periods to keep series crisp
    periods: list[datetime] = []
    while cur <= end_bound:
        periods.append(cur)
        cur = _step_period(cur, granularity)
    if len(periods) > 52:
        periods = periods[-52:]

    persisted: list[RepositoryHealthMetric] = []
    for p_start in periods:
        p_end = _step_period(p_start, granularity)

        opened_issues = 0
        closed_issues = 0
        reopened_issues = 0
        pr_opened = 0
        pr_merged = 0
        backlog_size = 0
        bug_count = 0
        resolution_hours: list[float] = []
        cat_dist: dict[str, int] = {}

        for item in all_items:
            c_at = item.github_created_at
            c_at = c_at if c_at.tzinfo else c_at.replace(tzinfo=UTC)
            cl_at = item.github_closed_at
            if cl_at is not None and cl_at.tzinfo is None:
                cl_at = cl_at.replace(tzinfo=UTC)

            if item.is_pull_request:
                if p_start <= c_at < p_end:
                    pr_opened += 1
                if cl_at is not None and p_start <= cl_at < p_end:
                    pr_merged += 1
                continue

            # Issue opened in window
            if p_start <= c_at < p_end:
                opened_issues += 1
                cat = pred_cat_by_issue.get(item.id) or map_issue_to_category(
                    list(item.labels_json or []), item.title, item.body or "", label_mapping
                ) or "Other"
                cat_dist[cat] = cat_dist.get(cat, 0) + 1
                if cat == "Bug":
                    bug_count += 1
                if item.reopened_count > 0:
                    reopened_issues += item.reopened_count

            # Issue closed in window
            if cl_at is not None and p_start <= cl_at < p_end:
                closed_issues += 1
                resolution_hours.append(max(0.0, (cl_at - c_at).total_seconds() / 3600.0))

            # Active backlog at end of window
            if c_at < p_end and (cl_at is None or cl_at >= p_end):
                backlog_size += 1

        median_res = round(float(np.median(resolution_hours)), 2) if resolution_hours else None

        existing = existing_by_period.get(_as_utc(p_start))
        if existing is None:
            existing = RepositoryHealthMetric(
                repository_id=repository_id,
                period_start=p_start,
                period_end=p_end,
                granularity=granularity,
            )
            db.add(existing)
            existing_by_period[_as_utc(p_start)] = existing

        existing.opened_issues_count = opened_issues
        existing.closed_issues_count = closed_issues
        existing.reopened_issues_count = reopened_issues
        existing.pr_opened_count = pr_opened
        existing.pr_merged_count = pr_merged
        existing.backlog_size = backlog_size
        existing.median_resolution_hours = median_res
        existing.bug_report_count = bug_count
        existing.category_distribution_json = cat_dist
        persisted.append(existing)

    db.flush()
    return persisted
