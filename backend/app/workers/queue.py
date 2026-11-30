"""Asynchronous task dispatcher supporting inline ThreadPoolExecutor or Celery/Redis."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="maintaineros-worker")
_pending_futures: list[Future[Any]] = []
_worker_failures: int = 0


def _prune_futures() -> None:
    global _pending_futures
    _pending_futures = [f for f in _pending_futures if not f.done()]


def get_queue_stats() -> dict[str, int]:
    _prune_futures()
    return {
        "queue_depth": len(_pending_futures),
        "worker_failures": _worker_failures,
    }


def submit_background_task(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> str:
    """Dispatch task to Celery when configured, otherwise run asynchronously in worker thread pool."""
    settings = get_settings()
    if settings.worker_mode == "celery" and settings.celery_broker_url:
        try:
            from app.workers.tasks import celery_app

            task_name = getattr(fn, "__name__", "task")
            res = celery_app.send_task(f"app.workers.tasks.{task_name}", args=args, kwargs=kwargs)
            return str(res.id)
        except Exception as exc:
            logger.warning("Celery dispatch unavailable (%s); falling back to thread worker.", exc)

    def _wrapped() -> Any:
        global _worker_failures
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            _worker_failures += 1
            logger.exception("Background worker task failed: %s", exc, exc_info=exc)
            raise

    future = _executor.submit(_wrapped)
    _prune_futures()
    _pending_futures.append(future)
    return f"inline-{id(future)}"
