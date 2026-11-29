# app/schemas/pages.py
from __future__ import annotations

import posixpath

from pydantic import BaseModel, Field, field_validator


def _validate_doc_path(v: str) -> str:
    """Канонический путь внутри docs/ (без '..', backslash, NUL, абсолютных путей)."""
    v = v.strip()
    if not v or "\x00" in v or "\\" in v:
        raise ValueError("path must be a non-empty relative POSIX path without backslashes")
    if v.startswith("/") or v == ".." or v.startswith("../"):
        raise ValueError("path must be relative and must not escape docs/")
    if not v.startswith("docs/"):
        raise ValueError("path must start with 'docs/'")
    norm = posixpath.normpath(v)
    if norm != v or norm == ".." or norm.startswith("../"):
        raise ValueError("path must be normalized and must not contain '..'")
    return v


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
        return _validate_doc_path(v)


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
        return _validate_doc_path(v)