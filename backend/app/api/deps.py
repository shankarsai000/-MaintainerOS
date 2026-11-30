"""FastAPI dependency injection helpers for database sessions and authentication."""

from __future__ import annotations

from fastapi import Cookie, Depends, Header
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import decode_access_token
from app.db.models.entities import User
from app.db.session import get_db


def get_optional_current_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias="maintaineros_session"),
) -> User | None:
    token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    elif session_cookie:
        token = session_cookie

    if not token:
        return None

    try:
        claims = decode_access_token(token)
        user_id = str(claims.get("sub") or "")
        if not user_id:
            return None
        user = db.get(User, user_id)
        if user and user.is_active:
            return user
    except AuthenticationError:
        return None
    return None


def require_current_user(
    user: User | None = Depends(get_optional_current_user),
) -> User:
    if user is None:
        raise AuthenticationError("Authentication required. Please sign in with GitHub.")
    return user


def get_github_token_for_user(user: User | None) -> str | None:
    if user is None or not user.encrypted_access_token:
        return None
    from app.core.security import decrypt_secret

    try:
        return decrypt_secret(user.encrypted_access_token)
    except Exception:
        return None


def get_settings_dep():
    return get_settings()
