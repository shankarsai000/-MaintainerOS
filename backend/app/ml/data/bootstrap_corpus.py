"""In-memory foundational OSS training corpus used only for cold-start model training when a user's repo has few historical issues."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd

from app.ml.data.leakage_guard import compute_unresolved_horizon_label
from app.ml.data.preprocessor import build_model_text
from app.ml.features.schema import extract_risk_features

_BOOTSTRAP_TEMPLATES: list[tuple[str, str, str, int]] = [
    (
        "Bug",
        "Crash when parsing malformed JSON payload in dependency resolver",
        "Traceback (most recent call last):\n```python\njson.loads(raw)\n```\nRaises KeyError on empty payload.",
        18,
    ),
    (
        "Bug",
        "Memory leak in async background task queue under heavy load",
        "Observed RSS growing continuously when webhook worker retries fail with timeout exception.",
        45,
    ),
    (
        "Feature Request",
        "Add support for OpenTelemetry trace context propagation",
        "- [ ] Extract traceparent header\n- [ ] Export span attributes\nWould love built-in OTel support.",
        55,
    ),
    (
        "Feature Request",
        "Allow configurable webhook retry backoff schedule in YAML",
        "Please add configurable max_retries and exponential delay settings for enterprise deployments.",
        42,
    ),
    (
        "Documentation",
        "Update PostgreSQL pgvector migration guide in README",
        "The docs page for Docker setup omits the pgvector extension step for custom Postgres instances.",
        6,
    ),
    (
        "Documentation",
        "Clarify OAuth least-privilege scopes in authentication guide",
        "Please document why public_repo and read:user are requested during login.",
        5,
    ),
    (
        "Question",
        "How to configure custom model promotion thresholds?",
        "Is there a way to override min_macro_f1 per environment without editing config.yaml?",
        4,
    ),
    (
        "Question",
        "Why does duplicate retrieval require minimum similarity score?",
        "Trying to understand how cosine similarity threshold filters candidate issues.",
        3,
    ),
    (
        "Support",
        "Help troubleshooting Alembic migration error on Windows Python 3.13",
        "Getting OperationalError when running alembic upgrade head in local virtualenv.",
        10,
    ),
    (
        "Support",
        "Assistance configuring reverse proxy headers for GitHub OAuth callback",
        "Need help setting X-Forwarded-Proto behind nginx so redirect_uri matches.",
        12,
    ),
    (
        "Other",
        "Bump ruff and mypy versions in CI workflow",
        "Routine maintenance update for static analysis tooling in GitHub Actions.",
        8,
    ),
    (
        "Other",
        "Consolidate repository health metric aggregation helpers",
        "Internal cleanup for daily and weekly bucket boundaries.",
        25,
    ),
]


def get_bootstrap_training_dataframes(
    reference_now: datetime | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
    """
    Build in-memory (classification_df, risk_df, health_rows) for cold-start model training.
    Does NOT insert synthetic issues into the user's database tables.
    """
    now = reference_now or datetime.now(UTC)
    cls_rows: list[dict[str, Any]] = []
    raw_issues: list[dict[str, Any]] = []

    for idx in range(72):
        cat, title_base, body_base, base_days = _BOOTSTRAP_TEMPLATES[idx % len(_BOOTSTRAP_TEMPLATES)]
        age_days = 160 - (idx * 2)
        created_at = now - timedelta(days=max(35, age_days), hours=(idx % 12))
        is_slow = (idx % 3 == 0) or (cat in {"Bug", "Feature Request"} and idx % 2 == 0)
        if is_slow:
            closed_at = None if idx % 6 == 0 else created_at + timedelta(days=36 + (idx % 18))
            state = "open" if closed_at is None else "closed"
        else:
            state = "closed"
            closed_at = created_at + timedelta(days=max(1, min(20, base_days // 2)))

        title = f"{title_base} (ref #{idx % 6})"
        body = f"{body_base}\n\nReference case #{idx}"
        assoc = "MEMBER" if idx % 5 == 0 else ("CONTRIBUTOR" if idx % 2 == 0 else "NONE")

        cls_rows.append(
            {
                "github_issue_id": 800000 + idx,
                "repository_id": "bootstrap-oss-reference",
                "repository_full_name": "bootstrap/reference-corpus",
                "title": title,
                "body": body,
                "model_text": build_model_text(title, body, labels=None),
                "target_category": cat,
                "labels": [],
                "author_association": assoc,
                "state": state,
                "github_created_at": created_at,
                "github_closed_at": closed_at,
            }
        )
        raw_issues.append(
            {
                "github_issue_id": 800000 + idx,
                "title": title,
                "body": body,
                "labels": [],
                "author_association": assoc,
                "state": state,
                "cat": cat,
                "github_created_at": created_at,
                "github_closed_at": closed_at,
            }
        )

    cls_df = pd.DataFrame(cls_rows)

    risk_rows: list[dict[str, Any]] = []
    for item in raw_issues:
        target, reason = compute_unresolved_horizon_label(
            created_at=item["github_created_at"],
            closed_at=item["github_closed_at"],
            state=item["state"],
            reference_now=now,
            horizon_days=30,
        )
        if target is None:
            continue
        feats: dict[str, Any] = dict(
            extract_risk_features(
                title=item["title"],
                body=item["body"],
                labels=[],
                author_association=item["author_association"],
                created_at=item["github_created_at"],
                predicted_category=item["cat"],
                prior_repo_issues=raw_issues,
            )
        )
        feats["target_unresolved"] = int(target)
        feats["label_reason"] = reason
        feats["github_issue_id"] = int(item["github_issue_id"])
        feats["repository_id"] = "bootstrap-oss-reference"
        feats["repository_full_name"] = "bootstrap/reference-corpus"
        feats["github_created_at"] = item["github_created_at"]
        risk_rows.append(feats)

    risk_df = pd.DataFrame(risk_rows)

    health_rows: list[dict[str, Any]] = []
    for w in range(16):
        health_rows.append(
            {
                "id": f"bootstrap-week-{w}",
                "period_start": now - timedelta(weeks=16 - w),
                "opened_issues_count": 4 + (w % 4),
                "closed_issues_count": 3 + (w % 3),
                "reopened_issues_count": 1 if w % 5 == 0 else 0,
                "backlog_size": 12 + w,
                "median_resolution_hours": 36.0 + (w % 5) * 8.0,
                "bug_report_count": 2 + (w % 2),
            }
        )

    return cls_df, risk_df, health_rows
