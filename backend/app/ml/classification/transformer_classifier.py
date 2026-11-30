"""Optional DistilBERT transformer fine-tuning wrapper (enabled when torch+transformers are installed)."""

from __future__ import annotations

from typing import Any


def is_transformer_runtime_available() -> bool:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        return True
    except ImportError:
        return False


def get_transformer_capabilities() -> dict[str, Any]:
    available = is_transformer_runtime_available()
    return {
        "transformer_available": available,
        "recommended_backbone": "distilbert-base-uncased",
        "install_extra": "uv pip install -e '.[transformers]'",
        "notes": (
            "PyTorch/Transformers available for DistilBERT fine-tuning."
            if available
            else "Optional 'transformers' extra not installed in this CPU-only environment; using Optuna multi-view calibrated classifier."
        ),
    }
