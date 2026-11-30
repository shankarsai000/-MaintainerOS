"""MLflow experiment tracking wrapper aligned with MaintainerOS database records."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import mlflow

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class MLflowTracker:
    """Manages MLflow tracking URI, experiment creation, and structured run logging."""

    def __init__(self, experiment_name: str) -> None:
        settings = get_settings()
        tracking_uri = settings.mlflow_tracking_uri
        if tracking_uri.startswith("sqlite:///"):
            db_part = tracking_uri.replace("sqlite:///", "", 1)
            if db_part and db_part != ":memory:":
                resolved = settings.resolve_path(db_part)
                resolved.parent.mkdir(parents=True, exist_ok=True)
                tracking_uri = f"sqlite:///{resolved.as_posix()}"

        mlflow.set_tracking_uri(tracking_uri)
        mlflow.set_experiment(experiment_name)
        self.experiment_name = experiment_name

    @contextmanager
    def start_run(
        self,
        *,
        run_name: str,
        dataset_version: str,
        validation_strategy: str,
        random_seed: int,
        params: dict[str, Any],
    ) -> Iterator[dict[str, Any]]:
        t0 = time.perf_counter()
        run_info: dict[str, Any] = {}
        with mlflow.start_run(run_name=run_name) as run:
            mlflow.log_params(
                {
                    "dataset_version": dataset_version,
                    "validation_strategy": validation_strategy,
                    "random_seed": random_seed,
                    **{k: str(v)[:240] for k, v in params.items()},
                }
            )
            run_info["run_id"] = run.info.run_id
            run_info["artifact_uri"] = run.info.artifact_uri
            yield run_info
            duration = time.perf_counter() - t0
            run_info["duration_sec"] = round(duration, 4)
            mlflow.log_metric("training_duration_sec", run_info["duration_sec"])

    @staticmethod
    def log_metrics(metrics: dict[str, float]) -> None:
        clean = {k: float(v) for k, v in metrics.items() if isinstance(v, (int, float))}
        if clean:
            mlflow.log_metrics(clean)

    @staticmethod
    def log_artifact(local_path: str) -> None:
        try:
            mlflow.log_artifact(local_path)
        except Exception as exc:
            logger.warning("Could not log MLflow artifact %s: %s", local_path, exc)
