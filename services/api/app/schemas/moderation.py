# app/schemas/moderation.py
from __future__ import annotations

from pydantic import BaseModel, Field


class BanIn(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
    until: str | None = Field(default=None,
                              description="ISO8601 timestamp; None = permanent")


class UnbanIn(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class WarningIn(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class TrustIn(BaseModel):
    trust_level: int = Field(ge=0, le=3)
    reason: str = Field(min_length=1, max_length=2000)


class RoleChangeIn(BaseModel):
    role: str = Field(pattern="^(moderator|admin|author)$")
    granted: bool


class ModeratorActionOut(BaseModel):
    id: int
    moderator_nickname: str
    action: str
    target_type: str
    target_id: int
    reason: str
    meta: dict
    created_at: str