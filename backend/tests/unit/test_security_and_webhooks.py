"""Unit tests for security primitives, webhook signatures, and log redaction."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from app.core.exceptions import AuthenticationError
from app.core.logging import redact_sensitive
from app.core.security import (
    create_access_token,
    create_oauth_state,
    decode_access_token,
    decrypt_secret,
    encrypt_secret,
    verify_github_webhook_signature,
    verify_oauth_state,
)


def test_fernet_encryption_roundtrip(isolated_env) -> None:
    secret = "ghp_ExampleSecretTokenValue1234567890"
    encrypted = encrypt_secret(secret)
    assert encrypted != secret
    assert decrypt_secret(encrypted) == secret


def test_jwt_session_and_oauth_state(isolated_env) -> None:
    token = create_access_token("user-123", extra_claims={"role": "maintainer"})
    claims = decode_access_token(token)
    assert claims["sub"] == "user-123"
    assert claims["role"] == "maintainer"

    state = create_oauth_state(redirect_to="/repositories")
    parsed = verify_oauth_state(state)
    assert parsed["redirect_to"] == "/repositories"

    with pytest.raises(AuthenticationError):
        verify_oauth_state(state + "tampered")


def test_webhook_hmac_signature_verification() -> None:
    secret = "super_secret_key"
    body = b'{"action":"opened","issue":{"number":1}}'
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    valid_sig = f"sha256={digest}"

    assert verify_github_webhook_signature(body, valid_sig, secret) is True
    assert verify_github_webhook_signature(body, "sha256=deadbeef", secret) is False
    assert verify_github_webhook_signature(body, None, secret) is False
    assert verify_github_webhook_signature(body, valid_sig, "") is False


def test_structured_log_redacts_secrets() -> None:
    raw = "Authorization: Bearer abc.def.ghi token=ghp_1234567890abcdef pat=github_pat_11ABCDEF12345"
    redacted = redact_sensitive(raw)
    assert "ghp_1234567890abcdef" not in redacted
    assert "github_pat_11ABCDEF12345" not in redacted
    assert "abc.def.ghi" not in redacted
    assert "[REDACTED]" in redacted
