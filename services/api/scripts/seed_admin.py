#!/usr/bin/env python3
"""seed_admin.py — создаёт bootstrap-админа из env (ADMIN_EMAIL/ADMIN_PASSWORD).

Идемпотентен: если пользователь с таким email уже есть — выходит.

Запуск:
    docker compose exec -T api sh -c "cd /app && python -m scripts.seed_admin"
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionFactory
from app.models import User, Role, UserRole
from app.security import (
    email_hash, email_domain, hash_password, nickname_norm,
)


async def seed_admin() -> int:
    s = get_settings()
    email = s.admin_email
    password = s.admin_password
    if not email or not password:
        print("ADMIN_EMAIL/ADMIN_PASSWORD не заданы — пропускаю", file=sys.stderr)
        return 0

    eh = email_hash(email)
    nn = nickname_norm(email.split("@")[0]) or "admin"

    async with SessionFactory() as session:
        existing = (await session.execute(
            select(User).where(User.email_hash == eh)
        )).scalar_one_or_none()
        if existing:
            print(f"админ с {email} уже существует (id={existing.id})")
            return 0

        user = User(
            nickname=nn,
            nickname_norm=nn,
            email_hash=eh,
            email_domain=email_domain(email),
            password_hash=hash_password(password),
            status="active",
            trust_level=3,
        )
        # роли: admin + moderator
        roles = {r.code: r for r in (await session.execute(select(Role))).scalars()}
        for code in ("admin", "moderator"):
            role = roles.get(code)
            if role:
                user.roles.append(role)

        session.add(user)
        await session.commit()
        print(f"создан админ: id={user.id} nickname={user.nickname} email={email}")
        return 1


if __name__ == "__main__":
    n = asyncio.run(seed_admin())
    print(f"затронуто: {n}")