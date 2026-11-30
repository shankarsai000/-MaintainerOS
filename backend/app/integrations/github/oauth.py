"""GitHub OAuth 2.0 flow and least-privilege user token exchange."""

from __future__ import annotations

from urllib.parse import urlencode

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError, ExternalIntegrationError
from app.core.security import create_oauth_state, verify_oauth_state


def build_github_authorize_url(redirect_to: str = "/", settings: Settings | None = None) -> tuple[str, str]:
    cfg = settings or get_settings()
    if not cfg.github_oauth_client_id:
        raise AuthenticationError(
            "GitHub OAuth is not configured (GITHUB_OAUTH_CLIENT_ID is empty). "
            "Configure GitHub OAuth credentials or authenticate using a least-privilege Personal Access Token."
        )
    state = create_oauth_state(redirect_to=redirect_to, settings=cfg)
    params = urlencode(
        {
            "client_id": cfg.github_oauth_client_id,
            "redirect_uri": cfg.github_oauth_redirect_uri,
            # Least-privilege scopes: read user profile + repository metadata
            "scope": "read:user user:email public_repo",
            "state": state,
        }
    )
    return f"https://github.com/login/oauth/authorize?{params}", state


def exchange_oauth_code_for_token(
    code: str,
    state: str,
    settings: Settings | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[str, dict]:
    cfg = settings or get_settings()
    state_payload = verify_oauth_state(state, settings=cfg)
    if not cfg.github_oauth_client_id or not cfg.github_oauth_client_secret:
        raise AuthenticationError("GitHub OAuth client credentials are not configured on this server.")

    with httpx.Client(timeout=15.0, transport=transport) as client:
        resp = client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": cfg.github_oauth_client_id,
                "client_secret": cfg.github_oauth_client_secret,
                "code": code,
                "redirect_uri": cfg.github_oauth_redirect_uri,
            },
        )
    if resp.status_code >= 400:
        raise ExternalIntegrationError("Failed to exchange GitHub OAuth code for access token.")
    data = resp.json()
    token = data.get("access_token")
    if not token:
        err = data.get("error_description") or data.get("error") or "OAuth exchange failed."
        raise AuthenticationError(str(err))
    return str(token), state_payload
