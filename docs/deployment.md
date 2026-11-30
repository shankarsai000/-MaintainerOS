# MaintainerOS — Deployment Guide

## 1. Prerequisites
- Docker & Docker Compose v2 (`docker compose`)
- PostgreSQL 16 with `pgvector` extension (included in `compose.yaml` via `pgvector/pgvector:pg16`)
- Redis 7+ (included in `compose.yaml` for Celery async workers)
- GitHub OAuth App credentials (`GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`) and Webhook secret (`GITHUB_WEBHOOK_SECRET`)

## 2. Environment Configuration
Copy `.env.example` to `.env` and populate production secrets:
- `SECRET_KEY`: 48+ byte URL-safe random secret
- `TOKEN_ENCRYPTION_KEY`: Fernet key generated with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- `DATABASE_URL`: `postgresql+psycopg://<user>:<password>@postgres:5432/maintaineros`
- `GITHUB_WEBHOOK_SECRET`: matching secret configured in your GitHub App / Repository Webhook settings
- `SECURE_COOKIES=true` (when served behind HTTPS)

## 3. Local Containerized Deployment
```bash
docker compose up --build -d
```
Verify readiness and active production models:
```bash
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/ready
```

## 4. Cloud CD Workflow (`.github/workflows/cd.yml`)
- Triggered on `v*.*.*` git tags or manual `workflow_dispatch` (`staging` / `production`).
- Uses `permissions: id-token: write` for OIDC / Workload Identity Federation without static cloud keys in the repository.
- Builds immutable container images tagged by commit SHA and outputs exact `sha256` image digests for deployment.
- **Rollback Strategy**: Re-deploy the previous immutable `sha256` container image digest; for ML model rollback, invoke `POST /api/v1/monitoring/models/{previous_version_id}/rollback` without rebuilding containers.
