"""GitHub REST API v3 client with pagination, rate-limit awareness, and exponential backoff."""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalIntegrationError, ValidationDomainError
from app.core.logging import get_logger

logger = get_logger(__name__)

_GITHUB_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def parse_github_repo_input(
    repo_url: str | None = None,
    owner: str | None = None,
    name: str | None = None,
) -> tuple[str, str]:
    """
    Parse a GitHub repository URL (https://github.com/owner/repo, git@github.com:owner/repo.git)
    or shorthand (owner/repo) or explicit owner + name pair into (owner, name).
    """
    if repo_url and repo_url.strip():
        raw = repo_url.strip()
        if raw.startswith("git@github.com:"):
            path = raw.split(":", 1)[1]
        elif "://" in raw:
            parsed = urlparse(raw)
            host = (parsed.netloc or "").lower()
            if host and "github.com" not in host:
                raise ValidationDomainError(
                    f"Unsupported repository host '{parsed.netloc}'. Please provide a github.com repository URL."
                )
            path = parsed.path
        elif raw.lower().startswith("github.com/"):
            path = raw[len("github.com/") :]
        else:
            path = raw

        parts = [p for p in path.strip("/").split("/") if p]
        if len(parts) < 2:
            raise ValidationDomainError(
                "Invalid GitHub repository link. Expected format: https://github.com/owner/repo or owner/repo."
            )
        parsed_owner = parts[0].strip()
        parsed_name = parts[1].strip()
        if parsed_name.endswith(".git"):
            parsed_name = parsed_name[:-4]
        if not _GITHUB_NAME_RE.match(parsed_owner) or not _GITHUB_NAME_RE.match(parsed_name):
            raise ValidationDomainError("Invalid GitHub owner or repository name in link.")
        return parsed_owner, parsed_name

    if owner and owner.strip() and name and name.strip():
        o, n = owner.strip(), name.strip()
        if n.endswith(".git"):
            n = n[:-4]
        return o, n

    raise ValidationDomainError("Provide either a GitHub repository link (repo_url) or both owner and name.")


class GitHubRateLimitError(ExternalIntegrationError):
    def __init__(self, reset_epoch: int | None = None) -> None:
        msg = "GitHub API rate limit exceeded."
        if reset_epoch:
            msg += f" Resets at unix timestamp {reset_epoch}."
        super().__init__(message=msg, status_code=429)
        self.reset_epoch = reset_epoch


class GitHubClient:
    """Production GitHub REST API v3 adapter with retries, pagination, and rate-limit protection."""

    def __init__(
        self,
        access_token: str | None = None,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.github_api_base_url.rstrip("/")
        self.access_token = access_token or self.settings.github_public_ingestion_token or None
        self.transport = transport
        self.last_rate_limit_remaining: int | None = None
        self.last_rate_limit_reset: int | None = None

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "MaintainerOS/1.0",
        }
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        max_retries: int = 3,
    ) -> httpx.Response:
        url = path_or_url if path_or_url.startswith("http") else f"{self.base_url}{path_or_url}"
        backoff = 1.0
        last_exc: Exception | None = None

        with httpx.Client(timeout=20.0, transport=self.transport) as client:
            for attempt in range(max_retries + 1):
                try:
                    resp = client.request(
                        method,
                        url,
                        params=params,
                        json=json_body,
                        headers=self._headers(),
                    )
                    if "X-RateLimit-Remaining" in resp.headers:
                        self.last_rate_limit_remaining = int(resp.headers["X-RateLimit-Remaining"])
                    if "X-RateLimit-Reset" in resp.headers:
                        self.last_rate_limit_reset = int(resp.headers["X-RateLimit-Reset"])

                    if resp.status_code in (403, 429) and self.last_rate_limit_remaining == 0:
                        raise GitHubRateLimitError(self.last_rate_limit_reset)

                    if resp.status_code >= 500 or resp.status_code == 429:
                        if attempt < max_retries:
                            retry_after = float(resp.headers.get("Retry-After", backoff))
                            time.sleep(min(retry_after, 10.0))
                            backoff *= 2.0
                            continue
                        raise ExternalIntegrationError(
                            f"GitHub API returned {resp.status_code} after retries.",
                            status_code=502,
                        )

                    if resp.status_code == 404:
                        raise ExternalIntegrationError(
                            f"GitHub resource not found at {url}.", status_code=404
                        )
                    if resp.status_code == 401:
                        raise ExternalIntegrationError(
                            "GitHub rejected authentication credentials.", status_code=401
                        )
                    if resp.status_code >= 400:
                        raise ExternalIntegrationError(
                            f"GitHub API error ({resp.status_code}): {resp.text[:250]}",
                            status_code=502,
                        )
                    return resp
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    last_exc = exc
                    if attempt < max_retries:
                        time.sleep(backoff)
                        backoff *= 2.0
                        continue
                    raise ExternalIntegrationError(
                        f"Network failure communicating with GitHub API: {exc}",
                        status_code=502,
                    ) from exc

        raise ExternalIntegrationError(f"GitHub API request failed: {last_exc}")

    @staticmethod
    def _parse_next_link(link_header: str | None) -> str | None:
        if not link_header:
            return None
        for part in link_header.split(","):
            section = part.strip()
            if 'rel="next"' in section:
                url_part = section.split(";")[0].strip()
                if url_part.startswith("<") and url_part.endswith(">"):
                    return url_part[1:-1]
        return None

    def get_authenticated_user(self) -> dict[str, Any]:
        resp = self._request("GET", "/user")
        return dict(resp.json())

    def list_user_repositories(self, *, max_items: int = 50) -> list[dict[str, Any]]:
        """List repositories accessible to the authenticated GitHub user account."""
        resp = self._request(
            "GET",
            "/user/repos",
            params={
                "affiliation": "owner,collaborator,organization_member",
                "sort": "updated",
                "direction": "desc",
                "per_page": min(100, max_items),
            },
        )
        data = resp.json()
        return list(data)[:max_items] if isinstance(data, list) else []

    def get_repository(self, owner: str, name: str) -> dict[str, Any]:
        resp = self._request("GET", f"/repos/{owner}/{name}")
        return dict(resp.json())

    def list_issues(
        self,
        owner: str,
        name: str,
        *,
        state: str = "all",
        since: datetime | None = None,
        max_items: int = 200,
        include_pull_requests: bool = False,
    ) -> list[dict[str, Any]]:
        """Retrieve paginated historical or incremental issues from GitHub."""
        results: list[dict[str, Any]] = []
        next_url: str | None = f"/repos/{owner}/{name}/issues"
        init_params: dict[str, Any] = {
            "state": state,
            "sort": "updated",
            "direction": "desc",
            "per_page": min(100, max_items),
        }
        if since is not None:
            since_utc = since.astimezone(UTC) if since.tzinfo else since.replace(tzinfo=UTC)
            init_params["since"] = since_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        params: dict[str, Any] | None = init_params

        while next_url and len(results) < max_items:
            resp = self._request("GET", next_url, params=params)
            params = None  # Subsequent pagination uses full Link URL
            page_items = resp.json()
            if not isinstance(page_items, list) or not page_items:
                break
            for item in page_items:
                if not include_pull_requests and "pull_request" in item:
                    continue
                results.append(item)
                if len(results) >= max_items:
                    break
            next_url = self._parse_next_link(resp.headers.get("Link"))

        return results

    def list_issue_comments(
        self,
        owner: str,
        name: str,
        issue_number: int,
        *,
        max_items: int = 50,
    ) -> list[dict[str, Any]]:
        resp = self._request(
            "GET",
            f"/repos/{owner}/{name}/issues/{issue_number}/comments",
            params={"per_page": min(100, max_items)},
        )
        data = resp.json()
        return list(data)[:max_items] if isinstance(data, list) else []

    def list_pull_requests(
        self,
        owner: str,
        name: str,
        *,
        state: str = "all",
        max_items: int = 100,
    ) -> list[dict[str, Any]]:
        resp = self._request(
            "GET",
            f"/repos/{owner}/{name}/pulls",
            params={"state": state, "sort": "updated", "direction": "desc", "per_page": min(100, max_items)},
        )
        data = resp.json()
        return list(data)[:max_items] if isinstance(data, list) else []

    def create_issue(
        self,
        owner: str,
        name: str,
        *,
        title: str,
        body: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a real GitHub issue on the target repository."""
        payload: dict[str, Any] = {"title": title, "body": body}
        if labels:
            payload["labels"] = labels
        resp = self._request("POST", f"/repos/{owner}/{name}/issues", json_body=payload)
        return dict(resp.json())

    def update_issue(
        self,
        owner: str,
        name: str,
        issue_number: int,
        *,
        state: str | None = None,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        """Update issue state (open/closed) or labels on GitHub."""
        payload: dict[str, Any] = {}
        if state is not None:
            payload["state"] = state
        if labels is not None:
            payload["labels"] = labels
        resp = self._request("PATCH", f"/repos/{owner}/{name}/issues/{issue_number}", json_body=payload)
        return dict(resp.json())

    def create_issue_comment(
        self,
        owner: str,
        name: str,
        issue_number: int,
        *,
        body: str,
    ) -> dict[str, Any]:
        """Add a comment to a GitHub issue."""
        resp = self._request(
            "POST",
            f"/repos/{owner}/{name}/issues/{issue_number}/comments",
            json_body={"body": body},
        )
        return dict(resp.json())
