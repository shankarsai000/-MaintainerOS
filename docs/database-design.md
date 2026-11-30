# MaintainerOS — Database Design

MaintainerOS manages **18 normalized relational entities** using SQLAlchemy 2.0 and Alembic migrations (`backend/app/db/migrations/versions/`). Vector embeddings use `EmbeddingVectorType`, mapping seamlessly to `pgvector.Vector(384)` on PostgreSQL and JSON float arrays on SQLite.

## Entity Relationship Diagram

```mermaid
erDiagram
    users ||--o{ github_installations : owns
    users ||--o{ repositories : connects
    users ||--o{ user_feedback : submits
    users ||--o{ audit_logs : performs
    organizations ||--o{ github_installations : hosts
    github_installations ||--o{ repositories : authorizes

    repositories ||--o{ repository_sync_jobs : schedules
    repositories ||--o{ issues : contains
    repositories ||--o{ repository_health_metrics : aggregates
    repositories ||--o{ anomalies : triggers

    issues ||--o{ issue_snapshots : preserves
    issues ||--o{ issue_comments : has
    issues ||--o| issue_embeddings : indexes
    issues ||--o{ predictions : receives
    issues ||--o{ user_feedback : reviewed_by

    ml_experiments ||--o{ model_versions : produces
    model_versions ||--o{ issue_embeddings : encodes
    model_versions ||--o{ predictions : generates
    model_versions ||--o{ prediction_explanations : attributes
    model_versions ||--o{ anomalies : scores

    predictions ||--o| prediction_explanations : explained_by
    predictions ||--o{ user_feedback : evaluated_by
    repository_health_metrics ||--o{ anomalies : flagged_in
```

## Key Data Integrity & Provenance Rules

- **Immutable Snapshots (`issue_snapshots`)**: First-seen payloads and edit/state-change events are preserved separately from mutable `issues` rows to audit historical mutations.
- **Webhook Idempotency (`github_webhook_events`)**: Enforces a unique index on `delivery_id` (`X-GitHub-Delivery`) to prevent duplicate event processing.
- **Model Lineage (`predictions`)**: Every prediction stores `model_version_id`, `feature_snapshot_json`, `confidence_score`, and `latency_ms` for drift analysis and reproducibility.
