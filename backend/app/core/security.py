"""Cryptographic helpers: JWT sessions, Fernet token encryption, OAuth state & webhook HMAC."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError


def _derive_fernet_key(secret_key: str, explicit_key: str) -> bytes:
    if explicit_key:
        raw = explicit_key.encode("utf-8")
        # Validate direct Fernet key or derive safely if arbitrary string supplied
        try:
            Fernet(raw)
            return raw
        except Exception:
            pass
    digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def get_fernet(settings: Settings | None = None) -> Fernet:
    cfg = settings or get_settings()
    return Fernet(_derive_fernet_key(cfg.secret_key, cfg.token_encryption_key))


def encrypt_secret(plaintext: str, settings: Settings | None = None) -> str:
    if not plaintext:
        return ""
    return get_fernet(settings).encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str, settings: Settings | None = None) -> str:
    if not ciphertext:
        return ""
    try:
        return get_fernet(settings).decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise AuthenticationError("Stored credential could not be decrypted.") from exc


def create_access_token(
    subject: str,
    extra_claims: dict[str, Any] | None = None,
    settings: Settings | None = None,
) -> str:
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=cfg.session_expire_hours)).timestamp()),
        "jti": secrets.token_urlsafe(12),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, cfg.secret_key, algorithm="HS256")


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    try:
        return jwt.decode(token, cfg.secret_key, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Session token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid session token.") from exc


def create_oauth_state(redirect_to: str = "/", settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    payload = {
        "purpose": "github_oauth_state",
        "nonce": secrets.token_urlsafe(16),
        "redirect_to": redirect_to,
        "exp": int((now + timedelta(minutes=15)).timestamp()),
    }
    return jwt.encode(payload, cfg.secret_key, algorithm="HS256")


def verify_oauth_state(state: str, settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(state, cfg.secret_key, algorithms=["HS256"])
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid or expired OAuth state parameter.") from exc
    if payload.get("purpose") != "github_oauth_state":
        raise AuthenticationError("Invalid OAuth state purpose.")
    return payload


def verify_github_webhook_signature(
    payload_body: bytes,
    signature_header: str | None,
    secret: str,
) -> bool:
    """Verify GitHub X-Hub-Signature-256 header using constant-time comparison."""
    if not secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    expected_mac = hmac.new(
        secret.encode("utf-8"),
        msg=payload_body,
        digestmod=hashlib.sha256,
    ).hexdigest()
    expected_header = f"sha256={expected_mac}"
    return hmac.compare_digest(expected_header, signature_header.strip())


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(path_str: str) -> str:
    h = hashlib.sha256()
    with open(path_str, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
