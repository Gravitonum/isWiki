# app/deps.py — зависимости: current_user, require_role, rate limit
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import Depends, Request
from slowapi import Limiter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_session
from .errors import problem
from .models import User
from .security import verify_session_token


def _client_ip(request: Request) -> str:
    """Ключ rate-limit. За Caddy реальный IP приходит в конец X-Forwarded-For;
    берём rightmost-элемент, чтобы клиент не мог подделать ключ лимита."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return request.client.host if request.client else "unknown"


_limiter_kwargs = {"key_func": _client_ip}
if get_settings().redis_url:
    # общий storage для всех воркеров uvicorn (иначе лимит per-process)
    _limiter_kwargs["storage_uri"] = get_settings().redis_url
limiter = Limiter(**_limiter_kwargs)


@dataclass
class CurrentUser:
    id: int
    nickname: str
    status: str
    trust_level: int
    roles: frozenset[str]
    token_version: int = 0


async def get_current_user_optional(request: Request,
                                    session: AsyncSession = Depends(get_session),
                                    ) -> CurrentUser | None:
    token = request.cookies.get("session")
    if not token:
        return None
    verified = verify_session_token(token)
    if verified is None:
        return None
    user_id, token_version = verified
    return await _load_user(user_id, token_version, session)


async def _load_user(user_id: int, token_version: int,
                     session: AsyncSession) -> CurrentUser | None:
    stmt = select(User).where(User.id == user_id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if user is None or user.status == "deleted":
        return None
    # токен старше текущей версии сессии (смена пароля/бан/удаление) → невалиден
    if user.token_version != token_version:
        return None
    return CurrentUser(
        id=user.id,
        nickname=user.nickname,
        status=user.status,
        trust_level=user.trust_level,
        roles=frozenset(r.code for r in user.roles),  # type: ignore[union-attr]
        token_version=user.token_version,
    )


async def get_current_user(request: Request,
                           session: AsyncSession = Depends(get_session),
                           ) -> CurrentUser:
    """Обязательная аутентификация; бросает 401."""
    token = request.cookies.get("session")
    if not token:
        raise problem(401, "Unauthorized", "authentication required")
    verified = verify_session_token(token)
    if verified is None:
        raise problem(401, "Unauthorized", "invalid session")
    user_id, token_version = verified
    cu = await _load_user(user_id, token_version, session)
    if cu is None:
        raise problem(401, "Unauthorized", "user not found or deleted")
    if cu.status == "banned":
        raise problem(403, "Forbidden", "account banned", type_="https://iswiki.example/errors/account-banned")
    return cu


def require_roles(*allowed: str):
    """Фабрика зависимости: требует одну из указанных ролей."""
    async def _dep(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not (set(allowed) & user.roles):
            raise problem(403, "Forbidden", f"requires one of roles: {', '.join(allowed)}")
        return user
    return _dep


# Удобные алиасы для роутеров:
CurrentUserDep = Depends(get_current_user)
ModeratorDep = Depends(require_roles("moderator", "admin"))
AdminDep = Depends(require_roles("admin"))


def rate_limit(limit_value: str):
    """Декоратор-обёртка над slowapi limiter (использовать как @rate_limit('10/hour'))."""
    return limiter.limit(limit_value)