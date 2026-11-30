"""Leakage prevention guard for point-in-time resolution-risk modeling."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

# Explicitly forbidden feature names that encode future post-creation information
FORBIDDEN_FUTURE_FEATURE_KEYS = {
    "github_closed_at",
    "closed_at",
    "resolution_hours",
    "time_to_close",
    "comments_count",
    "future_comments_count",
    "final_state",
    "state",
    "reopened_count",
    "github_updated_at",
}


def assert_no_forbidden_features(feature_names: list[str]) -> None:
    leaked = [name for name in feature_names if name in FORBIDDEN_FUTURE_FEATURE_KEYS]
    if leaked:
        raise ValueError(
            f"Target leakage detected! Forbidden post-creation features present: {leaked}"
        )


def compute_unresolved_horizon_label(
    *,
    created_at: datetime,
    closed_at: datetime | None,
    state: str,
    reference_now: datetime,
    horizon_days: int = 30,
) -> tuple[int | None, str]:
    """
    Construct binary unresolved-risk target using a strict observation window.
    Returns (label, exclusion_reason):
      - label = 1 if issue remained open beyond created_at + horizon_days (or still open after horizon)
      - label = 0 if issue was closed within horizon_days
      - label = None if observation window is incomplete (created_at + horizon_days > reference_now and still open)
    Note on reopened issues:
      If an issue was reopened and is currently 'open' with closed_at cleared or past horizon,
      or if its latest closed_at > created_at + horizon_days, it is labeled 1 (unresolved within horizon).
    """
    c_at = created_at if created_at.tzinfo else created_at.replace(tzinfo=UTC)
    ref = reference_now if reference_now.tzinfo else reference_now.replace(tzinfo=UTC)
    horizon_end = c_at + timedelta(days=horizon_days)

    if closed_at is not None:
        cl_at = closed_at if closed_at.tzinfo else closed_at.replace(tzinfo=UTC)
        if cl_at <= horizon_end and state.lower() == "closed":
            return 0, "resolved_within_horizon"
        if cl_at > horizon_end:
            return 1, "resolved_after_horizon"
        # Reopened issue with stale closed_at timestamp
        if state.lower() == "open":
            if ref < horizon_end:
                return None, "incomplete_observation_window_reopened"
            return 1, "reopened_unresolved_at_horizon"

    # Never closed: require full observation window
    if ref < horizon_end:
        return None, "incomplete_observation_window"
    return 1, "still_open_past_horizon"


def compute_point_in_time_repo_history(
    target_created_at: datetime,
    prior_issues: list[dict[str, Any]],
) -> dict[str, float]:
    """
    Compute repository backlog and closure statistics strictly using issues created BEFORE target_created_at
    and closures that occurred BEFORE target_created_at.
    """
    t0 = target_created_at if target_created_at.tzinfo else target_created_at.replace(tzinfo=UTC)
    window_30d = t0 - timedelta(days=30)

    open_backlog_at_t0 = 0
    opened_last_30d = 0
    closed_last_30d = 0
    past_resolution_hours: list[float] = []

    for item in prior_issues:
        ic = item["github_created_at"]
        ic_dt = ic if ic.tzinfo else ic.replace(tzinfo=UTC)
        if ic_dt >= t0:
            continue  # Strictly exclude concurrent or future issues

        icl = item.get("github_closed_at")
        icl_dt = (icl if icl.tzinfo else icl.replace(tzinfo=UTC)) if icl is not None else None

        # Was this historical issue open at prediction timestamp t0?
        was_closed_before_t0 = icl_dt is not None and icl_dt < t0
        if not was_closed_before_t0:
            open_backlog_at_t0 += 1

        if ic_dt >= window_30d:
            opened_last_30d += 1

        if was_closed_before_t0 and icl_dt is not None:
            if icl_dt >= window_30d:
                closed_last_30d += 1
            hours = max(0.0, (icl_dt - ic_dt).total_seconds() / 3600.0)
            past_resolution_hours.append(hours)

    if past_resolution_hours:
        sorted_h = sorted(past_resolution_hours)
        mid = len(sorted_h) // 2
        median_res = (
            sorted_h[mid]
            if len(sorted_h) % 2 == 1
            else 0.5 * (sorted_h[mid - 1] + sorted_h[mid])
        )
    else:
        median_res = 72.0  # Cold-start prior when repository has zero prior closures

    closure_rate_30d = float(closed_last_30d) / float(max(1, opened_last_30d))
    return {
        "repo_open_backlog_at_t0": float(open_backlog_at_t0),
        "repo_opened_last_30d": float(opened_last_30d),
        "repo_closed_last_30d": float(closed_last_30d),
        "repo_closure_rate_30d": float(min(3.0, closure_rate_30d)),
        "repo_median_resolution_hours_at_t0": float(median_res),
    }
