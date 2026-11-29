"""Settings — конфигурация API (pydantic-settings)."""
from __future__ import annotations

import logging
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    repo_path: str = "/repo"
    site_path: str = "/site"
    preview_root: str = "/previews"
    storage_path: str = "/storage"

    # секреты (пустые значения = «не настроено»; проверяется в lifespan)
    server_secret: str = ""
    preview_token_secret: str = ""
    session_secret: str = ""

    # bootstrap-админ
    admin_email: str = "admin@iswiki.local"
    admin_password: str = ""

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
    # Redis для общего rate-limit storage (пусто = in-memory, per-process)
    redis_url: str = ""

    log_level: str = "info"

    # CORS
    cors_origins: str = "http://localhost:8080"
    domain: str = "localhost:8080"
    preview_domain: str = "localhost:8081"

    # Swagger/OpenAPI (в проде выключить)
    docs_enabled: bool = False

    # RAG / LLM
    rag_enabled: bool = True
    llm_provider: str = "openai"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    rag_rate_limit_per_minute: int = 20
    rag_top_k: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[arg-type]


# Значения, которые нельзя использовать в продакшене (пусто = не задано).
_INSECURE_SECRETS = {
    "", "dev-secret", "dev-preview-secret", "dev-session-secret",
    "change-me", "changeme", "secret", "password",
}


def validate_security_config(s: Settings) -> None:
    """Fail-fast: не стартуем с пустыми/дефолтными крипто-секретами.

    Иначе JWT сессии/превью и HMAC-email подписываются предсказуемым ключом,
    что позволяет подделать токен и получить доступ к чужому аккаунту.
    """
    bad = []
    if s.server_secret in _INSECURE_SECRETS:
        bad.append("SERVER_SECRET")
    if s.preview_token_secret in _INSECURE_SECRETS:
        bad.append("PREVIEW_TOKEN_SECRET")
    if s.session_secret in _INSECURE_SECRETS:
        bad.append("SESSION_SECRET")
    if bad:
        raise RuntimeError(
            "Insecure or missing secrets: " + ", ".join(bad) +
            ". Задайте сильные случайные значения в deploy/.env "
            "(например: openssl rand -hex 32)."
        )
    if s.admin_password in _INSECURE_SECRETS:
        logging.getLogger("iswiki.api").warning(
            "ADMIN_PASSWORD пуст или является известным дефолтом — задайте "
            "сильный пароль до первого старта (seed_admin использует его)."
        )