"""Unit tests verifying zero target leakage in observation windows and point-in-time features."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.ml.data.leakage_guard import (
    assert_no_forbidden_features,
    compute_point_in_time_repo_history,
    compute_unresolved_horizon_label,
)
from app.ml.features.schema import RISK_FEATURE_NAMES


def test_canonical_risk_features_contain_no_forbidden_keys() -> None:
    assert_no_forbidden_features(RISK_FEATURE_NAMES)
    with pytest.raises(ValueError, match="Target leakage detected"):
        assert_no_forbidden_features(["title_length", "github_closed_at"])
    with pytest.raises(ValueError, match="Target leakage detected"):
        assert_no_forbidden_features(["comments_count"])


def test_observation_window_label_construction_and_reopened_handling() -> None:
    now = datetime(2026, 11, 15, tzinfo=UTC)

    # Closed in 10 days -> label 0
    lbl, reason = compute_unresolved_horizon_label(
        created_at=now - timedelta(days=45),
        closed_at=now - timedelta(days=35),
        state="closed",
        reference_now=now,
        horizon_days=30,
    )
    assert lbl == 0
    assert reason == "resolved_within_horizon"

    # Closed after 40 days -> label 1
    lbl2, _ = compute_unresolved_horizon_label(
        created_at=now - timedelta(days=60),
        closed_at=now - timedelta(days=20),
        state="closed",
        reference_now=now,
        horizon_days=30,
    )
    assert lbl2 == 1

    # Created 10 days ago and still open -> incomplete window (excluded)
    lbl3, reason3 = compute_unresolved_horizon_label(
        created_at=now - timedelta(days=10),
        closed_at=None,
        state="open",
        reference_now=now,
        horizon_days=30,
    )
    assert lbl3 is None
    assert reason3 == "incomplete_observation_window"

    # Reopened issue past 30 days -> label 1
    lbl4, reason4 = compute_unresolved_horizon_label(
        created_at=now - timedelta(days=50),
        closed_at=now - timedelta(days=40),
        state="open",
        reference_now=now,
        horizon_days=30,
    )
    assert lbl4 == 1
    assert reason4 == "reopened_unresolved_at_horizon"


def test_point_in_time_repo_history_excludes_future_issues() -> None:
    t0 = datetime(2026, 10, 15, tzinfo=UTC)
    issues = [
        # Closed before t0 -> counted in closed_last_30d and median resolution
        {
            "github_created_at": t0 - timedelta(days=10),
            "github_closed_at": t0 - timedelta(days=8),
        },
        # Opened before t0 and closed AFTER t0 -> MUST appear as open backlog at t0!
        {
            "github_created_at": t0 - timedelta(days=5),
            "github_closed_at": t0 + timedelta(days=2),
        },
        # Created AFTER t0 -> MUST be completely excluded
        {
            "github_created_at": t0 + timedelta(days=1),
            "github_closed_at": t0 + timedelta(days=3),
        },
    ]
    hist = compute_point_in_time_repo_history(t0, issues)
    assert hist["repo_open_backlog_at_t0"] == 1.0
    assert hist["repo_opened_last_30d"] == 2.0
    assert hist["repo_closed_last_30d"] == 1.0
    assert hist["repo_median_resolution_hours_at_t0"] == pytest.approx(48.0)
