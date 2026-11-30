# MaintainerOS — API Reference

Base URL: `/api/v1` (plus system endpoints at root `/health`, `/ready`, `/metrics`).

## System Endpoints
- `GET /health`: Liveness probe returning service name, version, and UTC timestamp.
- `GET /ready`: Readiness probe verifying database connectivity and reporting active `production` model versions per task.
- `GET /metrics`: Prometheus text exposition metrics (`maintaineros_http_requests_total`, `maintaineros_predictions_total`, `maintaineros_http_latency_ms`, `maintaineros_prediction_latency_ms`).

## Authentication
- `GET /api/v1/auth/me`: Current session status and OAuth configuration flag.
- `POST /api/v1/auth/github`: Initiates GitHub OAuth 2.0 redirect (with signed CSRF state) or authenticates a user-provided least-privilege Personal Access Token via `GET https://api.github.com/user`.
- `GET /api/v1/auth/github/callback`: Validates CSRF state, exchanges OAuth code for token, encrypts token via Fernet, and issues an HttpOnly JWT session cookie.
- `POST /api/v1/auth/logout`: Clears session cookie and logs an audit entry.

## Repositories & Webhooks
- `GET /api/v1/repositories`: Paginated list of connected repositories with ingested issue counts and latest sync job status.
- `POST /api/v1/repositories/connect`: Connects an `owner/name` repository via GitHub REST API and optionally runs immediate historical backfill.
- `GET /api/v1/repositories/{repository_id}`: Repository metadata, sync job history, predicted category breakdown, and latest health snapshot.
- `POST /api/v1/repositories/{repository_id}/sync`: Triggers incremental (`since` cursor) or initial backfill sync.
- `POST /api/v1/webhooks/github`: Verifies `X-Hub-Signature-256`, enforces `X-GitHub-Delivery` idempotency, returns `202 Accepted` immediately, and dispatches processing to background workers.

## Issues & ML Intelligence
- `GET /api/v1/repositories/{repository_id}/issues`: Paginated, filterable (`state`, `category`, `risk_level`, `search`) issue listing.
- `GET /api/v1/issues/{issue_id}`: Detailed issue view including immutable snapshots, comments, and provenance note.
- `POST /api/v1/intelligence/classify`: Classifies an issue or text query (`Bug`, `Feature Request`, `Documentation`, `Question`, `Support`, `Other`) with confidence and `needs_review`.
- `POST /api/v1/intelligence/duplicates`: Computes normalized embedding and returns top-$K$ cosine-similar historical candidates with human-review disclaimer.
- `POST /api/v1/intelligence/risk`: Extracts leak-free point-in-time features, computes unresolved risk probability, and generates local + global SHAP attributions.
- `GET /api/v1/issues/{issue_id}/intelligence`: Consolidated bundle across classification, duplicate retrieval, and resolution risk.

## Repository Health, Anomalies, Feedback & Monitoring
- `GET /api/v1/repositories/{repository_id}/health?granularity=weekly|daily`: Time-series health metrics.
- `GET /api/v1/repositories/{repository_id}/anomalies`: Statistical MAD + Isolation Forest + VAE anomaly records.
- `POST /api/v1/anomalies/{anomaly_id}/acknowledge`: Marks an anomaly alert reviewed.
- `POST /api/v1/feedback` / `GET /api/v1/feedback`: Submit and inspect human corrections and agreement rate.
- `GET /api/v1/monitoring/overview`: Operational SLIs (p95 latency, error rate, queue depth, prediction stats).
- `GET /api/v1/monitoring/models`: Registered `ModelVersion` and `MLExperiment` records.
- `POST /api/v1/monitoring/models/{id}/promote` / `rollback`: Gated promotion and rollback with SHA-256 verification.
- `GET /api/v1/monitoring/drift`: Data drift (PSI), prediction drift (KS test), and delayed ground-truth / human-feedback performance.
