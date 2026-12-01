# MaintainerOS — Product Specification & Engineering Overview

> **Capstone Context — Day 65 of the Machine Learning Journey**
> MaintainerOS is built as an end-to-end, production-oriented ML SaaS platform demonstrating how applied machine learning, data engineering, explainability, backend architecture, MLOps, security, and frontend engineering come together in one cohesive system—without notebooks, hardcoded metrics, or simulated predictions.

---

## 1. Product Vision & Target Persona

Open-source maintainers and engineering leads spend disproportionate time manually triaging incoming GitHub issues: reading unstructured bug reports, hunting for historical duplicates, guessing which issues will stall past 30 days, and reacting too late to sudden spikes in bug volume or backlog growth.

**MaintainerOS** provides an **explainable decision-support intelligence layer** on top of GitHub repositories:

- **No black-box labels**: Every classification carries a calibrated confidence score and routes uncertain predictions (`confidence < 0.45`) to human review.
- **No automated destructive actions**: MaintainerOS **never** auto-closes, rejects, or edits GitHub issues based solely on model outputs.
- **No causal overclaiming**: Resolution-risk explanations compute real local and global **SHAP** attributions while explicitly distinguishing predictive association from causal proof.
- **No target leakage**: Supervised resolution-risk training strictly excludes incomplete 30-day observation windows and post-creation signals (`closed_at`, `comments_count`, `reopened_count`, `final_state`).

---

## 2. Detailed Product Capabilities

### Module A — GitHub Integration & Event Synchronization
- **Authentication**: Supports GitHub OAuth 2.0 (HS256-signed CSRF `state` validation) and least-privilege Personal Access Token verification via `GET https://api.github.com/user`. Tokens are encrypted at rest with **Fernet** symmetric authenticated encryption and never returned to the browser.
- **Repository Onboarding & Ownership Verification**: Supports full repository URLs (`https://github.com/owner/repo`, `git@github.com:owner/repo.git`) or `owner/name` shorthand, lists the authenticated user's accessible repositories (`/api/v1/repositories/github/my-repos`), and optionally enforces account ownership before ingestion.
- **Paginated & Incremental Sync**: Follows GitHub `Link` pagination headers, inspects `X-RateLimit-Remaining` / `X-RateLimit-Reset`, applies exponential backoff retries on `429`/`5xx`/network errors, formats incremental `since` cursors in strict RFC3339 UTC (`%Y-%m-%dT%H:%M:%SZ`), and preserves immutable `issue_snapshots`.
- **Webhook Processing**: Verifies `X-Hub-Signature-256` with constant-time `hmac.compare_digest`, persists unique `X-GitHub-Delivery` IDs for strict idempotency, acknowledges quickly (`202 Accepted`), and dispatches `issues.*`, `issue_comment.created`, and `pull_request.*` events to background workers.

### Module B — Data Engineering & Leakage Prevention
- **Five Separated Data Representations**:
  1. **Raw Source Data**: `issue_snapshots.raw_payload_json` & `github_webhook_events.payload_json`
  2. **Normalized Relational Data**: `repositories`, `issues`, `issue_comments`
  3. **Model-Ready Point-in-Time Features**: Canonical `RISK_FEATURE_NAMES` (23 features strictly observable at $t_0$)
  4. **Versioned Predictions & Explanations**: `predictions` + `prediction_explanations` linked to exact `model_version_id`
  5. **Human-in-the-Loop Feedback**: `user_feedback` + `audit_logs`
- **Data Quality & Versioning**: Validates schema completeness, duplicate GitHub IDs, and timestamp consistency (`closed_at >= created_at`), and stamps datasets with deterministic SHA-256 version tags.

### Module C — Issue Classification
- **Taxonomy**: Configurable 6-class schema (`Bug`, `Feature Request`, `Documentation`, `Question`, `Support`, `Other`) defined in `app/ml/config.yaml`.
- **Modeling Strategy**: Compares a **TF-IDF + Class-Balanced Logistic Regression** baseline against an **Optuna-tuned Multi-View (Word + Char N-Gram) Calibrated Classifier**, with an optional `distilbert-base-uncased` transformer runtime via `.[transformers]`.
- **Leakage Hygiene**: Strips GitHub labels from training inputs (`title` + `body` only) so the classifier learns from natural issue text rather than existing tags.

### Module D — Semantic Duplicate Issue Retrieval
- **Normalized Vector Indexing**: Generates L2-normalized 384-dimensional embeddings (`pgvector` `Vector(384)` on PostgreSQL, JSON float arrays on SQLite) and indexes issues incrementally using `text_hash` change detection.
- **Retrieval & Evaluation**: Computes exact cosine similarity over unit-normalized vectors, filters candidates by `min_similarity`, returns top-$K$ GitHub links with similarity scores and review disclaimers, and evaluates `Precision@K`, `Recall@K`, `MRR`, and retrieval latency.

### Module E — 30-Day Resolution Risk & SHAP Explainability
- **Supervised Risk Models**: Trains and compares **Logistic Regression** (baseline), **Random Forest**, and **Optuna-tuned LightGBM** using both **chronological time-aware splits** and **held-out repository splits**.
- **Calibration & Explainability**: Computes Brier scores, calibration reliability bins, PR-AUC, ROC-AUC, and real **SHAP** (`TreeExplainer` / `LinearExplainer`) local per-issue drivers and global `mean(|SHAP|)` importance.

### Module F — Repository Health & Anomaly Detection
- **Health Aggregation**: Computes daily and weekly buckets for `opened_issues_count`, `closed_issues_count`, `reopened_issues_count`, `pr_opened_count`, `pr_merged_count`, `backlog_size`, `median_resolution_hours`, `bug_report_count`, and category distribution.
- **Multi-Detector Anomaly Ensemble**: Combines univariate **Rolling Median + MAD Z-Score** with multivariate **Isolation Forest** and a custom NumPy **Variational Autoencoder (`TabularVAE`)** trained via Adam on ELBO (MSE + KL divergence) loss.

---

## 3. End-to-End Maintainer User Journey

1. **Authenticate (`/auth`)**: Sign in via GitHub OAuth 2.0 or a Personal Access Token.
2. **Connect or Seed Repository (`/repositories`)**: Paste a GitHub repository URL, verify account ownership, ingest issues/PRs, and trigger `execute_repository_onboarding_workflow()` (trains/loads all 4 production models, embeds issues, classifies, scores SHAP risk, aggregates health & anomalies).
3. **Triage Issues (`/issues` & `/overview`)**: Review category distributions, confidence scores, `needs_review` flags, and submit maintainer confirmations or corrections.
4. **Explore Duplicates & Risk (`/duplicates` & `/risk`)**: Query semantic duplicates before labeling/triaging and inspect interactive local + global SHAP charts.
5. **Monitor Health, Drift & Governance (`/health`, `/anomalies`, `/monitoring`, `/feedback`)**: Track backlog velocity, acknowledge anomalies, inspect Data Drift (PSI) vs. Prediction Drift (KS test) vs. Realized Ground-Truth Accuracy, and promote or roll back SHA-256 verified model versions.

---

## 4. Production Engineering Standards

| Dimension | Implementation in MaintainerOS |
| --- | --- |
| **API & Validation** | FastAPI + Pydantic v2 schemas, centralized exception handlers, sliding-window rate limiting, CORS |
| **Database & Migrations** | 18 normalized SQLAlchemy 2.0 entities managed via Alembic (`0001` initial schema), transactional `session_scope()` |
| **Artifact Security** | SHA-256 digest written on save and cryptographically verified before `joblib.load()` |
| **Observability** | Structured JSON logs with token redaction (`ghp_*`, `github_pat_*`, `Bearer *`), Prometheus `/metrics`, `/health`, `/ready` |
| **Testing & Static Analysis** | 19 automated tests (`unit`, `integration`, `ml`, `e2e`), `ruff`, `mypy` strict check, `bandit` security scan |
| **Deployment** | Multi-stage non-root `Dockerfile`s, `compose.yaml` (`pgvector` + Redis + Celery + Nginx), GitHub Actions CI & OIDC-ready CD |
