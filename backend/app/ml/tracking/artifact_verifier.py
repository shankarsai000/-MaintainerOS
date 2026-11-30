"""Trusted model artifact verification using SHA-256 digests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib

from app.core.exceptions import ModelUnavailableError
from app.core.security import compute_sha256_file


def save_verified_artifact(artifact: Any, path: Path) -> tuple[str, str]:
    """Serialize artifact and return (resolved_path_str, sha256_digest)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, path)
    digest = compute_sha256_file(str(path))
    return str(path.resolve()), digest


def load_verified_artifact(path_str: str, expected_sha256: str, model_name: str) -> Any:
    """Verify SHA-256 digest before loading any serialized model artifact."""
    path = Path(path_str)
    if not path.exists():
        raise ModelUnavailableError(model_name)
    actual_sha = compute_sha256_file(str(path))
    if expected_sha256 and actual_sha != expected_sha256:
        raise SecurityError(
            f"Artifact integrity check failed for {model_name}: expected {expected_sha256}, got {actual_sha}"
        )
    return joblib.load(path)


class SecurityError(RuntimeError):
    """Raised when a model artifact fails cryptographic integrity verification."""
    pass
