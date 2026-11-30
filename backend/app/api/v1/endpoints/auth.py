"""Authentication endpoints: GitHub OAuth flow, callback, PAT login, session check, and logout."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import get_optional_current_user
from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import create_access_token, encrypt_secret
from app.db.models.entities import User
from app.db.repositories.repo_store import get_or_create_user, record_audit_log
from app.db.session import get_db
from app.integrations.github.client import GitHubClient
from app.integrations.github.oauth import (
    build_github_authorize_url,
    exchange_oauth_code_for_token,
)
from app.schemas.auth import (
    AuthStatusResponse,
    GitHubAuthStartRequest,
    GitHubAuthStartResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.get("/me", response_model=AuthStatusResponse)
def get_auth_status(
    user: User | None = Depends(get_optional_current_user),
) -> AuthStatusResponse:
    settings = get_settings()
    oauth_ok = bool(settings.github_oauth_client_id and settings.github_oauth_client_secret)
    return AuthStatusResponse(
        authenticated=user is not None,
        oauth_configured=oauth_ok,
        user=UserResponse.model_validate(user) if user else None,
    )


@router.post("/github", response_model=GitHubAuthStartResponse)
def start_github_auth(
    payload: GitHubAuthStartRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> GitHubAuthStartResponse:
    """
    Start GitHub authentication:
      - If personal_access_token is supplied, verify it directly against GitHub REST API /user,
        encrypt and store it, and issue an HttpOnly + Bearer JWT session.
      - Otherwise initiate GitHub OAuth 2.0 flow with signed CSRF state.
    """
    settings = get_settings()
    if payload.personal_access_token:
        gh = GitHubClient(access_token=payload.personal_access_token.strip())
        gh_user = gh.get_authenticated_user()
        encrypted = encrypt_secret(payload.personal_access_token.strip(), settings=settings)
        user = get_or_create_user(
            db,
            github_user_id=int(gh_user["id"]),
            username=str(gh_user["login"]),
            email=gh_user.get("email"),
            avatar_url=gh_user.get("avatar_url"),
            encrypted_access_token=encrypted,
        )
        record_audit_log(
            db,
            action="user_authenticated_pat",
            resource_type="user",
            resource_id=user.id,
            actor_user_id=user.id,
            ip_address=request.client.host if request.client else None,
        )
        db.commit()

        jwt_token = create_access_token(
            user.id,
            extra_claims={"username": user.username, "role": user.role},
            settings=settings,
        )
        response.set_cookie(
            key=settings.session_cookie_name,
            value=jwt_token,
            httponly=True,
            secure=settings.secure_cookies,
            samesite="lax",
            max_age=settings.session_expire_hours * 3600,
        )
        return GitHubAuthStartResponse(
            mode="pat_session",
            access_token=jwt_token,
            user=UserResponse.model_validate(user),
        )

    auth_url, state = build_github_authorize_url(redirect_to=payload.redirect_to, settings=settings)
    return GitHubAuthStartResponse(
        mode="oauth_redirect",
        authorization_url=auth_url,
        state=state,
    )


@router.get("/github/callback")
def github_oauth_callback(
    code: str,
    state: str,
    request: Request,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    settings = get_settings()
    if not code or not state:
        raise AuthenticationError("Missing OAuth code or state parameter.")

    gh_token, state_payload = exchange_oauth_code_for_token(code, state, settings=settings)
    gh = GitHubClient(access_token=gh_token)
    gh_user = gh.get_authenticated_user()
    encrypted = encrypt_secret(gh_token, settings=settings)
    user = get_or_create_user(
        db,
        github_user_id=int(gh_user["id"]),
        username=str(gh_user["login"]),
        email=gh_user.get("email"),
        avatar_url=gh_user.get("avatar_url"),
        encrypted_access_token=encrypted,
    )
    record_audit_log(
        db,
        action="user_authenticated_oauth",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    jwt_token = create_access_token(
        user.id,
        extra_claims={"username": user.username, "role": user.role},
        settings=settings,
    )
    redirect_to = str(state_payload.get("redirect_to") or "/")
    frontend_base = settings.cors_origin_list[0] if settings.cors_origin_list else "http://localhost:5173"
    target_url = f"{frontend_base.rstrip('/')}{redirect_to}"
    resp = RedirectResponse(url=target_url, status_code=302)
    resp.set_cookie(
        key=settings.session_cookie_name,
        value=jwt_token,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        max_age=settings.session_expire_hours * 3600,
    )
    return resp


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_current_user),
) -> dict[str, str]:
    settings = get_settings()
    if user:
        record_audit_log(
            db,
            action="user_logout",
            resource_type="user",
            resource_id=user.id,
            actor_user_id=user.id,
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
    response.delete_cookie(key=settings.session_cookie_name)
    return {"status": "logged_out"}
