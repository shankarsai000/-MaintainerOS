"""Authentication and session schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class GitHubAuthStartRequest(BaseModel):
    redirect_to: str = "/"
    personal_access_token: str | None = Field(
        default=None,
        description="Optional least-privilege GitHub token for self-hosted/local maintainer login when OAuth app is unconfigured.",
    )


class GitHubAuthStartResponse(BaseModel):
    mode: str
    authorization_url: str | None = None
    state: str | None = None
    access_token: str | None = None
    user: UserResponse | None = None


class UserResponse(BaseModel):
    id: str
    github_user_id: int
    username: str
    email: str | None = None
    avatar_url: str | None = None
    role: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AuthStatusResponse(BaseModel):
    authenticated: bool
    oauth_configured: bool
    user: UserResponse | None = None
