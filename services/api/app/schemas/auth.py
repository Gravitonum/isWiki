# app/schemas/auth.py — Pydantic v2 схемы для auth
from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field, field_validator

from .common import re_nickname

class RegisterIn(BaseModel):
    email: EmailStr
    nickname: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=128)
    consent: bool

    @field_validator("consent")
    @classmethod
    def _consent_true(cls, v: bool) -> bool:
        if not v:
            raise ValueError("consent is required")
        return v

    @field_validator("nickname")
    @classmethod
    def _nickname_format(cls, v: str) -> str:
        if not re_nickname.fullmatch(v):
            raise ValueError("nickname must be 3-32 chars: letters, digits, _- (any script)")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    nickname: str
    trust_level: int
    roles: list[str]
    status: str
    token_version: int = 0


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


class PasswordResetConfirmIn(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class ConsentUpdateIn(BaseModel):
    consent_version: str