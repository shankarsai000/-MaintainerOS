# MaintainerOS — Development Guide

## Prerequisites
- Python 3.12+ (tested on Python 3.13.12 with `uv`)
- Node.js 22+ & npm 10+

## Backend Setup
```bash
cd backend
uv venv --python 3.13
uv pip install -e ".[dev]"
uv run alembic upgrade head
```

## Ingesting Real GitHub Data & Training Models
1. Set `GITHUB_PUBLIC_INGESTION_TOKEN` (recommended to avoid GitHub's 60 req/hr unauthenticated IP rate limit) in `.env`.
2. Ingest repositories:
   ```bash
   uv run python scripts/ingest_live_github.py --repo tiangolo/fastapi --repo pallets/flask --max-issues 100
   ```
3. Train, tune (Optuna), track (MLflow), and promote models:
   ```bash
   uv run python scripts/train_all_models.py
   ```
4. Start FastAPI dev server:
   ```bash
   uv run uvicorn app.main:app --reload --port 8000
   ```

## Frontend Setup
```bash
cd frontend
npm install
npm run dev
```

## Automated Quality & Testing Commands
```bash
cd backend
uv run pytest -v
uv run ruff check app tests scripts
uv run mypy app
uv run bandit -r app -ll

cd ../frontend
npm run lint
npm run build
```
