# MaintainerOS — Monitoring & Reliability

## Operational Indicators (SLIs)
- **Request Throughput & Error Rate**: Tracked in `maintaineros_http_requests_total` and `maintaineros_http_errors_total` (`GET /metrics` and `GET /api/v1/monitoring/overview`).
- **p95 Latency**: Computed continuously via `RuntimeTelemetry` sliding window and `maintaineros_http_latency_ms` histogram.
- **Worker Queue Depth & Failures**: Exposed via `get_queue_stats()` (`queue_depth`, `worker_failures`) in `/api/v1/monitoring/overview`.
- **Health & Readiness**: `GET /health` (liveness) and `GET /ready` (DB connectivity + active production model verification).

## ML Telemetry & Drift Differentiation (`GET /api/v1/monitoring/drift`)
MaintainerOS explicitly separates four distinct monitoring signals:

1. **Data Drift (`PSI`)**: Compares earlier 50% vs. latest 50% feature snapshots (`title_length`, `body_length`, `repo_open_backlog_at_t0`) against `DRIFT_PSI_THRESHOLD` (default `0.25`). Input drift does **not** automatically imply accuracy degradation.
2. **Prediction Drift (`KS Two-Sample Test`)**: Compares risk probabilities and classifier confidence scores across windows (`DRIFT_KS_PVALUE_THRESHOLD`, default `0.05`).
3. **Concept Drift**: Changes in $P(Y \mid X)$ cannot be detected from input features or prediction scores alone; MaintainerOS documents this boundary explicitly.
4. **Realized Performance Degradation**: Evaluated **only** when delayed 30-day ground-truth labels (`compute_unresolved_horizon_label`) or human feedback (`user_feedback`) become available.
