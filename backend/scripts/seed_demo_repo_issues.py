"""CLI script to push diverse sample MaintainerOS issues into a user-specified GitHub repository (without pushing code)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.logging import configure_logging
from app.core.security import decrypt_secret
from app.db.models.entities import User
from app.db.session import session_scope
from app.integrations.github.client import GitHubClient, parse_github_repo_input
from app.services.demo_seeder_service import seed_repository_with_sample_issues


def resolve_write_token(owner: str) -> tuple[str | None, str | None]:
    env_tok = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN") or os.getenv("GITHUB_PUBLIC_INGESTION_TOKEN")
    if env_tok and env_tok.strip():
        return env_tok.strip(), None
    with session_scope() as db:
        user = db.query(User).filter(User.username == owner).first()
        if user and user.encrypted_access_token:
            try:
                return decrypt_secret(user.encrypted_access_token), user.id
            except Exception:
                return None, user.id
    return None, None


if __name__ == "__main__":
    configure_logging("INFO")
    parser = argparse.ArgumentParser(
        description="Populate a GitHub repository with 20 diverse sample issues for MaintainerOS testing."
    )
    parser.add_argument("--repo", required=True, help="Target GitHub repository URL or owner/name")
    args = parser.parse_args()

    owner, name = parse_github_repo_input(args.repo)
    token, user_id = resolve_write_token(owner)
    if not token:
        raise SystemExit(
            f"No GitHub write token found for '{owner}/{name}'. "
            "Set $env:GITHUB_TOKEN='ghp_...' (with Issues Read/Write permission) or sign in via /auth first."
        )

    client = GitHubClient(access_token=token)
    with session_scope() as db:
        result = seed_repository_with_sample_issues(
            db,
            owner=owner,
            name=name,
            github_client=client,
            user_id=user_id,
        )
    print(json.dumps(result, indent=2, default=str))
