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
