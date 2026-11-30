"""Centralized feature schemas and leak-free feature extraction for ML models."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.ml.data.leakage_guard import (
    assert_no_forbidden_features,
    compute_point_in_time_repo_history,
)
from app.ml.data.preprocessor import extract_text_signals

AUTHOR_ASSOC_RANK = {
    "OWNER": 4.0,
    "MEMBER": 3.5,
    "COLLABORATOR": 3.0,
    "CONTRIBUTOR": 2.0,
    "FIRST_TIME_CONTRIBUTOR": 1.0,
    "FIRST_TIMER": 0.5,
    "NONE": 0.0,
}

CATEGORY_TO_INDEX = {
    "Bug": 0,
    "Feature Request": 1,
    "Documentation": 2,
    "Question": 3,
    "Support": 4,
    "Other": 5,
}

# Canonical ordered feature list for the Resolution Risk model.
# Every feature is strictly observable at issue creation / prediction timestamp t0.
RISK_FEATURE_NAMES: list[str] = [
    "title_length",
    "title_word_count",
    "body_length",
    "body_word_count",
    "code_block_count",
    "inline_code_count",
    "url_count",
    "has_traceback",
    "has_checklist",
    "question_mark_count",
    "initial_label_count",
    "has_bug_keyword",
    "has_feature_keyword",
    "author_association_score",
    "created_hour_utc",
    "created_day_of_week",
    "is_weekend",
    "predicted_category_idx",
    "repo_open_backlog_at_t0",
    "repo_opened_last_30d",
    "repo_closed_last_30d",
    "repo_closure_rate_30d",
    "repo_median_resolution_hours_at_t0",
]

FEATURE_DISPLAY_NAMES: dict[str, str] = {
    "title_length": "Title character length",
    "title_word_count": "Title word count",
    "body_length": "Description character length",
    "body_word_count": "Description word count",
    "code_block_count": "Code snippets included",
    "inline_code_count": "Inline code references",
    "url_count": "External/reference links",
    "has_traceback": "Contains error/traceback signal",
    "has_checklist": "Contains reproduction/task checklist",
    "question_mark_count": "Question mark count",
    "initial_label_count": "Initial label count",
    "has_bug_keyword": "Bug/crash terminology signal",
    "has_feature_keyword": "Feature/enhancement terminology signal",
    "author_association_score": "Author repository association level",
    "created_hour_utc": "Submission hour (UTC)",
    "created_day_of_week": "Submission day of week",
    "is_weekend": "Submitted on weekend",
    "predicted_category_idx": "Predicted issue category index",
    "repo_open_backlog_at_t0": "Repository open backlog at prediction time",
    "repo_opened_last_30d": "Repository issues opened (prior 30d)",
    "repo_closed_last_30d": "Repository issues closed (prior 30d)",
    "repo_closure_rate_30d": "Repository 30-day closure ratio",
    "repo_median_resolution_hours_at_t0": "Repository historical median resolution (hrs)",
}

assert_no_forbidden_features(RISK_FEATURE_NAMES)


def extract_risk_features(
    *,
    title: str,
    body: str,
    labels: list[str],
    author_association: str,
    created_at: datetime,
    predicted_category: str = "Other",
    prior_repo_issues: list[dict[str, Any]] | None = None,
) -> dict[str, float]:
    """Extract ordered leak-free numerical features for resolution-risk prediction."""
    dt = created_at if created_at.tzinfo else created_at.replace(tzinfo=UTC)
    text_sig = extract_text_signals(title, body)
    combined_lower = f"{title} {body} {' '.join(labels)}".lower()

    has_bug_kw = 1.0 if any(k in combined_lower for k in ("bug", "error", "fail", "crash", "fix", "broken")) else 0.0
    has_feat_kw = 1.0 if any(k in combined_lower for k in ("feature", "support", "enhancement", "add ", "request")) else 0.0

    repo_hist = compute_point_in_time_repo_history(dt, prior_repo_issues or [])
    assoc_score = AUTHOR_ASSOC_RANK.get(str(author_association or "NONE").upper(), 0.0)
    cat_idx = float(CATEGORY_TO_INDEX.get(predicted_category, 5))

    features: dict[str, float] = {
        "title_length": float(text_sig["title_length"]),
        "title_word_count": float(text_sig["title_word_count"]),
        "body_length": float(text_sig["body_length"]),
        "body_word_count": float(text_sig["body_word_count"]),
        "code_block_count": float(text_sig["code_block_count"]),
        "inline_code_count": float(text_sig["inline_code_count"]),
        "url_count": float(text_sig["url_count"]),
        "has_traceback": float(text_sig["has_traceback"]),
        "has_checklist": float(text_sig["has_checklist"]),
        "question_mark_count": float(text_sig["question_mark_count"]),
        "initial_label_count": float(len(labels)),
        "has_bug_keyword": has_bug_kw,
        "has_feature_keyword": has_feat_kw,
        "author_association_score": float(assoc_score),
        "created_hour_utc": float(dt.hour),
        "created_day_of_week": float(dt.weekday()),
        "is_weekend": 1.0 if dt.weekday() >= 5 else 0.0,
        "predicted_category_idx": cat_idx,
        **repo_hist,
    }
    return {name: float(features[name]) for name in RISK_FEATURE_NAMES}
