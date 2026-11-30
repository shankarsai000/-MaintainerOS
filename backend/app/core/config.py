"""Validated application configuration using Pydantic Settings."""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "MaintainerOS"
    app_env: str = "development"
    app_version: str = "1.0.0"
    debug: bool = False
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"

    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # Security
    secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    token_encryption_key: str = ""
    session_cookie_name: str = "maintaineros_session"
    session_expire_hours: int = 24
    secure_cookies: bool = False

    # Database
    database_url: str = "sqlite:///./data/maintaineros.db"

    # Worker / Redis
    redis_url: str = ""
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    worker_mode: str = "inline"

    # GitHub Integration
    github_api_base_url: str = "https://api.github.com"
    github_oauth_client_id: str = ""
    github_oauth_client_secret: str = ""
    github_oauth_redirect_uri: str = "http://localhost:8000/api/v1/auth/github/callback"
    github_webhook_secret: str = ""
    github_app_id: str = ""
    github_app_private_key: str = ""
    github_public_ingestion_token: str = ""

    # MLflow & Model Storage
    mlflow_tracking_uri: str = "sqlite:///./data/mlflow.db"
    mlflow_artifact_root: str = "./mlartifacts"
    model_artifact_dir: str = "./artifacts"
    ml_config_path: str = "./app/ml/config.yaml"

    # Reliability & Monitoring
    rate_limit_requests_per_minute: int = 120
    drift_psi_threshold: float = 0.25
    drift_ks_pvalue_threshold: float = 0.05
    prometheus_enabled: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def normalize_cors(cls, v: Any) -> str:
        if isinstance(v, list):
            return ",".join(str(item).strip() for item in v)
        return str(v or "")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def backend_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def resolve_path(self, relative_or_abs: str) -> Path:
        p = Path(relative_or_abs)
        if p.is_absolute():
            return p
        return (self.backend_root / p).resolve()

    def load_ml_config(self) -> dict[str, Any]:
        cfg_path = self.resolve_path(self.ml_config_path)
        if not cfg_path.exists():
            raise FileNotFoundError(f"ML configuration file not found: {cfg_path}")
        with cfg_path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        if not isinstance(data, dict):
            raise ValueError("ML config YAML root must be a mapping")
        return data


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    # Ensure local directories exist when using local SQLite/artifact paths
    if settings.is_sqlite:
        db_part = settings.database_url.replace("sqlite:///", "", 1)
        if db_part and db_part != ":memory:":
            settings.resolve_path(db_part).parent.mkdir(parents=True, exist_ok=True)
    if settings.mlflow_tracking_uri.startswith("sqlite:///"):
        mlflow_db = settings.mlflow_tracking_uri.replace("sqlite:///", "", 1)
        if mlflow_db and mlflow_db != ":memory:":
            settings.resolve_path(mlflow_db).parent.mkdir(parents=True, exist_ok=True)
    settings.resolve_path(settings.model_artifact_dir).mkdir(parents=True, exist_ok=True)
    settings.resolve_path(settings.mlflow_artifact_root).mkdir(parents=True, exist_ok=True)
    return settings
