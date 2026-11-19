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


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[arg-type]