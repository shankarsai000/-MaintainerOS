"""In-memory sliding-window rate limiter middleware (Redis-optional)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response


class SlidingWindowRateLimiter(BaseHTTPMiddleware):
    """Enforces per-client IP sliding-window rate limits for API protection."""

    def __init__(self, app, requests_per_minute: int = 120, exempt_paths: set[str] | None = None) -> None:
        super().__init__(app)
        self.requests_per_minute = max(10, requests_per_minute)
        self.exempt_paths = exempt_paths or {"/health", "/ready", "/metrics", "/docs", "/openapi.json"}
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path in self.exempt_paths:
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        cutoff = now - 60.0

        with self._lock:
            q = self._buckets[client_ip]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.requests_per_minute:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "error": "rate_limit_exceeded",
                        "message": "Too many requests. Please wait before retrying.",
                    },
                    headers={"Retry-After": "60"},
                )
            q.append(now)

        return await call_next(request)
