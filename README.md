# MaintainerOS — Explainable ML-Powered GitHub Repository Intelligence Platform

MaintainerOS helps open-source maintainers understand incoming GitHub issues, surface semantically similar candidate duplicates, estimate 30-day unresolved resolution risk with SHAP attributions, and monitor repository health anomalies—backed by a production modular monolith, MLflow experiment tracking, and a live React + TypeScript dashboard.

---

## Problem Statement

Open-source maintainers face growing issue backlogs, repetitive bug reports, unclear triage priorities, and sudden shifts in repository health. Existing bots often apply brittle keyword rules or opaque heuristics without explaining predictions or respecting human-in-the-loop governance. MaintainerOS solves this with calibrated, leak-free, explainable ML pipelines integrated directly with GitHub OAuth, REST APIs, and HMAC-verified webhooks.

## Core Capabilities

- **Module A — GitHub Integration**: OAuth 2.0 (CSRF state-validated) + least-privilege PAT login, Fernet-encrypted token storage, paginated repository & issue synchronization with rate-limit inspection and exponential backoff retries, immutable initial `issue_snapshots`, and idempotent HMAC-SHA256 webhook ingestion.
- **Module B — Data Engineering & Leakage Guard**: Reproducible dataset versioning, automated data-quality checks, observation-window completeness filtering (excluding `<30d` open issues from risk targets), and strictly point-in-time ($t < t_0$) historical backlog features.
- **Module C — Issue Classification**: TF-IDF + Logistic Regression baseline and Optuna-tuned Multi-View N-Gram classifier (with optional `distilbert-base-uncased` support) across 6 triage categories with `needs_review` uncertainty thresholds.
- **Module D — Duplicate Issue Retrieval**: L2-normalized semantic embeddings (`pgvector` on PostgreSQL, JSON vector store on SQLite) returning top-$K$ candidate historical matches with cosine similarity scores and mandatory human-review disclaimers.
- **Module E — Resolution Risk & SHAP Explainability**: Logistic Regression, Random Forest, and Optuna-tuned LightGBM evaluated with chronological and held-out-repository splits, calibration analysis, and local/global **SHAP** attributions.
- **Module F — Health Analytics & Anomaly Detection**: Weekly/daily throughput, backlog, and median resolution time metrics monitored by Rolling MAD Z-Score, Isolation Forest, and a custom NumPy Variational Autoencoder (VAE).
- **MLOps & Monitoring**: MLflow experiment tracking, SHA-256 artifact integrity verification, gated model promotion & rollback, Prometheus `/metrics`, and statistical drift reporting separating Data Drift (PSI), Prediction Drift (KS test), Concept Drift, and Realized Ground-Truth Performance.

---

## Architecture & Technology Stack

- **Backend**: Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Uvicorn
- **Database & Queue**: PostgreSQL 16 (`pgvector`) + Redis + Celery (with SQLite + ThreadPool standalone mode)
- **ML & Explainability**: scikit-learn, LightGBM, SHAP, Optuna, MLflow, NumPy, SciPy, Pandas
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide React
- **DevOps & Security**: Multi-stage Dockerfiles (non-root), Compose, GitHub Actions CI/CD, Ruff, Mypy, Bandit

See detailed diagrams and specs in:
- [Architecture](file:///d:/MaintainerOS/docs/architecture.md) & [Architecture Diagram](file:///d:/MaintainerOS/docs/architecture-diagram.md)
- [Database Design & ER Diagram](file:///d:/MaintainerOS/docs/database-design.md)
- [API Reference](file:///d:/MaintainerOS/docs/api-reference.md)
- [Data Card](file:///d:/MaintainerOS/docs/data-card.md), [Model Card](file:///d:/MaintainerOS/docs/model-card.md) & [Model Evaluation](file:///d:/MaintainerOS/docs/model-evaluation.md)
- [Security & Threat Model](file:///d:/MaintainerOS/docs/security.md)
- [Monitoring](file:///d:/MaintainerOS/docs/monitoring.md), [Deployment Guide](file:///d:/MaintainerOS/docs/deployment.md), [Development Guide](file:///d:/MaintainerOS/docs/development-guide.md) & [Known Limitations](file:///d:/MaintainerOS/docs/known-limitations.md)

---

## Setup Instructions

### 1. Environment Configuration

```bash
cp .env.example .env
```

Set `SECRET_KEY`, `TOKEN_ENCRYPTION_KEY`, and optionally `GITHUB_PUBLIC_INGESTION_TOKEN` (strongly recommended to raise GitHub REST API rate limits from 60 req/hr to 5,000 req/hr), `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, and `GITHUB_WEBHOOK_SECRET`.

### 2. Backend Setup & Database Migrations

```bash
cd backend
uv venv --python 3.13
uv pip install -e ".[dev]"
uv run alembic upgrade head
```

### 3. Ingest Real GitHub Issues & Train Models

```bash
cd backend
uv run python scripts/ingest_live_github.py --repo tiangolo/fastapi --repo pallets/flask --max-issues 100
uv run python scripts/train_all_models.py
uv run uvicorn app.main:app --reload --port 8000
```

### 4. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

---

## Automated Tests & Quality Checks

```bash
# Backend unit, integration, ML, and E2E tests
cd backend
uv run pytest -v
uv run ruff check app tests scripts
uv run mypy app
uv run bandit -r app -ll

# Frontend typecheck & production bundle
cd ../frontend
npm run lint
npm run build
```

## Docker Compose Deployment

```bash
docker compose up --build -d
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/ready
```

---

## Known Limitations

- Unauthenticated GitHub REST API calls are capped at 60 req/hr per IP; configure `GITHUB_PUBLIC_INGESTION_TOKEN` or user OAuth credentials for multi-repo ingestion.
- Optional `torch` / `transformers` / `sentence-transformers` packages are isolated in the `.[transformers]` extra; CPU-only default installs run Optuna Multi-View and L2-normalized SVD embeddings.
- See [Known Limitations](file:///d:/MaintainerOS/docs/known-limitations.md) for full details.
