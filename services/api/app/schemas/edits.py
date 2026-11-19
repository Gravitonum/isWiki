# app/schemas/edits.py
from __future__ import annotations

from pydantic import BaseModel, Field


class EditCreateIn(BaseModel):
    page_id: int
    proposed_md: str = Field(min_length=1, max_length=200_000)
    comment: str | None = Field(default=None, max_length=2000)


class EditOut(BaseModel):
    id: int
    page_id: int
    page_slug: str
    page_title: str
    author_id: int
    author_nickname: str
    status: str
    base_commit: str | None
    comment: str | None
    review_comment: str | None
    reviewed_by_nickname: str | None
    is_new_page: bool
    created_at: str
    updated_at: str


class EditQueueItem(BaseModel):
    id: int
    page_slug: str
    page_title: str
    author_nickname: str
    created_at: str
    added_lines: int
    removed_lines: int


class ApproveIn(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class RejectIn(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)


class RejectAndBanIn(RejectIn):
    ban_until: str | None = None   # ISO8601; None = permanent