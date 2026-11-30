"""Statistical drift evaluation separating Data Drift, Prediction Drift, Concept Drift, and Realized Performance."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np
from scipy.stats import ks_2samp
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models.entities import Issue, Prediction, UserFeedback
from app.ml.data.leakage_guard import compute_unresolved_horizon_label


def compute_psi(expected: np.ndarray, actual: np.ndarray, bins: int = 8) -> float:
    """Population Stability Index between reference and current continuous distributions."""
    if len(expected) < 5 or len(actual) < 5:
        return 0.0
    quantiles = np.linspace(0, 100, bins + 1)
    edges = np.unique(np.percentile(expected, quantiles))
    if len(edges) < 2:
        return 0.0
    exp_counts, _ = np.histogram(expected, bins=edges)
    act_counts, _ = np.histogram(actual, bins=edges)

    exp_pct = np.clip(exp_counts / max(1, np.sum(exp_counts)), 1e-4, 1.0)
    act_pct = np.clip(act_counts / max(1, np.sum(act_counts)), 1e-4, 1.0)
    return float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))


def compute_drift_report(db: Session) -> dict[str, Any]:
    """
    Evaluate real statistical drift over persisted feature snapshots and predictions.
    Explicitly separates Data Drift, Prediction Drift, Concept Drift, and Ground-Truth Performance.
    """
    settings = get_settings()
    psi_thresh = settings.drift_psi_threshold
    ks_thresh = settings.drift_ks_pvalue_threshold

    risk_preds = db.scalars(
        select(Prediction)
        .where(Prediction.prediction_type == "resolution_risk")
        .order_by(Prediction.created_at.asc())
    ).all()

    cls_preds = db.scalars(
        select(Prediction)
        .where(Prediction.prediction_type == "classification")
        .order_by(Prediction.created_at.asc())
    ).all()

    data_drift: list[dict[str, Any]] = []
    prediction_drift: list[dict[str, Any]] = []

    ref_count = 0
    cur_count = 0

    if len(risk_preds) >= 10:
        mid = len(risk_preds) // 2
        ref_slice = risk_preds[:mid]
        cur_slice = risk_preds[mid:]
        ref_count = len(ref_slice)
        cur_count = len(cur_slice)

        for feat in ("title_length", "body_length", "repo_open_backlog_at_t0"):
            ref_vals = np.array(
                [float((p.feature_snapshot_json or {}).get(feat, 0.0)) for p in ref_slice],
                dtype=float,
            )
            cur_vals = np.array(
                [float((p.feature_snapshot_json or {}).get(feat, 0.0)) for p in cur_slice],
                dtype=float,
            )
            psi = compute_psi(ref_vals, cur_vals)
            data_drift.append(
                {
                    "feature_or_target": feat,
                    "drift_category": "data_drift",
                    "statistic_name": "PSI",
                    "statistic_value": round(psi, 4),
                    "threshold": psi_thresh,
                    "is_drifted": psi >= psi_thresh,
                    "interpretation": (
                        "Input feature distribution shifted relative to earlier predictions; does not imply accuracy drop."
                        if psi >= psi_thresh
                        else "Input feature distribution remains stable within PSI threshold."
                    ),
                }
            )

        ref_probs = np.array([float(p.predicted_probability or 0.0) for p in ref_slice], dtype=float)
        cur_probs = np.array([float(p.predicted_probability or 0.0) for p in cur_slice], dtype=float)
        ks_res = ks_2samp(ref_probs, cur_probs)
        ks_pval = float(ks_res.pvalue)
        prediction_drift.append(
            {
                "feature_or_target": "resolution_risk_probability",
                "drift_category": "prediction_drift",
                "statistic_name": "KS_p_value",
                "statistic_value": round(ks_pval, 4),
                "threshold": ks_thresh,
                "is_drifted": ks_pval < ks_thresh,
                "interpretation": (
                    "Predicted risk score distribution shifted significantly (p < threshold)."
                    if ks_pval < ks_thresh
                    else "Predicted risk score distribution shows no statistically significant shift."
                ),
            }
        )

    if len(cls_preds) >= 10:
        mid_c = len(cls_preds) // 2
        ref_conf = np.array([float(p.confidence_score) for p in cls_preds[:mid_c]], dtype=float)
        cur_conf = np.array([float(p.confidence_score) for p in cls_preds[mid_c:]], dtype=float)
        ks_c = ks_2samp(ref_conf, cur_conf)
        prediction_drift.append(
            {
                "feature_or_target": "classification_confidence",
                "drift_category": "prediction_drift",
                "statistic_name": "KS_p_value",
                "statistic_value": round(float(ks_c.pvalue), 4),
                "threshold": ks_thresh,
                "is_drifted": float(ks_c.pvalue) < ks_thresh,
                "interpretation": (
                    "Classifier confidence distribution shifted relative to baseline window."
                    if float(ks_c.pvalue) < ks_thresh
                    else "Classifier confidence distribution is stable."
                ),
            }
        )

    # Realized performance strictly from verified delayed ground-truth labels and human feedback
    now = datetime.now(UTC)
    verified_correct = 0
    verified_total = 0
    for p in risk_preds:
        if not p.issue_id:
            continue
        issue = db.get(Issue, p.issue_id)
        if issue is None:
            continue
        gt, _ = compute_unresolved_horizon_label(
            created_at=issue.github_created_at,
            closed_at=issue.github_closed_at,
            state=issue.state,
            reference_now=now,
            horizon_days=p.horizon_days or 30,
        )
        if gt is not None:
            verified_total += 1
            pred_bin = 1 if (p.predicted_probability or 0.0) >= 0.5 else 0
            if pred_bin == gt:
                verified_correct += 1

    feedback_items = db.scalars(select(UserFeedback)).all()
    fb_total = len(feedback_items)
    fb_accurate = sum(1 for f in feedback_items if f.is_accurate)

    return {
        "reference_window": "Earlier 50% of persisted predictions",
        "current_window": "Latest 50% of persisted predictions",
        "sample_sizes": {
            "reference_risk_predictions": ref_count,
            "current_risk_predictions": cur_count,
            "classification_predictions": len(cls_preds),
        },
        "data_drift": data_drift,
        "prediction_drift": prediction_drift,
        "concept_drift_note": (
            "Concept drift (change in P(Y|X)) cannot be inferred from input or prediction drift alone; "
            "it requires delayed 30-day resolution outcomes or human review feedback."
        ),
        "realized_performance": {
            "delayed_ground_truth_evaluated": verified_total,
            "delayed_ground_truth_accuracy": (
                round(verified_correct / verified_total, 4) if verified_total > 0 else None
            ),
            "human_feedback_count": fb_total,
            "human_feedback_agreement": (
                round(fb_accurate / fb_total, 4) if fb_total > 0 else None
            ),
        },
    }
