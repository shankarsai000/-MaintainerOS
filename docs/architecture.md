# MaintainerOS — System Architecture

MaintainerOS is designed as a **modular monolith** backed by **FastAPI**, **SQLAlchemy 2.0 + Alembic**, **PostgreSQL (`pgvector`)**, **MLflow**, **SHAP**, **Optuna**, and a **React + TypeScript + Tailwind CSS** dashboard, paired with a separate **asynchronous background worker** (`Celery` / `Redis` in container deployments, or an inline `ThreadPoolExecutor` backed by persisted database job tables in standalone mode).

## Architectural Principles

1. **No Hardcoded Application Logic**: All environment settings, database URLs, GitHub OAuth credentials, webhook secrets, ML taxonomies, uncertainty thresholds, risk horizons, and model promotion gates are injected via environment variables (`app/core/config.py`) and YAML configuration (`app/ml/config.yaml`).
2. **Strict Separation of Data Representations**:
   - **Raw source data**: Immutable JSON payloads in `issue_snapshots.raw_payload_json` and `github_webhook_events.payload_json`.
   - **Normalized data**: Relational tables (`repositories`, `issues`, `issue_comments`).
   - **Model-ready features**: Centralized leak-free feature schema (`app/ml/features/schema.py`) computed strictly at prediction timestamp $t_0$.
   - **Prediction records & explanations**: Persisted in `predictions` and `prediction_explanations` linked to exact `model_version_id`.
   - **Human feedback**: Persisted in `user_feedback` and `audit_logs`.
3. **Human-in-the-Loop Governance**: MaintainerOS never automatically closes, rejects, or mutates GitHub issues. Low-confidence classifications (`confidence < uncertainty_threshold`) are flagged `needs_review=True`, candidate duplicates carry similarity disclaimers, and resolution risk scores attach SHAP attributions clarifying predictive association vs. causal proof.
4. **Trusted Model Lifecycle**: Every trained artifact is logged to MLflow, hashed with SHA-256 (`artifact_verifier.py`), gated by `check_promotion_gate()`, and verified on load before inference.
