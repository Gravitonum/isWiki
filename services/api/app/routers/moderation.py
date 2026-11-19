# app/routers/moderation.py
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..deps import CurrentUser, ModeratorDep, AdminDep
from ..errors import problem
from ..repositories import edits as edit_repo
from ..repositories import users as user_repo
from ..schemas.edits import ApproveIn, RejectIn, RejectAndBanIn
from ..schemas.moderation import (
    BanIn, UnbanIn, WarningIn, TrustIn, RoleChangeIn,
)
from ..schemas.common import paginate
from ..services import moderation_service

router = APIRouter(prefix="/moderation", tags=["moderation"])


# ─── очередь ────────────────────────────────────────────────────────
@router.get("/queue", response_model=dict)
async def queue(status: str | None = Query(default="pending"),
                author_id: int | None = Query(default=None),
                page_id: int | None = Query(default=None),
                page: int = Query(default=1, ge=1),
                page_size: int = Query(default=20, ge=1, le=100),
                _mod: CurrentUser = ModeratorDep,
                session: AsyncSession = Depends(get_session)):
    offset, limit = paginate(page, page_size)
    items, total = await edit_repo.queue(
        session, status=status, author_id=author_id, page_id=page_id,
        offset=offset, limit=limit)
    return {
        "items": [
            {
                "id": e.id,
                "page_slug": e.page.slug if e.page else None,
                "page_title": e.page.title if e.page else None,
                "author_nickname": e.author.nickname if e.author else None,
                "created_at": e.created_at.isoformat() if e.created_at else None,
                "added_lines": 0,   # считается воркером/на лету
                "removed_lines": 0,
            } for e in items
        ],
        "total": total,
    }


@router.get("/queue/count", response_model=dict)
async def queue_count(_mod: CurrentUser = ModeratorDep,
                      session: AsyncSession = Depends(get_session)):
    counts = await edit_repo.queue_counts(session)
    return counts


# ─── действия над правками ───────────────────────────────────────────
@router.post("/edits/{edit_id}/approve", response_model=dict)
async def approve(edit_id: int, body: ApproveIn,
                  mod: CurrentUser = ModeratorDep,
                  session: AsyncSession = Depends(get_session)):
    return await moderation_service.approve(
        session, edit_id=edit_id, moderator=mod, body=body)


@router.post("/edits/{edit_id}/reject", response_model=dict)
async def reject(edit_id: int, body: RejectIn,
                 mod: CurrentUser = ModeratorDep,
                 session: AsyncSession = Depends(get_session)):
    return await moderation_service.reject(
        session, edit_id=edit_id, moderator=mod, body=body)


@router.post("/edits/{edit_id}/reject-and-ban", response_model=dict)
async def reject_and_ban(edit_id: int, body: RejectAndBanIn,
                         mod: CurrentUser = ModeratorDep,
                         session: AsyncSession = Depends(get_session)):
    """Reject правки + бан автора одной операцией."""
    # 1. reject
    await moderation_service.reject(
        session, edit_id=edit_id, moderator=mod,
        body=RejectIn(comment=body.comment))
    # 2. найти автора и забанить
    edit = await edit_repo.get(session, edit_id)
    if edit is None:
        raise problem(404, "Not Found", "edit not found")
    return await moderation_service.ban_user(
        session, target_user_id=edit.author_id, moderator=mod,
        body=BanIn(reason=body.comment, until=body.ban_until))


# ─── действия над пользователями ─────────────────────────────────────
@router.post("/users/{user_id}/ban", response_model=dict)
async def ban(user_id: int, body: BanIn,
              mod: CurrentUser = ModeratorDep,
              session: AsyncSession = Depends(get_session)):
    return await moderation_service.ban_user(
        session, target_user_id=user_id, moderator=mod, body=body)


@router.post("/users/{user_id}/unban", response_model=dict)
async def unban(user_id: int, body: UnbanIn,
                mod: CurrentUser = ModeratorDep,
                session: AsyncSession = Depends(get_session)):
    return await moderation_service.unban_user(
        session, target_user_id=user_id, moderator=mod, body=body)


@router.post("/users/{user_id}/warning", response_model=dict)
async def warn(user_id: int, body: WarningIn,
               mod: CurrentUser = ModeratorDep,
               session: AsyncSession = Depends(get_session)):
    return await moderation_service.warn_user(
        session, target_user_id=user_id, moderator=mod, body=body)


@router.post("/users/{user_id}/trust", response_model=dict)
async def set_trust(user_id: int, body: TrustIn,
                    mod: CurrentUser = ModeratorDep,
                    session: AsyncSession = Depends(get_session)):
    return await moderation_service.set_trust(
        session, target_user_id=user_id, moderator=mod, body=body)


@router.post("/users/{user_id}/role", response_model=dict)
async def change_role(user_id: int, body: RoleChangeIn,
                      mod: CurrentUser = AdminDep,
                      session: AsyncSession = Depends(get_session)):
    return await moderation_service.change_role(
        session, target_user_id=user_id, moderator=mod, body=body)


# ─── журнал ──────────────────────────────────────────────────────────
@router.get("/log", response_model=dict)
async def log(moderator_id: int | None = Query(default=None),
              target_type: str | None = Query(default=None),
              page: int = Query(default=1, ge=1),
              page_size: int = Query(default=50, ge=1, le=200),
              _mod: CurrentUser = ModeratorDep,
              session: AsyncSession = Depends(get_session)):
    from ..models import ModeratorAction, User
    stmt = select(ModeratorAction, User).join(
        User, ModeratorAction.moderator_id == User.id)
    if moderator_id:
        stmt = stmt.where(ModeratorAction.moderator_id == moderator_id)
    if target_type:
        stmt = stmt.where(ModeratorAction.target_type == target_type)
    stmt = stmt.order_by(ModeratorAction.created_at.desc())
    offset, limit = paginate(page, page_size)
    stmt = stmt.offset(offset).limit(limit)
    rows = (await session.execute(stmt)).all()

    count_stmt = select(func.count()).select_from(ModeratorAction)
    if moderator_id:
        count_stmt = count_stmt.where(ModeratorAction.moderator_id == moderator_id)
    if target_type:
        count_stmt = count_stmt.where(ModeratorAction.target_type == target_type)
    total = (await session.execute(count_stmt)).scalar_one()

    return {
        "items": [
            {
                "id": ma.id,
                "moderator_nickname": u.nickname,
                "action": ma.action,
                "target_type": ma.target_type,
                "target_id": ma.target_id,
                "reason": ma.reason,
                "meta": ma.meta,
                "created_at": ma.created_at.isoformat() if ma.created_at else None,
            } for ma, u in rows
        ],
        "total": total,
    }


@router.get("/log/export")
async def log_export(moderator_id: int | None = Query(default=None),
                     since: str | None = Query(default=None),
                     _admin: CurrentUser = AdminDep,
                     session: AsyncSession = Depends(get_session)):
    """Экспорт журнала в CSV/JSON (см. §5.4 db-api)."""
    from ..models import ModeratorAction
    from datetime import datetime
    stmt = select(ModeratorAction)
    if moderator_id:
        stmt = stmt.where(ModeratorAction.moderator_id == moderator_id)
    if since:
        try:
            stmt = stmt.where(ModeratorAction.created_at >= datetime.fromisoformat(since))
        except ValueError:
            raise problem(422, "Invalid 'since'", "must be ISO8601")
    stmt = stmt.order_by(ModeratorAction.created_at)
    rows = (await session.execute(stmt)).scalars().all()
    return {"items": [
        {
            "id": r.id, "moderator_id": r.moderator_id, "action": r.action,
            "target_type": r.target_type, "target_id": r.target_id,
            "reason": r.reason, "meta": r.meta,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows
    ]}