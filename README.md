# MaintainerOS — Explainable ML-Powered GitHub Repository Intelligence Platform

![Python 3.13+](https://img.shields.io/badge/Python-3.13%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![React + TypeScript](https://img.shields.io/badge/React%2018-TypeScript%20%2B%20Vite-61DAFB?logo=react&logoColor=black)
![LightGBM + SHAP](https://img.shields.io/badge/ML-LightGBM%20%2B%20SHAP%20%2B%20Optuna-orange)
![MLflow](https://img.shields.io/badge/MLOps-MLflow%20Registry-0194E2?logo=mlflow&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-19%2F19%20Passing-brightgreen)

> **Day 65 — Machine Learning Engineering Journey Capstone**
> Built end-to-end as a production-grade, explainable ML SaaS platform (not a prototype, static dashboard, or disconnected notebook) to help open-source maintainers triage issues, detect semantic duplicates, predict 30-day resolution risk with SHAP, and monitor repository health anomalies.

---

## Why MaintainerOS?

Open-source maintainers face growing issue backlogs, duplicate bug reports, unpredictable resolution times, and sudden spikes in maintenance load. Generic triage bots rely on brittle keyword rules or opaque predictions without explaining *why* an issue was flagged.

**MaintainerOS** solves this with four integrated, explainable ML systems backed by real GitHub ingestion, strict target-leakage prevention, human-in-the-loop feedback, and production observability:

- **Confidence-Aware Triage**: Routes low-confidence predictions (`confidence < 0.45`) to human review instead of guessing blindly.
- **Zero Destructive Automation**: Never auto-closes, rejects, or modifies GitHub issues based solely on model outputs.
- **Leak-Free Point-in-Time Risk Modeling**: Excludes incomplete 30-day observation windows and post-creation signals (`closed_at`, `comments_count`, `final_state`), pairing LightGBM/Linear predictions with local & global **SHAP** attributions.
- **Trusted Model Governance**: Tracks every training run in **MLflow**, tunes hyperparameters with **Optuna**, verifies artifact integrity with **SHA-256** checksums before loading, and enforces quality gates for model promotion and rollback.

For the full product specification and user journeys, see [Product Overview](docs/product-overview.md).

---

## System Architecture

```mermaid
flowchart LR
    UI[React + TypeScript Dashboard<br/>12 Interactive Pages] -->|REST + HttpOnly JWT| API[FastAPI Modular Monolith<br/>/api/v1]
    GH[GitHub Platform<br/>OAuth / REST API v3 / Webhooks] <-->|Paginated Sync & HMAC-SHA256| API

    API -->|Async Tasks| Q[Celery + Redis / ThreadPool]
    Q --> W[Background Worker]
    W -->|Snapshots & Normalized Entities| DB[(PostgreSQL 16 + pgvector<br/>or SQLite Dev)]
    API -->|ORM Transactions| DB

    API -->|SHA-256 Verified Load| ART[(Versioned Model Artifacts)]
    TRAIN[Training & Optuna HPO Pipeline<br/>Classifier + Embedder + Risk + VAE] -->|Experiment Lineage| MLF[(MLflow Tracking Store)]
    TRAIN -->|Save & Hash| ART
    TRAIN -->|Gated Promotion| DB
```

---

## Core Product Modules

| Module | What It Does | Key Engineering & ML Techniques |
| --- | --- | --- |
| **A. GitHub Integration** | Connects OAuth/PAT accounts, verifies repo ownership via URL, syncs issues/PRs incrementally, processes webhooks | CSRF-signed OAuth state, Fernet-encrypted tokens, `Link` pagination, exponential backoff, HMAC-SHA256 & `X-GitHub-Delivery` idempotency |
| **B. Data Engineering** | Separates raw snapshots, normalized records, point-in-time features, predictions, and human feedback | Immutable `issue_snapshots`, data quality checks, SHA-256 dataset versioning, `leakage_guard.py` |
| **C. Issue Classification** | Classifies issues into `Bug`, `Feature Request`, `Documentation`, `Question`, `Support`, `Other` | TF-IDF + Balanced Logistic Regression baseline vs. Optuna Multi-View (Word + Char N-Gram) classifier + uncertainty threshold (`needs_review`) |
| **D. Duplicate Retrieval** | Surfaces semantically similar historical issues with similarity scores & human-review disclaimer | L2-normalized 384-dim embeddings (`pgvector` / cosine search), incremental `text_hash` indexing, `Precision@K`, `Recall@K`, `MRR` |
| **E. Resolution Risk & SHAP** | Estimates probability an issue remains unresolved past 30 days with feature attributions | 23 leak-free features ($t < t_0$), LogReg vs. Random Forest vs. Optuna LightGBM, chronological + held-out repo splits, Brier calibration, `shap.TreeExplainer` |
| **F. Health & Anomaly Detection** | Tracks weekly/daily throughput, backlog, median resolution time, and flags anomalies | Rolling Median + MAD Z-Score, `IsolationForest`, and a custom NumPy Variational Autoencoder (`TabularVAE`) trained with Adam on ELBO loss |
| **MLOps & Monitoring** | Governs model lifecycle, operational SLIs, and statistical drift diagnostics | MLflow experiment registry, SHA-256 tamper protection, promotion/rollback gates, Prometheus `/metrics`, PSI data drift vs. KS prediction drift |

---

## Repository Structure

```text
MaintainerOS/
├── .github/workflows/       # GitHub Actions CI (lint, mypy, bandit, pytest, docker) & OIDC CD
├── backend/
│   ├── app/
│   │   ├── api/v1/          # Versioned REST endpoints (auth, repos, issues, intelligence, health, feedback, monitoring, webhooks)
│   │   ├── core/            # Validated Pydantic settings, Fernet/JWT/HMAC security, JSON log redaction, rate limiter
│   │   ├── db/              # 18 SQLAlchemy 2.0 entities, pgvector/SQLite dialect types, Alembic migrations
│   │   ├── integrations/    # GitHub REST v3 client (URL parser, pagination, retries, rate limits), OAuth, webhooks
│   │   ├── ml/              # Config YAML, leakage guard, classifiers, embedder, LightGBM risk, SHAP, VAE anomaly, MLflow
│   │   ├── monitoring/      # Prometheus metrics, runtime p95 telemetry, PSI/KS drift analysis
│   │   ├── services/        # Sync, workflow onboarding, intelligence, health, demo seeder, model registry services
│   │   └── workers/         # Celery/Redis + inline ThreadPool async task dispatcher
│   ├── scripts/             # train_all_models.py, ingest_live_github.py, seed_demo_repo_issues.py
│   └── tests/               # Unit, integration, ML pipeline, and E2E API test suites
├── frontend/                # React 18 + TypeScript + Vite + Tailwind CSS + Recharts (12 dashboard pages)
├── docs/                    # Architecture, ER diagram, API spec, data/model cards, evaluation, security, deployment
└── compose.yaml             # PostgreSQL (pgvector) + Redis + Backend + Celery Worker + Nginx Frontend
```

---

## Technology Stack

- **Backend & API**: Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Uvicorn, HTTPX
- **Database & Async Queue**: PostgreSQL 16 (`pgvector`), Redis 7, Celery 5 (with standalone SQLite + ThreadPool mode for local dev)
- **ML, Tuning & Explainability**: scikit-learn, LightGBM, SHAP, Optuna, MLflow, NumPy, SciPy, Pandas, Joblib
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS v4, Recharts, Lucide React
- **Security & Quality**: Cryptography (Fernet), PyJWT, Prometheus Client, Ruff, Mypy, Bandit, Pytest

---

## Quickstart (Local Development)

### 1. Configure Environment Variables

```bash
cp .env.example .env
```

Generate and set `SECRET_KEY` and `TOKEN_ENCRYPTION_KEY` in `.env` (optional: add `GITHUB_PUBLIC_INGESTION_TOKEN`, `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, and `GITHUB_WEBHOOK_SECRET`):

```bash
python -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print('TOKEN_ENCRYPTION_KEY=' + Fernet.generate_key().decode())"
```

### 2. Backend Setup & Database Migrations

```bash
cd backend
uv venv --python 3.13
uv pip install -e ".[dev]"
uv run alembic upgrade head
```

### 3. Start Backend & Frontend

Terminal 1 — Backend (`http://127.0.0.1:8000`):

```bash
cd backend
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2 — Frontend (`http://localhost:5173`):

```bash
cd frontend
npm install
npm run dev
```

### 4. Connect a Repository or Train Models via CLI

- **Via UI**: Open `http://localhost:5173/auth` -> sign in with GitHub OAuth or a least-privilege PAT -> open `http://localhost:5173/repositories` -> paste a GitHub repository URL and click **Connect & Run Workflow** (automatically trains/loads all 4 ML models, embeds issues, classifies, computes SHAP risk, and aggregates health).
- **Via CLI**:
  ```bash
  cd backend
  uv run python scripts/ingest_live_github.py --repo tiangolo/fastapi --repo pallets/flask --max-issues 100
  uv run python scripts/train_all_models.py
  ```

---

## Verification & Quality Evidence

Every check below was executed and verified passing on the codebase:

| Check | Command | Verified Result |
| --- | --- | --- |
| **Automated Tests (Unit, Integration, ML, E2E)** | `cd backend && uv run pytest -v` | **19/19 passed** (`test_leakage_guard`, `test_security_and_webhooks`, `test_preprocessing_and_quality`, `test_github_and_webhooks`, `test_ml_pipelines_and_shap`, `test_full_platform_workflow`) |
| **Linting** | `cd backend && uv run ruff check app tests scripts` | **All checks passed** (0 errors) |
| **Static Type Checking** | `cd backend && uv run mypy app` | **0 issues** across 62 source files |
| **Security Scan** | `cd backend && uv run bandit -r app -ll` | **0 medium/high issues** across 7,432 lines |
| **Frontend Build & Typecheck** | `cd frontend && npm run build` | **`tsc -b && vite build`** succeeded (0 errors) |
| **Database Migrations** | `cd backend && uv run alembic upgrade head` | Applied `79c7cf146b4d` (18 normalized tables) |

---

## Docker Compose Deployment

```bash
docker compose up --build -d
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/ready
```

---

## Documentation Index

- [Product Overview & User Journeys](docs/product-overview.md)
- [System Architecture](docs/architecture.md) & [Architecture Diagrams](docs/architecture-diagram.md)
- [Database Design & 18-Entity ER Diagram](docs/database-design.md)
- [API Reference](docs/api-reference.md)
- [Data Card (Provenance & Leakage Guard)](docs/data-card.md)
- [Model Card](docs/model-card.md) & [Model Evaluation Report](docs/model-evaluation.md)
- [Security Architecture & Threat Model](docs/security.md)
- [Monitoring & Drift Diagnostics](docs/monitoring.md)
- [Deployment Guide](docs/deployment.md)
- [Development Guide](docs/development-guide.md)
- [Known Limitations](docs/known-limitations.md)
