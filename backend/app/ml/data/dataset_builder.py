"""Reproducible dataset versioning, category mapping, and point-in-time dataset construction."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models.entities import Issue, Repository
from app.ml.data.leakage_guard import compute_unresolved_horizon_label
from app.ml.data.preprocessor import build_model_text
from app.ml.data.quality import DataQualityReport, validate_issue_dataframe
from app.ml.features.schema import extract_risk_features


def map_issue_to_category(
    labels: list[str],
    title: str,
    body: str,
    label_mapping: dict[str, str],
) -> str | None:
    """
    Map GitHub issue labels (when present) to the canonical MaintainerOS taxonomy.
    Returns None if no ground-truth label mapping can be inferred for supervised training.
    """
    for lbl in labels:
        normalized = str(lbl).strip().lower()
        if normalized in label_mapping:
            return label_mapping[normalized]
        for key, target in label_mapping.items():
            if key in normalized:
                return target

    # Secondary weak-supervision fallback only from explicit title prefixes like "[Bug]" or "docs:"
    title_l = title.strip().lower()
    if title_l.startswith(("[bug]", "bug:", "fix:", "crash:")):
        return "Bug"
    if title_l.startswith(("[feature]", "feat:", "feature:", "enhancement:")):
        return "Feature Request"
    if title_l.startswith(("[docs]", "docs:", "doc:")):
        return "Documentation"
    if title_l.startswith(("[question]", "question:", "how to ", "why does ")):
        return "Question"
    if title_l.startswith(("[support]", "support:", "help:")):
        return "Support"
    return None


def compute_dataset_version(df: pd.DataFrame, prefix: str = "mos-ds") -> str:
    if df.empty:
        return f"{prefix}-empty"
    ids = sorted(str(x) for x in df["github_issue_id"].tolist())
    digest = hashlib.sha256(json.dumps(ids).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{len(ids)}-{digest}"


def load_issues_dataframe(db: Session) -> pd.DataFrame:
    """Load non-PR issues joined with repository metadata from the database."""
    rows = db.execute(
        select(Issue, Repository.full_name)
        .join(Repository, Issue.repository_id == Repository.id)
        .where(Issue.is_pull_request.is_(False))
        .order_by(Issue.github_created_at.asc())
    ).all()

    records: list[dict[str, Any]] = []
    for issue, repo_full_name in rows:
        records.append(
            {
                "id": issue.id,
                "repository_id": issue.repository_id,
                "repository_full_name": repo_full_name,
                "github_issue_id": issue.github_issue_id,
                "issue_number": issue.issue_number,
                "title": issue.title,
                "body": issue.body or "",
                "state": issue.state,
                "author_login": issue.author_login,
                "author_association": issue.author_association,
                "labels": list(issue.labels_json or []),
                "comments_count": issue.comments_count,
                "reopened_count": issue.reopened_count,
                "github_created_at": (
                    issue.github_created_at
                    if issue.github_created_at.tzinfo
                    else issue.github_created_at.replace(tzinfo=UTC)
                ),
                "github_updated_at": (
                    issue.github_updated_at
                    if issue.github_updated_at.tzinfo
                    else issue.github_updated_at.replace(tzinfo=UTC)
                ),
                "github_closed_at": (
                    None
                    if issue.github_closed_at is None
                    else (
                        issue.github_closed_at
                        if issue.github_closed_at.tzinfo
                        else issue.github_closed_at.replace(tzinfo=UTC)
                    )
                ),
            }
        )
    return pd.DataFrame(records)


def build_classification_dataset(db: Session) -> tuple[pd.DataFrame, DataQualityReport, str]:
    settings = get_settings()
    ml_cfg = settings.load_ml_config()
    label_mapping = ml_cfg["classification"]["label_mapping"]
    prefix = ml_cfg.get("dataset_version_prefix", "mos-ds")

    df = load_issues_dataframe(db)
    quality = validate_issue_dataframe(df)
    if df.empty:
        return df, quality, f"{prefix}-empty"

    df = df.drop_duplicates(subset=["github_issue_id"]).copy()
    # IMPORTANT: Strip labels from input text during supervised training so classifier learns from title+body,
    # not trivial label leakage!
    df["model_text"] = df.apply(lambda r: build_model_text(r["title"], r["body"], labels=None), axis=1)
    df["target_category"] = df.apply(
        lambda r: map_issue_to_category(r["labels"], r["title"], r["body"], label_mapping),
        axis=1,
    )
    labeled = df[df["target_category"].notna()].copy()
    version = compute_dataset_version(labeled, prefix=f"{prefix}-cls")
    return labeled, quality, version


def build_resolution_risk_dataset(
    db: Session,
    *,
    horizon_days: int = 30,
    reference_now: datetime | None = None,
) -> tuple[pd.DataFrame, DataQualityReport, str]:
    settings = get_settings()
    ml_cfg = settings.load_ml_config()
    label_mapping = ml_cfg["classification"]["label_mapping"]
    prefix = ml_cfg.get("dataset_version_prefix", "mos-ds")
    ref = reference_now or datetime.now(UTC)

    df = load_issues_dataframe(db)
    quality = validate_issue_dataframe(df)
    if df.empty:
        return df, quality, f"{prefix}-risk-empty"

    df = df.drop_duplicates(subset=["github_issue_id"]).sort_values("github_created_at").copy()

    # Group issues by repository for point-in-time historical backlog calculation
    by_repo: dict[str, list[dict[str, Any]]] = {}
    for _, row in df.iterrows():
        by_repo.setdefault(row["repository_id"], []).append(row.to_dict())

    feature_rows: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        target, reason = compute_unresolved_horizon_label(
            created_at=row["github_created_at"],
            closed_at=row["github_closed_at"],
            state=row["state"],
            reference_now=ref,
            horizon_days=horizon_days,
        )
        if target is None:
            continue  # Exclude incomplete observation windows

        cat = map_issue_to_category(row["labels"], row["title"], row["body"], label_mapping) or "Other"
        feats: dict[str, Any] = dict(
            extract_risk_features(
                title=row["title"],
                body=row["body"],
                labels=row["labels"],
                author_association=row["author_association"],
                created_at=row["github_created_at"],
                predicted_category=cat,
                prior_repo_issues=by_repo.get(row["repository_id"], []),
            )
        )
        feats["target_unresolved"] = int(target)
        feats["label_reason"] = reason
        feats["github_issue_id"] = int(row["github_issue_id"])
        feats["repository_id"] = row["repository_id"]
        feats["repository_full_name"] = row["repository_full_name"]
        feats["github_created_at"] = row["github_created_at"]
        feature_rows.append(feats)

    risk_df = pd.DataFrame(feature_rows)
    version = compute_dataset_version(risk_df, prefix=f"{prefix}-risk") if not risk_df.empty else f"{prefix}-risk-empty"
    return risk_df, quality, version
