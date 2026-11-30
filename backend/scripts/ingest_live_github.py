"""CLI script to ingest real historical issues from public GitHub repositories via REST API."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.logging import configure_logging, get_logger
from app.db.session import session_scope
from app.integrations.github.client import GitHubClient, GitHubRateLimitError
from app.services.sync_service import connect_repository_from_github, run_repository_sync

logger = get_logger(__name__)

DEFAULT_PUBLIC_REPOS = [
    ("tiangolo", "fastapi"),
    ("pallets", "flask"),
    ("pydantic", "pydantic"),
]


def ingest_repos(repos: list[tuple[str, str]], max_issues: int = 100) -> dict[str, dict]:
    client = GitHubClient()
    summary: dict[str, dict] = {}
    with session_scope() as db:
        for owner, name in repos:
            full = f"{owner}/{name}"
            try:
                repo = connect_repository_from_github(db, owner=owner, name=name, github_client=client)
                job = run_repository_sync(
                    db,
                    repository_id=repo.id,
                    github_client=client,
                    max_issues=max_issues,
                    sync_comments=False,
                )
                summary[full] = {
                    "status": job.status,
                    "issues_fetched": job.issues_fetched,
                    "issues_created": job.issues_created,
                    "issues_updated": job.issues_updated,
                    "rate_limit_remaining": client.last_rate_limit_remaining,
                }
                logger.info("Synced %s: %s", full, summary[full])
            except GitHubRateLimitError as exc:
                logger.warning("GitHub rate limit reached while syncing %s: %s", full, exc.message)
                summary[full] = {"status": "rate_limited", "error": exc.message}
                break
            except Exception as exc:
                logger.error("Failed syncing %s: %s", full, exc)
                summary[full] = {"status": "error", "error": str(exc)}
    return summary


if __name__ == "__main__":
    configure_logging("INFO")
    parser = argparse.ArgumentParser(description="Ingest real GitHub repositories into MaintainerOS.")
    parser.add_argument(
        "--repo",
        action="append",
        help="Repository in owner/name format (repeatable). Defaults to fastapi/fastapi, pallets/flask, pydantic/pydantic.",
    )
    parser.add_argument("--max-issues", type=int, default=100)
    args = parser.parse_args()

    targets: list[tuple[str, str]] = []
    if args.repo:
        for item in args.repo:
            if "/" not in item:
                raise SystemExit(f"Invalid repo format '{item}', expected owner/name")
            o, n = item.split("/", 1)
            targets.append((o.strip(), n.strip()))
    else:
        targets = DEFAULT_PUBLIC_REPOS

    result = ingest_repos(targets, max_issues=args.max_issues)
    print(result)
