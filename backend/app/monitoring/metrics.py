"""Prometheus-compatible application & ML telemetry metrics."""

from __future__ import annotations

import threading
import time
from collections import deque

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "maintaineros_http_requests_total",
    "Total HTTP requests served",
    ["method", "path", "status_code"],
)
HTTP_REQUEST_ERRORS_TOTAL = Counter(
    "maintaineros_http_errors_total",
    "Total 5xx HTTP errors",
    ["path"],
)
HTTP_LATENCY_MS = Histogram(
    "maintaineros_http_latency_ms",
    "HTTP request latency in milliseconds",
    buckets=(5, 10, 25, 50, 100, 250, 500, 1000, 2500),
)
PREDICTIONS_TOTAL = Counter(
    "maintaineros_predictions_total",
    "Total ML predictions executed",
    ["prediction_type", "model_version"],
)
PREDICTION_LATENCY_MS = Histogram(
    "maintaineros_prediction_latency_ms",
    "ML prediction latency in milliseconds",
    ["prediction_type"],
    buckets=(1, 5, 10, 25, 50, 100, 250, 500, 1000),
)
QUEUE_DEPTH_GAUGE = Gauge("maintaineros_worker_queue_depth", "Pending background tasks")


class RuntimeTelemetry:
    """Thread-safe ring buffer for p95 latency and request error-rate reporting."""

    def __init__(self, max_samples: int = 1000) -> None:
        self._lock = threading.Lock()
        self._latencies: deque[float] = deque(maxlen=max_samples)
        self._total_requests = 0
        self._error_requests = 0
        self._start_time = time.time()

    def record_request(self, method: str, path: str, status_code: int, latency_ms: float) -> None:
        HTTP_REQUESTS_TOTAL.labels(method=method, path=path, status_code=str(status_code)).inc()
        HTTP_LATENCY_MS.observe(latency_ms)
        if status_code >= 500:
            HTTP_REQUEST_ERRORS_TOTAL.labels(path=path).inc()

        with self._lock:
            self._total_requests += 1
            if status_code >= 500:
                self._error_requests += 1
            self._latencies.append(latency_ms)

    def snapshot(self) -> dict[str, float | int]:
        with self._lock:
            total = self._total_requests
            errs = self._error_requests
            lats = sorted(self._latencies)
        p95 = 0.0
        if lats:
            idx = min(len(lats) - 1, int(0.95 * len(lats)))
            p95 = float(lats[idx])
        err_rate = (errs / total) if total > 0 else 0.0
        return {
            "total_requests": total,
            "error_rate": round(err_rate, 4),
            "p95_latency_ms": round(p95, 2),
            "uptime_seconds": round(time.time() - self._start_time, 1),
        }


telemetry = RuntimeTelemetry()


def export_prometheus_metrics() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
