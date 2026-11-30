"""Module E: SHAP local and global feature attribution engine for resolution-risk predictions."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import shap

from app.ml.features.schema import FEATURE_DISPLAY_NAMES, RISK_FEATURE_NAMES


def compute_shap_explanation(
    model: Any,
    model_type: str,
    feature_row: pd.DataFrame,
    background_df: pd.DataFrame | None = None,
    top_n: int = 6,
) -> dict[str, Any]:
    """
    Generate real SHAP attributions for a single issue feature vector.
    Supports LightGBM/RandomForest (TreeExplainer) and LogisticRegression (LinearExplainer).
    """
    base_value: float | None = None
    shap_vals: np.ndarray

    if model_type in {"lightgbm_risk", "random_forest_risk"}:
        explainer = shap.TreeExplainer(model)
        raw_shap = explainer.shap_values(feature_row)
        if isinstance(raw_shap, list):
            # Binary classifier returns [neg_class_shap, pos_class_shap]
            shap_vals = np.asarray(raw_shap[1][0], dtype=float)
            ev = explainer.expected_value
            base_value = float(ev[1] if isinstance(ev, (list, np.ndarray)) else ev)
        elif np.asarray(raw_shap).ndim == 3:
            shap_vals = np.asarray(raw_shap[0, :, 1], dtype=float)
            ev = explainer.expected_value
            base_value = float(ev[1] if isinstance(ev, (list, np.ndarray)) and len(ev) > 1 else ev)
        else:
            shap_vals = np.asarray(raw_shap[0], dtype=float)
            ev = explainer.expected_value
            base_value = float(ev[0] if isinstance(ev, (list, np.ndarray)) else ev)
        method = "shap_tree"
    else:
        # Logistic Regression pipeline: transform via scaler if pipeline, else direct
        if hasattr(model, "named_steps") and "scaler" in model.named_steps:
            scaler = model.named_steps["scaler"]
            clf = model.named_steps["clf"]
            bg = scaler.transform(background_df) if background_df is not None else scaler.transform(feature_row)
            x_scaled = scaler.transform(feature_row)
        else:
            clf = model
            bg = background_df.values if background_df is not None else feature_row.values
            x_scaled = feature_row.values
        explainer = shap.LinearExplainer(clf, bg)
        raw_shap = explainer.shap_values(x_scaled)
        shap_vals = np.asarray(raw_shap[0], dtype=float)
        ev = explainer.expected_value
        base_value = float(ev[0] if isinstance(ev, (list, np.ndarray)) else ev)
        method = "shap_linear"

    row_dict = feature_row.iloc[0].to_dict()
    contributions: list[dict[str, Any]] = []
    for idx, fname in enumerate(RISK_FEATURE_NAMES):
        sv = float(shap_vals[idx])
        contributions.append(
            {
                "feature_name": fname,
                "display_name": FEATURE_DISPLAY_NAMES.get(fname, fname),
                "feature_value": round(float(row_dict[fname]), 4),
                "shap_value": round(sv, 5),
                "direction": "increases_risk" if sv >= 0 else "decreases_risk",
            }
        )

    contributions.sort(key=lambda item: abs(item["shap_value"]), reverse=True)
    return {
        "method": method,
        "base_value": round(base_value, 5) if base_value is not None else None,
        "top_features": contributions[:top_n],
        "disclaimer": "Feature attributions reflect predictive association in historical data, not causal proof.",
    }


def compute_global_shap_importance(
    model: Any,
    model_type: str,
    sample_df: pd.DataFrame,
    top_n: int = 10,
) -> list[dict[str, Any]]:
    """Compute mean(|SHAP|) global feature importance across a validation sample."""
    if sample_df.empty:
        return []
    sub = sample_df[RISK_FEATURE_NAMES].iloc[: min(200, len(sample_df))]

    if model_type in {"lightgbm_risk", "random_forest_risk"}:
        explainer = shap.TreeExplainer(model)
        raw_shap = explainer.shap_values(sub)
        if isinstance(raw_shap, list):
            arr = np.asarray(raw_shap[1], dtype=float)
        elif np.asarray(raw_shap).ndim == 3:
            arr = np.asarray(raw_shap[:, :, 1], dtype=float)
        else:
            arr = np.asarray(raw_shap, dtype=float)
    else:
        scaler = model.named_steps["scaler"]
        clf = model.named_steps["clf"]
        x_scaled = scaler.transform(sub)
        explainer = shap.LinearExplainer(clf, x_scaled)
        arr = np.asarray(explainer.shap_values(x_scaled), dtype=float)

    mean_abs = np.mean(np.abs(arr), axis=0)
    ranked: list[dict[str, Any]] = [
        {
            "feature_name": fname,
            "display_name": FEATURE_DISPLAY_NAMES.get(fname, fname),
            "mean_abs_shap": round(float(mean_abs[idx]), 5),
        }
        for idx, fname in enumerate(RISK_FEATURE_NAMES)
    ]
    ranked.sort(key=lambda x: float(x["mean_abs_shap"]), reverse=True)
    return ranked[:top_n]
