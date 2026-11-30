"""Module F: Repository health anomaly detection (Statistical Rolling MAD + Isolation Forest + VAE)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from app.ml.anomaly.vae_detector import TabularVAE

HEALTH_FEATURE_COLUMNS = [
    "opened_issues_count",
    "closed_issues_count",
    "reopened_issues_count",
    "backlog_size",
    "median_resolution_hours",
    "bug_report_count",
]


@dataclass
class AnomalyDetectorBundle:
    model_type: str
    scaler: StandardScaler
    isolation_forest: IsolationForest
    vae: TabularVAE
    metrics: dict[str, Any]
    hyperparameters: dict[str, Any]


def metrics_rows_to_matrix(rows: list[dict[str, Any]]) -> np.ndarray:
    mat = []
    for r in rows:
        mat.append(
            [
                float(r.get("opened_issues_count") or 0.0),
                float(r.get("closed_issues_count") or 0.0),
                float(r.get("reopened_issues_count") or 0.0),
                float(r.get("backlog_size") or 0.0),
                float(r.get("median_resolution_hours") or 0.0),
                float(r.get("bug_report_count") or 0.0),
            ]
        )
    return np.asarray(mat, dtype=np.float64)


def train_anomaly_detectors(
    rows: list[dict[str, Any]],
    *,
    contamination: float = 0.12,
    vae_latent_dim: int = 4,
    vae_epochs: int = 40,
    vae_lr: float = 0.01,
    random_seed: int = 42,
) -> AnomalyDetectorBundle:
    """Train both Isolation Forest and VAE multivariate anomaly models on repository health series."""
    x = metrics_rows_to_matrix(rows)
    scaler = StandardScaler()
    x_scaled = scaler.fit_transform(x)

    iso = IsolationForest(
        n_estimators=150,
        contamination=min(0.45, max(0.02, contamination)),
        random_state=random_seed,
    )
    iso.fit(x_scaled)
    iso_preds = iso.predict(x_scaled)
    iso_anomaly_rate = float(np.mean(iso_preds == -1))

    vae = TabularVAE(input_dim=x.shape[1], latent_dim=vae_latent_dim, seed=random_seed)
    vae_train_info = vae.fit(x, epochs=vae_epochs, lr=vae_lr)
    vae_scores = vae.score_samples(x)
    vae_flags = vae_scores > vae.threshold
    vae_anomaly_rate = float(np.mean(vae_flags))

    # Agreement rate between Isolation Forest and VAE
    agreement = float(np.mean((iso_preds == -1) == vae_flags))

    return AnomalyDetectorBundle(
        model_type="isolation_forest_vae_ensemble",
        scaler=scaler,
        isolation_forest=iso,
        vae=vae,
        metrics={
            "isolation_forest_anomaly_rate": round(iso_anomaly_rate, 4),
            "vae_anomaly_rate": round(vae_anomaly_rate, 4),
            "detector_agreement_rate": round(agreement, 4),
            "vae_final_elbo": vae_train_info["final_elbo"],
            "vae_threshold": vae_train_info["threshold"],
        },
        hyperparameters={
            "contamination": contamination,
            "vae_latent_dim": vae_latent_dim,
            "vae_epochs": vae_epochs,
            "vae_lr": vae_lr,
        },
    )


def detect_health_anomalies(
    rows: list[dict[str, Any]],
    bundle: AnomalyDetectorBundle | None = None,
    *,
    zscore_threshold: float = 2.5,
) -> list[dict[str, Any]]:
    """
    Detect anomalies using:
      1) Robust Statistical Rolling Median + MAD baseline (univariate per metric)
      2) Multivariate Isolation Forest + VAE ensemble (when bundle is available & >= 4 periods)
    Never claims root cause; outputs observed value, expected baseline range, and diagnostic context.
    """
    if len(rows) < 4:
        return []

    mat = metrics_rows_to_matrix(rows)
    anomalies: list[dict[str, Any]] = []

    # 1. Statistical robust MAD detector per key health metric
    for col_idx, metric_name in enumerate(HEALTH_FEATURE_COLUMNS):
        series = mat[:, col_idx]
        if np.all(series == series[0]):
            continue
        median = float(np.median(series))
        mad = float(np.median(np.abs(series - median)))
        scale = 1.4826 * mad if mad > 1e-6 else float(np.std(series))
        if scale <= 1e-6:
            continue

        expected_min = max(0.0, median - zscore_threshold * scale)
        expected_max = median + zscore_threshold * scale

        for i, val in enumerate(series):
            z = abs(float(val) - median) / scale
            if z >= zscore_threshold:
                severity = "critical" if z >= 4.0 else ("high" if z >= 3.2 else "medium")
                direction = "above" if val > median else "below"
                anomalies.append(
                    {
                        "health_metric_id": rows[i].get("id"),
                        "detected_at": rows[i]["period_start"],
                        "metric_name": metric_name,
                        "observed_value": round(float(val), 2),
                        "expected_min": round(expected_min, 2),
                        "expected_max": round(expected_max, 2),
                        "baseline_median": round(median, 2),
                        "anomaly_score": round(float(z), 3),
                        "severity": severity,
                        "diagnostic_context": (
                            f"Statistical MAD detector observed {metric_name}={val:.1f}, which is {z:.2f} robust-SDs "
                            f"{direction} the historical median ({median:.1f}). Statistical deviation only; root cause requires maintainer review."
                        ),
                    }
                )

    # 2. Multivariate Isolation Forest + VAE anomaly scoring
    if bundle is not None:
        x_scaled = bundle.scaler.transform(mat)
        iso_flags = bundle.isolation_forest.predict(x_scaled)
        iso_scores = -bundle.isolation_forest.score_samples(x_scaled)
        vae_scores = bundle.vae.score_samples(mat)

        for i in range(len(rows)):
            is_iso = iso_flags[i] == -1
            is_vae = float(vae_scores[i]) > bundle.vae.threshold
            if is_iso or is_vae:
                # Find metric furthest from median as diagnostic context
                medians = np.median(mat, axis=0)
                stds = np.where(np.std(mat, axis=0) > 1e-6, np.std(mat, axis=0), 1.0)
                rel_devs = np.abs(mat[i] - medians) / stds
                top_idx = int(np.argmax(rel_devs))
                top_metric = HEALTH_FEATURE_COLUMNS[top_idx]
                combined_score = float(iso_scores[i]) + float(vae_scores[i]) / max(1.0, bundle.vae.threshold)
                detector_label = (
                    "Isolation Forest + VAE consensus"
                    if (is_iso and is_vae)
                    else ("VAE reconstruction ELBO" if is_vae else "Isolation Forest")
                )
                anomalies.append(
                    {
                        "health_metric_id": rows[i].get("id"),
                        "detected_at": rows[i]["period_start"],
                        "metric_name": f"multivariate_health ({top_metric})",
                        "observed_value": round(float(mat[i, top_idx]), 2),
                        "expected_min": 0.0,
                        "expected_max": round(bundle.vae.threshold, 3),
                        "baseline_median": round(float(medians[top_idx]), 2),
                        "anomaly_score": round(combined_score, 3),
                        "severity": "high" if (is_iso and is_vae) else "medium",
                        "diagnostic_context": (
                            f"{detector_label} flagged unusual joint metric pattern in this period "
                            f"(largest shift in {top_metric}: {mat[i, top_idx]:.1f} vs median {medians[top_idx]:.1f}). "
                            "Does not identify root cause."
                        ),
                    }
                )

    return anomalies
