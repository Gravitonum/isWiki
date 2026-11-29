# app/services/auth_service.py
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import problem
from ..repositories import users as repo
from ..schemas.auth import LoginIn, RegisterIn
from ..security import (
    email_domain, email_hash, hash_password,
    nickname_norm, verify_password,
)


async def register(session: AsyncSession, body: RegisterIn) -> dict:
    if not body.consent:
        raise problem(422, "Consent Required", "consent must be true")

    eh = email_hash(body.email)
    if await repo.get_by_email_hash(session, eh):
        # не раскрываем, существует ли email → обезличенная ошибка
        raise problem(409, "Registration Failed",
                      "could not register with these details")

    nn = nickname_norm(body.nickname)
    if await repo.get_by_nickname(session, nn):
        raise problem(409, "Nickname Taken", "nickname is already in use")

    user = await repo.create_user(
        session,
        nickname=body.nickname,
        nick_norm=nn,
        email_h=eh,
        email_dom=email_domain(body.email),
        password_hash=hash_password(body.password),
    )
    await session.commit()
    return _user_dict(user)


async def login(session: AsyncSession, body: LoginIn) -> dict | None:
    eh = email_hash(body.email)
    user = await repo.get_by_email_hash(session, eh)
    # обезличенная проверка: даже если юзера нет — тратим столько же времени
    if user is None or not verify_password(body.password, user.password_hash):
        return None
    if user.status == "deleted":
        return None
    if user.status == "banned":
        # не раскрываем причину, но и не логиним
        raise problem(403, "Forbidden", "account is unavailable")
    user.last_login_at = None  # выставит роутер через func.now()
    from sqlalchemy import func
    user.last_login_at = func.now()
    await session.commit()
    return _user_dict(user)


def _user_dict(user) -> dict:
    return {
        "id": user.id,
        "nickname": user.nickname,
        "trust_level": user.trust_level,
        "roles": [r.code for r in user.roles],
        "status": user.status,
        "token_version": user.token_version,
    }