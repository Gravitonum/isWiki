# services/worker/app/config.py
from __future__ import annotations

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    repo_path: str = "/repo"
    site_path: str = "/site"
    preview_root: str = "/previews"

    git_user_name: str = "isWiki Worker"
    git_user_email: str = "worker@iswiki.local"
    mkdocs_strict: bool = True
    log_level: str = "info"

    # RAG
    rag_enabled: bool = True
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[arg-type]