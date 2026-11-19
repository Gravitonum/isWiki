# app/repositories/users.py
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Ban, Role, User


async def get_by_id(session: AsyncSession, user_id: int) -> User | None:
    stmt = select(User).where(User.id == user_id).options(selectinload(User.roles))
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_by_email_hash(session: AsyncSession, email_h: str) -> User | None:
    stmt = select(User).where(User.email_hash == email_h).options(selectinload(User.roles))
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_by_nickname(session: AsyncSession, nick_norm: str) -> User | None:
    stmt = select(User).where(User.nickname_norm == nick_norm).options(selectinload(User.roles))
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_user(session: AsyncSession, *,
                      nickname: str, nick_norm: str,
                      email_h: str, email_dom: str,
                      password_hash: str) -> User:
    user = User(
        nickname=nickname, nickname_norm=nick_norm,
        email_hash=email_h, email_domain=email_dom,
        password_hash=password_hash,
    )
    # роль author по умолчанию
    author_role = (await session.execute(select(Role).where(Role.code == "author"))).scalar_one()
    user.roles.append(author_role)
    session.add(user)
    await session.flush()
    return user


async def active_ban(session: AsyncSession, user_id: int) -> Ban | None:
    stmt = select(Ban).where(Ban.user_id == user_id, Ban.active.is_(True))
    return (await session.execute(stmt)).scalar_one_or_none()


async def role_codes(session: AsyncSession, user_id: int) -> set[str]:
    stmt = select(Role.code).join(User.roles).where(User.id == user_id)
    return set((await session.execute(stmt)).scalars().all())