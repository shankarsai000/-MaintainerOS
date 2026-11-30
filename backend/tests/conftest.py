"""Shared pytest fixtures and multi-repository GitHub issue test corpus generator."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.core.config import get_settings
from app.db.base import Base
from app.db.repositories.issue_store import upsert_issue_from_payload
from app.db.repositories.repo_store import upsert_repository
from app.db.session import get_engine, reset_engine, session_scope
from app.services.model_registry_service import invalidate_model_cache

CATEGORIES_TEMPLATES: list[tuple[str, str, str, str, int]] = [
    (
        "Bug",
        "bug",
        "Crash when parsing malformed JSON payload in dependency resolver",
        "Traceback (most recent call last):\n```python\njson.loads(raw)\n```\nRaises KeyError on empty payload.",
        18,
    ),
    (
        "Bug",
        "bug",
        "Memory leak in async background task queue under heavy load",
        "Observed RSS growing continuously when webhook worker retries fail with timeout exception.",
        45,
    ),
    (
        "Feature Request",
        "enhancement",
        "Add support for OpenTelemetry trace context propagation",
        "- [ ] Extract traceparent header\n- [ ] Export span attributes\nWould love built-in OTel support.",
        60,
    ),
    (
        "Feature Request",
        "feature-request",
        "Allow configurable webhook retry backoff schedule in YAML",
        "Please add configurable max_retries and exponential delay settings for enterprise deployments.",
        50,
    ),
    (
        "Documentation",
        "documentation",
        "Update PostgreSQL pgvector migration guide in README",
        "The docs page for Docker setup omits the pgvector extension step for custom Postgres instances.",
        6,
    ),
    (
        "Documentation",
        "docs",
        "Clarify OAuth least-privilege scopes in authentication guide",
        "Please document why public_repo and read:user are requested during login.",
        5,
    ),
    (
        "Question",
        "question",
        "How to configure custom model promotion thresholds?",
        "Is there a way to override min_macro_f1 per environment without editing config.yaml?",
        4,
    ),
    (
        "Question",
        "question",
        "Why does duplicate retrieval require minimum similarity score?",
        "Trying to understand how cosine similarity threshold filters candidate issues.",
        3,
    ),
    (
        "Support",
        "support",
        "Help troubleshooting Alembic migration error on Windows Python 3.13",
        "Getting OperationalError when running alembic upgrade head in local virtualenv.",
        10,
    ),
    (
        "Support",
        "help",
        "Assistance configuring reverse proxy headers for GitHub OAuth callback",
        "Need help setting X-Forwarded-Proto behind nginx so redirect_uri matches.",
        12,
    ),
    (
        "Other",
        "chore",
        "Bump ruff and mypy versions in CI workflow",
        "Routine maintenance update for static analysis tooling in GitHub Actions.",
        8,
    ),
    (
        "Other",
        "triage",
        "Consolidate repository health metric aggregation helpers",
        "Internal cleanup for daily and weekly bucket boundaries.",
        25,
    ),
]


def build_test_github_corpus(reference_now: datetime | None = None) -> dict[str, list[dict[str, Any]]]:
    """Generate realistic multi-repo GitHub API issue payloads for isolated testing."""
    now = reference_now or datetime(2026, 11, 15, 12, 0, 0, tzinfo=UTC)
    repos = {
        "tiangolo/fastapi": 160919119,
        "pallets/flask": 596892,
    }
    corpus: dict[str, list[dict[str, Any]]] = {k: [] for k in repos}

    issue_id_counter = 900_000
    for repo_idx, (full_name, _repo_id) in enumerate(repos.items()):
        for idx in range(60):
            cat, gh_label, title_base, body_base, base_days_to_close = CATEGORIES_TEMPLATES[
                idx % len(CATEGORIES_TEMPLATES)
            ]
            # Spread across 22 weeks; final 4 issues are < 15 days old (incomplete observation window!)
            if idx >= 56:
                age_days = 5 + (idx - 56) * 2
            else:
                age_days = 160 - (idx * 2) - (repo_idx * 3)

            created_at = now - timedelta(days=age_days, hours=(idx % 12))
            # Make complex/bug/feature issues occasionally exceed 30d so both classes (0 and 1) are well represented
            is_slow = (idx % 3 == 0) or (cat in {"Bug", "Feature Request"} and idx % 2 == 0)
            if idx >= 56:
                state = "open"
                closed_at = None
            elif is_slow:
                if idx % 6 == 0:
                    state = "open"
                    closed_at = None
                else:
                    state = "closed"
                    closed_at = created_at + timedelta(days=38 + (idx % 18))
            else:
                state = "closed"
                closed_at = created_at + timedelta(days=max(1, min(20, base_days_to_close // 2)))

            issue_id_counter += 1
            # Create intentional semantic duplicate cluster for testing retrieval
            suffix = f"(case #{idx % 6})" if idx % 5 != 0 else "(duplicate report variant)"
            corpus[full_name].append(
                {
                    "id": issue_id_counter,
                    "number": idx + 1,
                    "title": f"{title_base} {suffix}",
                    "body": f"{body_base}\n\nEnvironment: repo={full_name}, build={100 + idx}",
                    "state": state,
                    "user": {"login": f"contrib_{idx % 8}"},
                    "author_association": "MEMBER" if idx % 5 == 0 else ("CONTRIBUTOR" if idx % 2 == 0 else "NONE"),
                    "labels": [{"name": gh_label}],
                    "comments": idx % 4,
                    "html_url": f"https://github.com/{full_name}/issues/{idx + 1}",
                    "created_at": created_at.isoformat(),
                    "updated_at": (closed_at or created_at + timedelta(days=2)).isoformat(),
                    "closed_at": closed_at.isoformat() if closed_at else None,
                }
            )
    return corpus


def seed_database_with_corpus(reference_now: datetime | None = None) -> dict[str, str]:
    corpus = build_test_github_corpus(reference_now=reference_now)
    repo_ids: dict[str, str] = {}
    with session_scope() as db:
        for idx, (full_name, issues) in enumerate(corpus.items()):
            owner, name = full_name.split("/", 1)
            repo = upsert_repository(
                db,
                github_repo_id=5000 + idx,
                owner=owner,
                name=name,
                full_name=full_name,
                description=f"Test fixture repository {full_name}",
                language="Python",
                stars_count=10000 + idx * 500,
                open_issues_count=sum(1 for i in issues if i["state"] == "open"),
            )
            repo_ids[full_name] = repo.id
            for payload in issues:
                upsert_issue_from_payload(
                    db,
                    repository_id=repo.id,
                    payload=payload,
                    snapshot_type="historical_backfill",
                    is_historical_backfill=True,
                )
    return repo_ids


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide an isolated SQLite DB, MLflow DB, and artifact directory per test."""
    db_path = tmp_path / "test_maintaineros.db"
    mlflow_db = tmp_path / "test_mlflow.db"
    art_dir = tmp_path / "artifacts"
    mlart_dir = tmp_path / "mlartifacts"
    art_dir.mkdir(parents=True, exist_ok=True)
    mlart_dir.mkdir(parents=True, exist_ok=True)

    settings = get_settings()
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setattr(settings, "mlflow_tracking_uri", f"sqlite:///{mlflow_db.as_posix()}")
    monkeypatch.setattr(settings, "model_artifact_dir", str(art_dir))
    monkeypatch.setattr(settings, "mlflow_artifact_root", str(mlart_dir))
    monkeypatch.setattr(settings, "github_webhook_secret", "test_webhook_secret_12345")
    monkeypatch.setattr(settings, "secret_key", "test_secret_key_for_jwt_and_fernet_0123456789")

    invalidate_model_cache()
    reset_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(bind=get_engine())
    yield tmp_path
    invalidate_model_cache()
