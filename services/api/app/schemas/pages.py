# app/schemas/pages.py
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class PageOut(BaseModel):
    id: int
    slug: str
    path: str
    title: str
    nav_path: str | None
    last_edited_at: str | None
    last_edited_by_nickname: str | None


class PageDetailOut(PageOut):
    content: str


class PageCreateIn(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    path: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    nav_path: str | None = Field(default=None, max_length=200)

    @field_validator("path")
    @classmethod
    def _path_safe(cls, v: str) -> str:
        v = v.strip()
        if ".." in v or v.startswith("/"):
            raise ValueError("path must be relative and must not contain '..'")
        if not v.startswith("docs/"):
            raise ValueError("path must start with 'docs/'")
        return v


class NewPageIn(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    path: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    proposed_md: str = Field(min_length=1, max_length=200_000)
    nav_path: str | None = Field(default=None, max_length=200)
    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("path")
    @classmethod
    def _path_safe(cls, v: str) -> str:
        v = v.strip()
        if ".." in v or v.startswith("/"):
            raise ValueError("path must be relative and must not contain '..'")
        if not v.startswith("docs/"):
            raise ValueError("path must start with 'docs/'")
        return v