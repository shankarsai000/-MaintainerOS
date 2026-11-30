"""End-to-end API workflow tests covering all platform endpoints and acceptance criteria."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from scripts.train_all_models import run_training_pipeline
from tests.conftest import seed_database_with_corpus


def test_full_end_to_end_platform_api_workflow(isolated_env) -> None:
    repo_ids = seed_database_with_corpus()
    run_training_pipeline()
    repo_id = repo_ids["tiangolo/fastapi"]

    client = TestClient(app)

    # 1. Health, Readiness & Prometheus Metrics
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"
    assert all(ready.json()["active_models"].values())

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "maintaineros_http_requests_total" in metrics.text

    # 2. Auth status check
    auth_me = client.get("/api/v1/auth/me")
    assert auth_me.status_code == 200
    assert auth_me.json()["authenticated"] is False

    # 3. Repositories & Issues
    repos_res = client.get("/api/v1/repositories")
    assert repos_res.status_code == 200
    assert repos_res.json()["total"] == 2

    repo_detail = client.get(f"/api/v1/repositories/{repo_id}")
    assert repo_detail.status_code == 200
    assert repo_detail.json()["total_ingested_issues"] == 60

    issues_res = client.get(f"/api/v1/repositories/{repo_id}/issues?page=1&page_size=10")
    assert issues_res.status_code == 200
    items = issues_res.json()["items"]
    assert len(items) == 10
    issue_id = items[0]["id"]

    # 4. Issue Intelligence (Classify + Duplicates + Risk + SHAP)
    intel_res = client.get(f"/api/v1/issues/{issue_id}/intelligence")
    assert intel_res.status_code == 200
    intel = intel_res.json()
    assert intel["classification"]["predicted_category"] in {
        "Bug",
        "Feature Request",
        "Documentation",
        "Question",
        "Support",
        "Other",
    }
    assert "disclaimer" in intel["duplicates"]
    assert 0.0 <= intel["resolution_risk"]["unresolved_probability"] <= 1.0
    assert len(intel["resolution_risk"]["explanation"]["top_features"]) >= 1

    # Direct classification & risk endpoints on arbitrary text
    cls_post = client.post(
        "/api/v1/intelligence/classify",
        json={"repository_id": repo_id, "title": "Update README docs for Docker", "body": "Typo in setup guide"},
    )
    assert cls_post.status_code == 200

    # 5. Repository Health & Anomalies
    health_res = client.get(f"/api/v1/repositories/{repo_id}/health?granularity=weekly")
    assert health_res.status_code == 200
    assert len(health_res.json()["timeseries"]) >= 5

    anom_res = client.get(f"/api/v1/repositories/{repo_id}/anomalies")
    assert anom_res.status_code == 200
    assert "root cause" in anom_res.json()["disclaimer"].lower()

    # 6. Human Feedback Submission & Retrieval
    fb_post = client.post(
        "/api/v1/feedback",
        json={
            "prediction_id": intel["classification"]["prediction_id"],
            "issue_id": issue_id,
            "feedback_type": "classification_correction",
            "original_prediction": intel["classification"]["predicted_category"],
            "corrected_value": intel["classification"]["predicted_category"],
            "is_accurate": True,
            "notes": "Confirmed accurate in E2E test",
        },
    )
    assert fb_post.status_code == 200

    fb_list = client.get("/api/v1/feedback")
    assert fb_list.status_code == 200
    assert fb_list.json()["total"] == 1
    assert fb_list.json()["agreement_rate"] == 1.0

    # 7. Monitoring Overview, Models & Drift
    ov_res = client.get("/api/v1/monitoring/overview")
    assert ov_res.status_code == 200
    assert ov_res.json()["total_predictions"] >= 4

    mod_res = client.get("/api/v1/monitoring/models")
    assert mod_res.status_code == 200
    assert len(mod_res.json()["models"]) >= 6

    drift_res = client.get("/api/v1/monitoring/drift")
    assert drift_res.status_code == 200
    assert "concept_drift_note" in drift_res.json()

    # 8. Safe Error Handling on Missing Resources
    missing = client.get("/api/v1/issues/nonexistent-id-123")
    assert missing.status_code == 404
    assert missing.json()["error"] == "not_found"
