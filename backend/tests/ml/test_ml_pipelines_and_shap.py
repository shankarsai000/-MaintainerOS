"""ML pipeline tests: Classification, Retrieval, Risk + SHAP, Anomaly/VAE, Integrity & Rollback."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db.models.entities import ModelVersion
from app.db.session import session_scope
from app.ml.anomaly.detectors import detect_health_anomalies
from app.ml.tracking.artifact_verifier import SecurityError, load_verified_artifact
from app.services.health_service import get_or_detect_anomalies
from app.services.intelligence_service import (
    run_classification,
    run_duplicate_retrieval,
    run_resolution_risk,
)
from app.services.model_registry_service import rollback_to_model_version
from scripts.train_all_models import run_training_pipeline
from tests.conftest import seed_database_with_corpus


def test_full_ml_training_shap_vae_and_registry(isolated_env) -> None:
    repo_ids = seed_database_with_corpus()
    report = run_training_pipeline()

    # Verify all 4 model families trained & promoted
    assert set(report["models"].keys()) == {
        "issue_classifier",
        "duplicate_embedder",
        "resolution_risk",
        "health_anomaly",
    }

    # Module C checks
    cls_metrics = report["models"]["issue_classifier"]["optuna_metrics"]
    assert 0.0 <= cls_metrics["macro_f1"] <= 1.0
    assert len(cls_metrics["confusion_matrix"]) >= 2

    # Module D checks
    ret_metrics = report["models"]["duplicate_embedder"]["metrics"]
    assert ret_metrics["effective_dim"] > 0
    assert "precision_at_5" in ret_metrics
    assert "mrr" in ret_metrics

    # Module E checks (time-aware + held-out repo + calibration)
    lgb_metrics = report["models"]["resolution_risk"]["lightgbm_risk"]
    assert 0.0 <= lgb_metrics["pr_auc"] <= 1.0
    assert 0.0 <= lgb_metrics["brier_score"] <= 1.0
    assert "held_out_repo_pr_auc" in lgb_metrics

    # Module F checks (Isolation Forest + VAE)
    anom_metrics = report["models"]["health_anomaly"]["metrics"]
    assert "vae_final_elbo" in anom_metrics
    assert "detector_agreement_rate" in anom_metrics

    # Live inference, SHAP & DB persistence checks
    target_repo_id = repo_ids["tiangolo/fastapi"]
    with session_scope() as db:
        cls_out = run_classification(
            db,
            repository_id=target_repo_id,
            title="Unhandled TypeError crash in JSON parser",
            body="Traceback (most recent call last): TypeError when body is empty",
        )
        assert abs(sum(cls_out["class_probabilities"].values()) - 1.0) < 0.02
        assert isinstance(cls_out["needs_review"], bool)

        dup_out = run_duplicate_retrieval(
            db,
            repository_id=target_repo_id,
            title="Crash when parsing malformed JSON payload in dependency resolver",
            body="Raises KeyError on empty payload",
            top_k=5,
        )
        assert len(dup_out["candidates"]) >= 1
        assert "not confirmed duplication" in dup_out["disclaimer"].lower()

        risk_out = run_resolution_risk(
            db,
            repository_id=target_repo_id,
            title="Memory leak in async background task queue under heavy load",
            body="Observed RSS growing continuously",
            horizon_days=30,
        )
        assert 0.0 <= risk_out["unresolved_probability"] <= 1.0
        assert len(risk_out["explanation"]["top_features"]) >= 3
        assert len(risk_out["explanation"]["global_top_features"]) >= 3
        assert "not causal" in risk_out["explanation"]["disclaimer"].lower()

        anomalies = get_or_detect_anomalies(db, target_repo_id, recompute=True)
        assert isinstance(anomalies, list)

        # Verify rollback to baseline model & artifact SHA-256 tamper protection
        baseline_cls = (
            db.query(ModelVersion)
            .filter(ModelVersion.model_name == "issue_classifier", ModelVersion.stage != "production")
            .first()
        )
        assert baseline_cls is not None
        rolled = rollback_to_model_version(db, baseline_cls.id)
        assert rolled.stage == "production"

        # Tamper test: modify 1 byte of artifact and verify SecurityError
        art_path = Path(rolled.artifact_path)
        original_bytes = art_path.read_bytes()
        art_path.write_bytes(original_bytes + b"tamper")
        with pytest.raises(SecurityError):
            load_verified_artifact(str(art_path), rolled.artifact_sha256, rolled.model_name)
        art_path.write_bytes(original_bytes)


def test_anomaly_detector_flags_injected_spike() -> None:
    rows = [
        {
            "id": f"m-{i}",
            "period_start": f"2026-0{i+1}-01T00:00:00Z",
            "opened_issues_count": 10 + (i % 2),
            "closed_issues_count": 9,
            "reopened_issues_count": 1,
            "backlog_size": 20 + i,
            "median_resolution_hours": 24.0,
            "bug_report_count": 3,
        }
        for i in range(8)
    ]
    # Inject a 10x spike in period 7
    rows[7]["opened_issues_count"] = 120
    rows[7]["bug_report_count"] = 85

    anomalies = detect_health_anomalies(rows, bundle=None, zscore_threshold=2.5)
    assert any(a["metric_name"] == "opened_issues_count" and a["observed_value"] == 120.0 for a in anomalies)
    assert all("root cause" in a["diagnostic_context"].lower() for a in anomalies)
