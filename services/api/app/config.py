"""Settings — конфигурация API (pydantic-settings)."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    repo_path: str = "/repo"
    site_path: str = "/site"
    preview_root: str = "/previews"
    storage_path: str = "/storage"

    # секреты
    server_secret: str = "dev-secret"
    preview_token_secret: str = "dev-preview-secret"
    session_secret: str = "dev-session-secret"

    # bootstrap-админ
    admin_email: str = "admin@iswiki.local"
    admin_password: str = "admin"

    # SMTP (опц.)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@iswiki.local"
    smtp_tls: bool = True

    # rate limits
    rate_limit_per_minute: int = 60
    rate_limit_edits_per_hour: int = 10

    log_level: str = "info"

    # CORS
    cors_origins: str = "http://localhost:8080"
    domain: str = "localhost:8080"
    preview_domain: str = "localhost:8081"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[arg-type]