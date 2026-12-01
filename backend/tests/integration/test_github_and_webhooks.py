"""Integration tests for GitHub REST client pagination, rate limits, retries, and webhook idempotency."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.models.entities import GitHubWebhookEvent, Issue
from app.db.session import session_scope
from app.integrations.github.client import GitHubClient, GitHubRateLimitError
from app.main import app
from app.services.sync_service import connect_repository_from_github, run_repository_sync


def test_github_client_pagination_and_retry(isolated_env) -> None:
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/octo/demo":
            return httpx.Response(
                200,
                json={
                    "id": 777,
                    "name": "demo",
                    "full_name": "octo/demo",
                    "owner": {"login": "octo"},
                    "description": "Demo repo",
                    "default_branch": "main",
                    "language": "Python",
                    "stargazers_count": 42,
                    "open_issues_count": 2,
                    "private": False,
                },
                headers={"X-RateLimit-Remaining": "59"},
            )
        if request.url.path == "/repos/octo/demo/issues":
            page = request.url.params.get("page")
            if page is None:
                attempts["count"] += 1
                if attempts["count"] == 1:
                    return httpx.Response(502, text="Upstream transient error")
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": 1001,
                            "number": 1,
                            "title": "First paginated issue",
                            "body": "Body 1",
                            "state": "open",
                            "user": {"login": "alice"},
                            "author_association": "CONTRIBUTOR",
                            "labels": [{"name": "bug"}],
                            "comments": 0,
                            "created_at": "2026-10-01T10:00:00Z",
                            "updated_at": "2026-10-01T10:00:00Z",
                        }
                    ],
                    headers={"Link": '<https://api.github.com/repos/octo/demo/issues?page=2>; rel="next"'},
                )
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 1002,
                        "number": 2,
                        "title": "Second paginated issue",
                        "body": "Body 2",
                        "state": "closed",
                        "user": {"login": "bob"},
                        "author_association": "NONE",
                        "labels": [{"name": "docs"}],
                        "comments": 0,
                        "created_at": "2026-10-02T10:00:00Z",
                        "updated_at": "2026-10-03T10:00:00Z",
                        "closed_at": "2026-10-03T10:00:00Z",
                    }
                ],
            )
        if request.url.path == "/repos/octo/demo/pulls":
            return httpx.Response(200, json=[])
        return httpx.Response(404, json={"message": "Not Found"})

    transport = httpx.MockTransport(handler)
    client = GitHubClient(transport=transport)

    with session_scope() as db:
        repo = connect_repository_from_github(db, owner="octo", name="demo", github_client=client)
        job = run_repository_sync(db, repository_id=repo.id, github_client=client, max_issues=50)
        assert job.status == "completed"
        assert job.issues_fetched == 2
        assert job.issues_created == 2
        assert attempts["count"] == 2  # Retried after 502!


def test_github_client_raises_on_rate_limit(isolated_env) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"message": "API rate limit exceeded"},
            headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1800000000"},
        )

    client = GitHubClient(transport=httpx.MockTransport(handler))
    with pytest.raises(GitHubRateLimitError):
        client.get_repository("tiangolo", "fastapi")


def test_webhook_signature_rejection_and_idempotency(isolated_env) -> None:
    settings = get_settings()
    client = TestClient(app)

    payload = {
        "action": "opened",
        "repository": {"full_name": "octo/demo"},
        "issue": {
            "id": 999001,
            "number": 99,
            "title": "Webhook created issue",
            "body": "Crash on webhook",
            "state": "open",
            "user": {"login": "tester"},
            "labels": [{"name": "bug"}],
            "comments": 0,
            "created_at": "2026-11-10T10:00:00Z",
            "updated_at": "2026-11-10T10:00:00Z",
        },
    }
    raw = json.dumps(payload).encode("utf-8")
    sig = "sha256=" + hmac.new(settings.github_webhook_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()

    # 1. Invalid signature rejected with 401
    bad_resp = client.post(
        "/api/v1/webhooks/github",
        content=raw,
        headers={
            "X-GitHub-Event": "issues",
            "X-GitHub-Delivery": "deliv-invalid-1",
            "X-Hub-Signature-256": "sha256=invalid",
        },
    )
    assert bad_resp.status_code == 401

    # 2. Valid signature accepted (202)
    ok_resp = client.post(
        "/api/v1/webhooks/github",
        content=raw,
        headers={
            "X-GitHub-Event": "issues",
            "X-GitHub-Delivery": "deliv-valid-1",
            "X-Hub-Signature-256": sig,
        },
    )
    assert ok_resp.status_code == 202
    assert ok_resp.json()["status"] == "accepted"

    # 3. Duplicate delivery id returns 200 duplicate_ignored (idempotent)
    dup_resp = client.post(
        "/api/v1/webhooks/github",
        content=raw,
        headers={
            "X-GitHub-Event": "issues",
            "X-GitHub-Delivery": "deliv-valid-1",
            "X-Hub-Signature-256": sig,
        },
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["status"] == "duplicate_ignored"

    with session_scope() as db:
        events = db.query(GitHubWebhookEvent).filter(GitHubWebhookEvent.delivery_id == "deliv-valid-1").all()
        assert len(events) == 1
        assert db.query(Issue).count() == 0  # Repository not connected, safely ignored


def test_repo_url_parser_and_account_ownership_workflow(isolated_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.exceptions import ValidationDomainError
    from app.core.security import create_access_token, encrypt_secret
    from app.db.repositories.repo_store import get_or_create_user
    from app.integrations.github.client import parse_github_repo_input

    assert parse_github_repo_input("https://github.com/alice/my-repo") == ("alice", "my-repo")
    assert parse_github_repo_input("https://github.com/alice/my-repo.git") == ("alice", "my-repo")
    assert parse_github_repo_input("git@github.com:alice/my-repo.git") == ("alice", "my-repo")
    assert parse_github_repo_input("alice/my-repo") == ("alice", "my-repo")
    with pytest.raises(ValidationDomainError):
        parse_github_repo_input("https://gitlab.com/alice/my-repo")

    def fake_get_repo(self, owner: str, name: str) -> dict:
        return {
            "id": 9001 if owner == "alice" else 9002,
            "name": name,
            "full_name": f"{owner}/{name}",
            "owner": {"login": owner},
            "description": "Test owned repo",
            "default_branch": "main",
            "language": "Python",
            "stargazers_count": 10,
            "open_issues_count": 2,
            "private": False,
            "permissions": {"admin": owner == "alice", "push": owner == "alice"},
        }

    def fake_list_issues(self, owner: str, name: str, **kwargs) -> list[dict]:
        return [
            {
                "id": 8801,
                "number": 1,
                "title": "Bug: crash when loading config",
                "body": "Traceback when parsing yaml",
                "state": "open",
                "user": {"login": "alice"},
                "author_association": "OWNER",
                "labels": [{"name": "bug"}],
                "comments": 0,
                "created_at": "2026-10-01T10:00:00Z",
                "updated_at": "2026-10-01T10:00:00Z",
            },
            {
                "id": 8802,
                "number": 2,
                "title": "Docs: update README setup steps",
                "body": "Clarify environment variables",
                "state": "closed",
                "user": {"login": "alice"},
                "author_association": "OWNER",
                "labels": [{"name": "documentation"}],
                "comments": 0,
                "created_at": "2026-10-02T10:00:00Z",
                "updated_at": "2026-10-05T10:00:00Z",
                "closed_at": "2026-10-05T10:00:00Z",
            },
        ]

    monkeypatch.setattr(GitHubClient, "get_repository", fake_get_repo)
    monkeypatch.setattr(GitHubClient, "list_issues", fake_list_issues)
    monkeypatch.setattr(GitHubClient, "list_pull_requests", lambda self, owner, name, **kw: [])

    client = TestClient(app)

    # 1. Unauthenticated ownership check -> 401
    unauth = client.post(
        "/api/v1/repositories/connect",
        json={"repo_url": "https://github.com/alice/my-repo", "verify_account_ownership": True},
    )
    assert unauth.status_code == 401

    # Sign in as @alice
    with session_scope() as db:
        user = get_or_create_user(
            db,
            github_user_id=4242,
            username="alice",
            encrypted_access_token=encrypt_secret("ghp_testtoken123"),
        )
        jwt_token = create_access_token(user.id, extra_claims={"username": "alice"})

    headers = {"Authorization": f"Bearer {jwt_token}"}

    # 2. Foreign repository -> 403 AuthorizationError
    foreign = client.post(
        "/api/v1/repositories/connect",
        headers=headers,
        json={"repo_url": "https://github.com/someone-else/other-repo", "verify_account_ownership": True},
    )
    assert foreign.status_code == 403

    # 3. Owned repository -> 200 + full ML workflow executed automatically!
    owned = client.post(
        "/api/v1/repositories/connect",
        headers=headers,
        json={
            "repo_url": "https://github.com/alice/my-repo",
            "verify_account_ownership": True,
            "run_full_workflow": True,
        },
    )
    assert owned.status_code == 200
    data = owned.json()
    assert data["full_name"] == "alice/my-repo"
    assert data["ownership_verified"] is True
    assert data["workflow_summary"]["models_ready"] is True
    assert data["workflow_summary"]["issues_analyzed"] == 2
    assert data["workflow_summary"]["classifications_created"] == 2
    assert data["workflow_summary"]["embeddings_indexed"] == 2
    assert data["workflow_summary"]["risk_explanations_created"] == 2


def test_seed_demo_issues_endpoint_and_idempotency(isolated_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.security import create_access_token, encrypt_secret
    from app.db.repositories.repo_store import get_or_create_user

    remote_issues: list[dict] = []
    remote_comments: dict[int, list[dict]] = {}
    comment_id_seq = {"n": 100}

    def fake_get_repo(self, owner: str, name: str) -> dict:
        return {
            "id": 7711 if owner == "alice" else 7722,
            "name": name,
            "full_name": f"{owner}/{name}",
            "owner": {"login": owner},
            "description": "Demo issue sandbox",
            "default_branch": "main",
            "language": None,
            "stargazers_count": 0,
            "open_issues_count": sum(1 for i in remote_issues if i["state"] == "open"),
            "private": False,
            "has_issues": True,
            "permissions": {"admin": owner == "alice", "push": owner == "alice"},
        }

    def fake_list_issues(self, owner: str, name: str, **kwargs) -> list[dict]:
        return list(remote_issues)

    def fake_create_issue(self, owner: str, name: str, *, title: str, body: str, labels=None) -> dict:
        num = len(remote_issues) + 1
        item = {
            "id": 50000 + num,
            "number": num,
            "title": title,
            "body": body,
            "state": "open",
            "user": {"login": owner},
            "author_association": "OWNER",
            "labels": [{"name": lbl} for lbl in (labels or [])],
            "comments": 0,
            "html_url": f"https://github.com/{owner}/{name}/issues/{num}",
            "created_at": "2026-11-29T10:00:00Z",
            "updated_at": "2026-11-29T10:00:00Z",
            "closed_at": None,
        }
        remote_issues.append(item)
        return item

    def fake_update_issue(self, owner: str, name: str, issue_number: int, *, state=None, labels=None) -> dict:
        item = remote_issues[issue_number - 1]
        if state:
            item["state"] = state
            item["closed_at"] = "2026-11-29T11:00:00Z" if state == "closed" else None
            item["updated_at"] = "2026-11-29T11:00:00Z"
        return item

    def fake_create_comment(self, owner: str, name: str, issue_number: int, *, body: str) -> dict:
        comment_id_seq["n"] += 1
        c = {
            "id": comment_id_seq["n"],
            "user": {"login": owner},
            "author_association": "OWNER",
            "body": body,
            "created_at": "2026-11-29T10:30:00Z",
            "updated_at": "2026-11-29T10:30:00Z",
        }
        remote_comments.setdefault(issue_number, []).append(c)
        remote_issues[issue_number - 1]["comments"] = len(remote_comments[issue_number])
        return c

    monkeypatch.setattr(GitHubClient, "get_repository", fake_get_repo)
    monkeypatch.setattr(GitHubClient, "list_issues", fake_list_issues)
    monkeypatch.setattr(GitHubClient, "list_pull_requests", lambda self, owner, name, **kw: [])
    monkeypatch.setattr(GitHubClient, "create_issue", fake_create_issue)
    monkeypatch.setattr(GitHubClient, "update_issue", fake_update_issue)
    monkeypatch.setattr(GitHubClient, "create_issue_comment", fake_create_comment)
    monkeypatch.setattr(GitHubClient, "list_issue_comments", lambda self, o, n, num, **kw: remote_comments.get(num, []))

    with session_scope() as db:
        user = get_or_create_user(
            db,
            github_user_id=5555,
            username="alice",
            encrypted_access_token=encrypt_secret("ghp_demo_write_token"),
        )
        jwt_token = create_access_token(user.id, extra_claims={"username": "alice"})

    headers = {"Authorization": f"Bearer {jwt_token}"}
    client = TestClient(app)

    # Foreign repo blocked
    forbidden = client.post(
        "/api/v1/repositories/seed-demo-issues",
        headers=headers,
        json={"repo_url": "https://github.com/other/repo", "verify_account_ownership": True},
    )
    assert forbidden.status_code == 403

    # First run creates all 20 sample issues + runs ML workflow
    res1 = client.post(
        "/api/v1/repositories/seed-demo-issues",
        headers=headers,
        json={"repo_url": "https://github.com/alice/issue", "verify_account_ownership": True},
    )
    assert res1.status_code == 200
    body1 = res1.json()
    assert body1["seed_summary"]["issues_created_on_github"] == 20
    assert body1["seed_summary"]["closed_count"] == 5
    assert body1["seed_summary"]["reopened_count"] == 1
    assert body1["seed_summary"]["comments_added"] == 9
    assert body1["workflow_summary"]["issues_analyzed"] == 20
    assert body1["workflow_summary"]["classifications_created"] == 20
    assert body1["workflow_summary"]["embeddings_indexed"] == 20
    assert body1["workflow_summary"]["risk_explanations_created"] == 20

    # Second run is idempotent (0 new GitHub issues created)
    res2 = client.post(
        "/api/v1/repositories/seed-demo-issues",
        headers=headers,
        json={"repo_url": "https://github.com/alice/issue", "verify_account_ownership": True},
    )
    assert res2.status_code == 200
    body2 = res2.json()
    assert body2["seed_summary"]["issues_created_on_github"] == 0
    assert body2["seed_summary"]["skipped_existing"] == 20


def test_list_issues_formats_since_as_utc_without_microseconds() -> None:
    from datetime import datetime

    captured_params: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_params.append(dict(request.url.params))
        return httpx.Response(200, json=[])

    client = GitHubClient(transport=httpx.MockTransport(handler))
    naive_dt = datetime(2026, 12, 1, 3, 40, 49, 437366)
    client.list_issues("octo", "demo", since=naive_dt)
    assert captured_params[0]["since"] == "2026-12-01T03:40:49Z"


def test_health_metrics_mixed_naive_and_aware_timestamps_idempotent(isolated_env) -> None:
    from datetime import UTC, datetime

    from app.db.repositories.issue_store import upsert_issue_from_payload
    from app.db.repositories.repo_store import upsert_repository
    from app.ml.anomaly.metrics_aggregator import compute_and_persist_health_metrics

    with session_scope() as db:
        repo = upsert_repository(
            db,
            github_repo_id=3131,
            owner="octo",
            name="tz",
            full_name="octo/tz",
        )
        upsert_issue_from_payload(
            db,
            repository_id=repo.id,
            payload={
                "id": 7001,
                "number": 1,
                "title": "Earlier issue",
                "body": "Body",
                "state": "closed",
                "created_at": "2026-11-01T10:00:00Z",
                "updated_at": "2026-11-02T10:00:00Z",
                "closed_at": "2026-11-02T10:00:00Z",
            },
        )
        repo_id = repo.id

    # Second session loads tz-naive Issue from SQLite and adds a tz-aware Issue in the same session
    with session_scope() as db:
        upsert_issue_from_payload(
            db,
            repository_id=repo_id,
            payload={
                "id": 7002,
                "number": 2,
                "title": "Newer issue",
                "body": "Body 2",
                "state": "open",
                "created_at": datetime(2026, 11, 20, 12, 0, tzinfo=UTC).isoformat(),
                "updated_at": datetime(2026, 11, 20, 12, 0, tzinfo=UTC).isoformat(),
            },
        )
        metrics1 = compute_and_persist_health_metrics(db, repo_id, granularity="weekly")
        assert len(metrics1) >= 1

    # Re-run aggregation on persisted metrics (must update idempotently without IntegrityError)
    with session_scope() as db:
        metrics2 = compute_and_persist_health_metrics(db, repo_id, granularity="weekly")
        assert len(metrics2) == len(metrics1)
