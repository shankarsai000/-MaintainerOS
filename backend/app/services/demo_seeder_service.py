"""Service to populate a user-specified demo GitHub repository with diverse sample issues covering all MaintainerOS ML triggers."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import ExternalIntegrationError, ValidationDomainError
from app.integrations.github.client import GitHubClient
from app.services.sync_service import connect_repository_from_github, run_repository_sync
from app.services.workflow_service import execute_repository_onboarding_workflow


def get_demo_issue_scenarios() -> list[dict[str, Any]]:
    """
    20 realistic, diverse issue scenarios designed to exercise every MaintainerOS capability:
      - All 6 classification categories (Bug, Feature Request, Documentation, Question, Support, Other)
      - Low-confidence ambiguous issues to trigger needs_review=True
      - 3 semantic duplicate pairs for cosine retrieval
      - High/medium/low resolution-risk feature profiles for SHAP attributions
      - Lifecycle transitions (comments, closed issues, and a reopened issue)
    """
    return [
        # --- Cluster 1: Bug + Duplicate Pair (Async Worker Memory Leak) ---
        {
            "title": "Bug: Memory leak in async background task queue under retry storm",
            "body": (
                "When upstream GitHub API calls time out repeatedly, worker RSS climbs past 2.4 GB and never frees.\n\n"
                "Traceback (most recent call last):\n"
                "```python\n"
                "File 'app/workers/queue.py', line 48, in _wrapped\n"
                "    _pending_futures.append(future)\n"
                "MemoryError: unable to allocate array\n"
                "```\n\n"
                "Steps to reproduce:\n"
                "- [x] Submit 500 concurrent sync tasks against an unreachable proxy\n"
                "- [x] Observe `psutil` RSS growth every 30 seconds\n"
                "Related context: https://github.com/tiangolo/fastapi/issues/100"
            ),
            "labels": ["bug"],
            "comments": [
                "Confirmed on Python 3.13 with inline ThreadPoolExecutor when exceptions retain frame references.",
                "Adding explicit future cleanup callback on completion reduces peak memory by 70%.",
            ],
            "target_state": "open",
            "reopen_after_close": False,
        },
        {
            "title": "Crash: Background worker thread pool leaks memory during consecutive timeouts",
            "body": (
                "Our worker container gets OOMKilled after a burst of network timeouts.\n"
                "Stack trace shows `_pending_futures` holding references to failed tasks and exception tracebacks:\n"
                "```python\n"
                "Traceback (most recent call last):\n"
                "  File 'app/workers/queue.py', line 40\n"
                "RuntimeError: Task queue exhausted memory\n"
                "```"
            ),
            "labels": ["bug"],
            "comments": ["Looks closely related to the async worker retry leak reported earlier."],
            "target_state": "open",
            "reopen_after_close": False,
        },
        # --- Cluster 2: Bug + Duplicate Pair (OAuth Redirect URI Mismatch) ---
        {
            "title": "OAuth callback fails with redirect_uri mismatch behind Nginx HTTPS proxy",
            "body": (
                "When running MaintainerOS behind TLS termination in Nginx, `GET /api/v1/auth/github/callback` "
                "constructs an `http://` redirect instead of `https://`, causing GitHub OAuth to reject the token exchange.\n"
                "Error: `redirect_uri_mismatch` during `exchange_oauth_code_for_token`."
            ),
            "labels": ["bug"],
            "comments": ["Workaround: set `GITHUB_OAUTH_REDIRECT_URI` explicitly to the HTTPS URL in `.env`."],
            "target_state": "closed",
            "reopen_after_close": False,
        },
        {
            "title": "GitHub OAuth login rejects callback URL when reverse proxy terminates SSL",
            "body": (
                "Users clicking Continue with GitHub OAuth hit an error page stating the redirect_uri does not match "
                "the registered OAuth App callback URL because X-Forwarded-Proto is ignored behind nginx."
            ),
            "labels": ["bug", "help wanted"],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
        # --- Cluster 3: Support / Bug + Duplicate Pair (PostgreSQL pgvector setup) ---
        {
            "title": "Support: pgvector extension missing error during initial Alembic migration",
            "body": (
                "Running `alembic upgrade head` against a fresh PostgreSQL 16 database fails with:\n"
                "`psycopg.errors.UndefinedObject: type \"vector\" does not exist`\n\n"
                "Do we need to run `CREATE EXTENSION IF NOT EXISTS vector;` manually before migrations?"
            ),
            "labels": ["help wanted"],
            "comments": ["Using the `pgvector/pgvector:pg16` image resolves this automatically, or run `CREATE EXTENSION vector;`."],
            "target_state": "closed",
            "reopen_after_close": True,  # Exercises closed -> reopened transition!
        },
        {
            "title": "Help troubleshooting Postgres type 'vector' does not exist on startup",
            "body": (
                "Installed MaintainerOS with an external managed PostgreSQL instance and Alembic failed creating `issue_embeddings` "
                "because the pgvector extension was not enabled yet. Any setup tips?"
            ),
            "labels": ["help wanted"],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
        # --- High-risk complex Bug ---
        {
            "title": "Bug: Race condition in concurrent webhook delivery deduplication under Postgres",
            "body": (
                "When GitHub retries the same `X-GitHub-Delivery` UUID within 15ms across two Gunicorn workers, "
                "both transactions inspect `github_webhook_events` before commit and one raises `IntegrityError`.\n\n"
                "```sql\n"
                "DETAIL: Key (delivery_id)=(a8f9-4c11) already exists.\n"
                "```\n"
                "```python\n"
                "existing = db.scalar(select(GitHubWebhookEvent).where(...))\n"
                "```\n"
                "- [ ] Catch IntegrityError on unique delivery_id constraint\n"
                "- [ ] Return 200 duplicate_ignored safely\n"
                "Reproduced in multi-worker load test https://github.com/encode/uvicorn/issues/1"
            ),
            "labels": ["bug"],
            "comments": ["Needs `ON CONFLICT DO NOTHING` or savepoint handling for concurrent webhook bursts."],
            "target_state": "open",
            "reopen_after_close": False,
        },
        # --- Feature Requests ---
        {
            "title": "Feature: Support OpenTelemetry OTLP trace export for ML inference latency",
            "body": (
                "Add configurable OpenTelemetry exporter settings (`OTEL_EXPORTER_OTLP_ENDPOINT`) so spans for "
                "classification, pgvector cosine retrieval, and SHAP explanation computation appear in Grafana Tempo.\n\n"
                "- [ ] Instrument FastAPI ASGI middleware\n"
                "- [ ] Instrument Celery background tasks\n"
                "- [ ] Document Docker Compose collector configuration"
            ),
            "labels": ["enhancement"],
            "comments": ["Great fit for production observability in Phase 6."],
            "target_state": "open",
            "reopen_after_close": False,
        },
        {
            "title": "Enhancement: Configurable per-repository risk thresholds and Slack/Discord alerts",
            "body": (
                "Allow maintainers to customize `high_risk_threshold` per repository instead of relying solely on the "
                "global `app/ml/config.yaml` value, and optionally emit webhook notifications when a new high-risk bug arrives."
            ),
            "labels": ["enhancement"],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
        {
            "title": "Feature Request: Export SHAP feature attribution summaries as Markdown triage notes",
            "body": (
                "Provide a copy-to-clipboard Markdown summary in the Issue Intelligence pane so maintainers can paste "
                "risk drivers and candidate duplicate links into internal triage reviews without auto-closing issues."
            ),
            "labels": ["enhancement", "good first issue"],
            "comments": [],
            "target_state": "closed",
            "reopen_after_close": False,
        },
        # --- Documentation ---
        {
            "title": "Docs: Clarify least-privilege GitHub token scopes in README",
            "body": (
                "The authentication setup section should explicitly list the minimal fine-grained PAT permissions "
                "(`Metadata: Read-only`, `Issues: Read-only`) needed for read-only repository intelligence."
            ),
            "labels": ["documentation"],
            "comments": ["Updated docs checklist for fine-grained PAT users."],
            "target_state": "closed",
            "reopen_after_close": False,
        },
        {
            "title": "Documentation: Add architecture diagram for MLflow promotion gates and rollback",
            "body": (
                "Please include a step-by-step diagram showing how candidate models are evaluated against `min_macro_f1` "
                "and `min_pr_auc` before promotion, and how SHA-256 verification prevents tampered artifact loading."
            ),
            "labels": ["documentation"],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
        {
            "title": "Docs: Fix typo in compose.yaml environment variable reference",
            "body": (
                "In `docs/deployment.md`, `TOKEN_ENCRYPTION_KEY` generation command is missing quotes on PowerShell."
            ),
            "labels": ["documentation", "good first issue"],
            "comments": [],
            "target_state": "closed",
            "reopen_after_close": False,
        },
        # --- Questions ---
        {
            "title": "Question: How is target leakage prevented in the 30-day resolution risk dataset?",
            "body": (
                "Can someone explain how `leakage_guard.py` handles issues opened fewer than 30 days ago and why "
                "`comments_count` is excluded from `RISK_FEATURE_NAMES`?"
            ),
            "labels": ["question"],
            "comments": ["Open issues younger than 30 days are excluded from supervised risk labels, and post-creation comment counts are blocked."],
            "target_state": "closed",
            "reopen_after_close": False,
        },
        {
            "title": "Question: Why does duplicate retrieval say similarity is not confirmation?",
            "body": (
                "How should maintainers interpret a 78% cosine similarity score in the Duplicate Explorer? "
                "Does MaintainerOS ever auto-close duplicate issues?"
            ),
            "labels": ["question"],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
        {
            "title": "How to interpret PSI vs KS p-value in the Model Monitoring drift tab?",
            "body": (
                "We noticed PSI crossed 0.25 on `body_length` after a template update. Does that automatically mean "
                "classification accuracy dropped?"
            ),
            "labels": ["question"],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
        # --- Support ---
        {
            "title": "Support: Windows uv virtual environment fails to build psycopg without binary wheel",
            "body": (
                "Running `pip install psycopg` on Windows complains about missing `pg_config`. "
                "Should we use `psycopg[binary]` as listed in `pyproject.toml`?"
            ),
            "labels": ["help wanted"],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
        # --- Other / Maintenance ---
        {
            "title": "Chore: Upgrade scikit-learn, lightgbm, and ruff dependencies in CI",
            "body": (
                "Routine dependency bump to keep static analysis (`ruff`, `mypy`, `bandit`) and ML wheels aligned with Python 3.13."
            ),
            "labels": ["good first issue"],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
        # --- Ambiguous / Low-Confidence Issues (Designed to trigger needs_review=True) ---
        {
            "title": "Unexpected behavior after yesterday's sync",
            "body": "Things looked different on the dashboard after syncing. Not sure if it is a config issue or bug.",
            "labels": [],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
        {
            "title": "Follow-up on item from triage meeting",
            "body": "Checking status and next steps for the pending repository item.",
            "labels": [],
            "comments": [],
            "target_state": "open",
            "reopen_after_close": False,
        },
    ]


def seed_repository_with_sample_issues(
    db: Session,
    *,
    owner: str,
    name: str,
    github_client: GitHubClient,
    user_id: str | None = None,
) -> dict[str, Any]:
    """
    Push diverse sample issues (without pushing any code) into the target GitHub repository,
    apply realistic comments and open/closed/reopened transitions, then sync and run the full ML workflow.
    Idempotent by issue title so re-running does not create duplicate scenario sets.
    """
    repo_meta = github_client.get_repository(owner, name)
    if not repo_meta.get("has_issues", True):
        raise ValidationDomainError(f"Issues are disabled on repository '{owner}/{name}'. Enable Issues in GitHub settings.")

    existing = github_client.list_issues(owner, name, state="all", max_items=200, include_pull_requests=False)
    existing_by_title = {str(item.get("title") or "").strip().lower(): item for item in existing}

    scenarios = get_demo_issue_scenarios()
    created_numbers: list[int] = []
    skipped_existing = 0
    comments_added = 0
    closed_count = 0
    reopened_count = 0

    for sc in scenarios:
        title_key = sc["title"].strip().lower()
        if title_key in existing_by_title:
            skipped_existing += 1
            continue

        try:
            created = github_client.create_issue(
                owner,
                name,
                title=sc["title"],
                body=sc["body"],
                labels=sc.get("labels") or None,
            )
        except ExternalIntegrationError as exc:
            # Retry without labels if token lacks label creation permission
            if sc.get("labels") and exc.status_code in (403, 422, 502):
                created = github_client.create_issue(owner, name, title=sc["title"], body=sc["body"], labels=None)
            else:
                raise

        issue_num = int(created["number"])
        created_numbers.append(issue_num)

        for comment_body in sc.get("comments", []):
            github_client.create_issue_comment(owner, name, issue_num, body=comment_body)
            comments_added += 1

        if sc.get("reopen_after_close"):
            github_client.update_issue(owner, name, issue_num, state="closed")
            github_client.update_issue(owner, name, issue_num, state="open")
            reopened_count += 1
        elif sc.get("target_state") == "closed":
            github_client.update_issue(owner, name, issue_num, state="closed")
            closed_count += 1

    # Connect repository, sync all newly created issues + comments, and run full ML workflow
    repo = connect_repository_from_github(
        db,
        owner=owner,
        name=name,
        github_client=github_client,
        user_id=user_id,
    )
    sync_job = run_repository_sync(
        db,
        repository_id=repo.id,
        github_client=github_client,
        max_issues=100,
        sync_comments=True,
        full_resync=True,
    )
    workflow_summary = execute_repository_onboarding_workflow(db, repo.id, max_issues_to_analyze=50)

    return {
        "repository_id": repo.id,
        "full_name": repo.full_name,
        "issues_created_on_github": len(created_numbers),
        "created_issue_numbers": created_numbers,
        "skipped_existing": skipped_existing,
        "comments_added": comments_added,
        "closed_count": closed_count,
        "reopened_count": reopened_count,
        "sync_job_id": sync_job.id,
        "issues_synced": sync_job.issues_fetched,
        "workflow_summary": workflow_summary,
    }
