# MaintainerOS — Security Architecture & Threat Model

## Implemented Controls

1. **OAuth State & CSRF Protection**: `create_oauth_state()` / `verify_oauth_state()` sign short-lived (15 min) HS256 state tokens containing cryptographic nonces before redirecting to GitHub OAuth.
2. **Encrypted Token Storage**: GitHub OAuth / PAT credentials are encrypted using Fernet symmetric authenticated encryption (`cryptography.fernet.Fernet`) before persistence in `users.encrypted_access_token`. Tokens are never returned to the browser.
3. **Least-Privilege GitHub Scopes**: OAuth requests only `read:user user:email public_repo`. MaintainerOS never requests write/admin issue permissions and never mutates GitHub issues.
4. **Webhook Signature Verification**: `POST /api/v1/webhooks/github` verifies `X-Hub-Signature-256` using `hmac.compare_digest` over the raw request body (`verify_github_webhook_signature`) and rejects invalid signatures with HTTP 401.
5. **Artifact Integrity Verification**: All serialized `.joblib` model artifacts are hashed with SHA-256 upon creation (`artifact_sha256`) and re-verified prior to `joblib.load()` (`load_verified_artifact`). Tampering raises `SecurityError`.
6. **SQL Injection & Input Validation**: All database queries use parameterized SQLAlchemy 2.0 ORM expressions; all API payloads are strictly validated with Pydantic schemas.
7. **Rate Limiting & Log Redaction**: `SlidingWindowRateLimiter` protects API endpoints, and `JsonFormatter` redacts `Bearer` tokens, `ghp_*`, and `github_pat_*` secrets from logs.
8. **Audit Logging & Container Hardening**: Authentication, repository connection, model promotion/rollback, and feedback events write to `audit_logs`. Docker containers run as non-root users (`maintaineros` and `nginx`).

## Remaining Security Limitations (Documented)
- **Inline Rate Limiter Scope**: The default `SlidingWindowRateLimiter` stores per-IP windows in process memory; multi-replica deployments should configure a Redis-backed distributed limiter or API gateway rate limiting.
- **Joblib Deserialization Trust Boundary**: While SHA-256 digests block unauthorized modification of registered model files, MaintainerOS assumes the artifact storage volume and database are restricted to trusted internal training jobs. Never register or load user-uploaded `.joblib` / `.pkl` files.
- **Key Rotation**: Rotating `SECRET_KEY` or `TOKEN_ENCRYPTION_KEY` requires re-encrypting existing `users.encrypted_access_token` records or asking users to re-authenticate.
