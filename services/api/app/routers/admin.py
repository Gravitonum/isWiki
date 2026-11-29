# app/routers/admin.py
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..deps import CurrentUser, AdminDep
from ..errors import problem
from ..models import User, SuggestedEdit, Ban, AuditLog

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/stats")
async def stats(_admin: CurrentUser = AdminDep,
                session: AsyncSession = Depends(get_session)):
    users_total = (await session.execute(
        select(func.count()).select_from(User).where(User.status == "active")
    )).scalar_one()
    users_banned = (await session.execute(
        select(func.count()).select_from(Ban).where(Ban.active.is_(True))
    )).scalar_one()
    pending = (await session.execute(
        select(func.count()).select_from(SuggestedEdit).where(
            SuggestedEdit.status == "pending")
    )).scalar_one()
    return {
        "users_active": users_total,
        "users_banned": users_banned,
        "edits_pending": pending,
    }


@router.get("/users")
async def list_users(status: str | None = Query(default=None),
                     role: str | None = Query(default=None),
                     q: str | None = Query(default=None),
                     page: int = Query(default=1, ge=1),
                     page_size: int = Query(default=50, ge=1, le=200),
                     _admin: CurrentUser = AdminDep,
                     session: AsyncSession = Depends(get_session)):
    from ..schemas.common import paginate
    stmt = select(User)
    if status:
        stmt = stmt.where(User.status == status)
    if q:
        stmt = stmt.where(User.nickname_norm.ilike(f"%{q.lower()}%"))
    stmt = stmt.order_by(User.created_at.desc())
    offset, limit = paginate(page, page_size)
    stmt = stmt.offset(offset).limit(limit)
    rows = (await session.execute(stmt)).scalars().all()
    total = (await session.execute(
        select(func.count()).select_from(User)
    )).scalar_one()
    return {
        "items": [
            {
                "id": u.id, "nickname": u.nickname, "status": u.status,
                "trust_level": u.trust_level,
                "roles": [r.code for r in u.roles],
                "created_at": u.created_at.isoformat() if u.created_at else None,
            } for u in rows
        ],
        "total": total,
    }


@router.post("/rebuild")
async def rebuild(_admin: CurrentUser = AdminDep):
    """Принудительная пересборка сайта (после ручного git push)."""
    # ставим задачу воркеру через pg_notify
    from ..db import SessionFactory
    from sqlalchemy import text
    async with SessionFactory() as session:
        await session.execute(text("SELECT pg_notify('site_rebuild', 'manual')"))
        await session.commit()
    return {"status": "queued"}


@router.get("/audit")
async def audit(action: str | None = Query(default=None),
                actor_id: int | None = Query(default=None),
                page: int = Query(default=1, ge=1),
                page_size: int = Query(default=50, ge=1, le=200),
                _admin: CurrentUser = AdminDep,
                session: AsyncSession = Depends(get_session)):
    from ..schemas.common import paginate
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    stmt = stmt.order_by(AuditLog.created_at.desc())
    offset, limit = paginate(page, page_size)
    stmt = stmt.offset(offset).limit(limit)
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "items": [
            {
                "id": r.id, "actor_id": r.actor_id, "action": r.action,
                "target": r.target, "detail": r.detail,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            } for r in rows
        ]
    }


@router.get("/audit/verify")
async def audit_verify(_admin: CurrentUser = AdminDep,
                       session: AsyncSession = Depends(get_session)):
    """Проверяет tamper-evident цепочку audit_log и moderator_actions.

    Возвращает {ok, rows, broken_at?, legacy_unverifiable} по каждой таблице.
    ok=false означает, что запись была изменена, удалена или переставлена.
    """
    import json
    from sqlalchemy import text

    result = {}
    for table in ("audit_log", "moderator_actions"):
        raw = (await session.execute(
            text("SELECT iswiki_verify_audit_chain(:t::regclass)::text"),
            {"t": table},
        )).scalar_one()
        result[table] = json.loads(raw) if isinstance(raw, str) else raw
    return result