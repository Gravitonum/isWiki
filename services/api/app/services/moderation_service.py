# app/services/moderation_service.py
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import problem
from ..repositories import audit as audit_repo
from ..repositories import edits as edit_repo
from ..repositories import users as user_repo
from ..schemas.moderation import (
    BanIn, UnbanIn, WarningIn, TrustIn, RoleChangeIn,
)
from ..schemas.edits import ApproveIn, RejectIn


async def approve(session: AsyncSession, *, edit_id: int, moderator,
                  body: ApproveIn) -> dict:
    edit = await edit_repo.get(session, edit_id)
    if edit is None:
        raise problem(404, "Not Found", "edit not found")
    if edit.status != "pending":
        raise problem(409, "Invalid State", f"edit is {edit.status}, cannot approve")

    # здесь только помечаем «взят в работу» — мержилку делает worker
    from sqlalchemy import update
    edit.status = "merging"
    edit.reviewed_by = moderator.id
    edit.reviewed_at = func.now()
    edit.review_comment = body.comment

    await audit_repo.log_moderator_action(
        session,
        moderator_id=moderator.id,
        action="approve",
        target_type="edit",
        target_id=edit_id,
        reason=body.comment or "approved",
    )
    await audit_repo.log_audit(
        session, actor_id=moderator.id,
        action="edit.approve_requested", target=str(edit_id),
        detail={"comment": body.comment},
    )
    await session.commit()

    # сигнал воркеру ( LISTEN/NOTIFY или Redis ) — см. pipeline §3
    await _notify_worker(session, edit_id)

    return {"id": edit.id, "status": "merging", "message": "queued for merge"}


async def reject(session: AsyncSession, *, edit_id: int, moderator,
                 body: RejectIn) -> dict:
    edit = await edit_repo.get(session, edit_id)
    if edit is None:
        raise problem(404, "Not Found", "edit not found")
    if edit.status not in ("pending", "merging", "conflicted"):
        raise problem(409, "Invalid State", f"edit is {edit.status}")

    edit.status = "rejected"
    edit.reviewed_by = moderator.id
    edit.reviewed_at = func.now()
    edit.review_comment = body.comment

    await audit_repo.log_moderator_action(
        session, moderator_id=moderator.id, action="reject",
        target_type="edit", target_id=edit_id, reason=body.comment,
    )
    await audit_repo.log_audit(
        session, actor_id=moderator.id,
        action="edit.rejected", target=str(edit_id),
        detail={"comment": body.comment},
    )
    await session.commit()
    return {"id": edit.id, "status": "rejected"}


async def ban_user(session: AsyncSession, *, target_user_id: int, moderator,
                   body: BanIn) -> dict:
    target = await user_repo.get_by_id(session, target_user_id)
    if target is None:
        raise problem(404, "Not Found", "user not found")

    existing = await user_repo.active_ban(session, target_user_id)
    if existing:
        raise problem(409, "Already Banned", "user already has an active ban")

    until_at = None
    if body.until:
        try:
            until_at = datetime.fromisoformat(body.until)
            if until_at.tzinfo is None:
                until_at = until_at.replace(tzinfo=timezone.utc)
        except ValueError:
            raise problem(422, "Invalid 'until'", "must be ISO8601")

    from ..models import Ban
    session.add(Ban(
        user_id=target_user_id, banned_by=moderator.id,
        reason=body.reason, until_at=until_at,
    ))
    target.status = "banned"
    # инвалидируем активные сессии забаненного
    target.token_version = (target.token_version or 0) + 1

    # авто-reject всех pending правок забаненного
    await session.execute(
        "UPDATE suggested_edits "
        "SET status='rejected', "
        "    reviewed_by=:mod, reviewed_at=now(), "
        "    review_comment='author banned: ' || :reason "
        "WHERE author_id=:uid AND status='pending'",
        {"mod": moderator.id, "reason": body.reason, "uid": target_user_id},
    )

    await audit_repo.log_moderator_action(
        session, moderator_id=moderator.id, action="ban",
        target_type="user", target_id=target_user_id, reason=body.reason,
        meta={"until": until_at.isoformat() if until_at else None},
    )
    await audit_repo.log_audit(
        session, actor_id=moderator.id, action="user.banned",
        target=str(target_user_id), detail={"reason": body.reason},
    )
    await session.commit()
    return {"user_id": target_user_id, "status": "banned",
            "until": until_at.isoformat() if until_at else None}


async def unban_user(session: AsyncSession, *, target_user_id: int, moderator,
                     body: UnbanIn) -> dict:
    ban = await user_repo.active_ban(session, target_user_id)
    if not ban:
        raise problem(409, "Not Banned", "user has no active ban")

    ban.active = False
    target = await user_repo.get_by_id(session, target_user_id)
    if target:
        target.status = "active"

    await audit_repo.log_moderator_action(
        session, moderator_id=moderator.id, action="unban",
        target_type="user", target_id=target_user_id, reason=body.reason,
    )
    await audit_repo.log_audit(
        session, actor_id=moderator.id, action="user.unbanned",
        target=str(target_user_id), detail={"reason": body.reason},
    )
    await session.commit()
    return {"user_id": target_user_id, "status": "active"}


async def warn_user(session: AsyncSession, *, target_user_id: int, moderator,
                    body: WarningIn) -> dict:
    target = await user_repo.get_by_id(session, target_user_id)
    if target is None:
        raise problem(404, "Not Found", "user not found")

    await audit_repo.log_moderator_action(
        session, moderator_id=moderator.id, action="warning",
        target_type="user", target_id=target_user_id, reason=body.reason,
    )
    await audit_repo.log_audit(
        session, actor_id=moderator.id, action="user.warned",
        target=str(target_user_id), detail={"reason": body.reason},
    )
    await session.commit()
    return {"user_id": target_user_id, "status": "warned"}


async def set_trust(session: AsyncSession, *, target_user_id: int, moderator,
                    body: TrustIn) -> dict:
    target = await user_repo.get_by_id(session, target_user_id)
    if target is None:
        raise problem(404, "Not Found", "user not found")

    old = target.trust_level
    target.trust_level = body.trust_level

    await audit_repo.log_moderator_action(
        session, moderator_id=moderator.id, action="edit_trust",
        target_type="user", target_id=target_user_id, reason=body.reason,
        meta={"old": old, "new": body.trust_level},
    )
    await audit_repo.log_audit(
        session, actor_id=moderator.id, action="user.trust_changed",
        target=str(target_user_id),
        detail={"old": old, "new": body.trust_level, "reason": body.reason},
    )
    await session.commit()
    return {"user_id": target_user_id, "trust_level": body.trust_level}


async def change_role(session: AsyncSession, *, target_user_id: int, moderator,
                      body: RoleChangeIn) -> dict:
    target = await user_repo.get_by_id(session, target_user_id)
    if target is None:
        raise problem(404, "Not Found", "user not found")

    from ..models import Role, UserRole
    role = (await session.execute(
        select(Role).where(Role.code == body.role)
    )).scalar_one_or_none()
    if role is None:
        raise problem(404, "Not Found", "role not found")

    if body.granted:
        if role not in target.roles:
            target.roles.append(role)
            session.add(UserRole(
                user_id=target_user_id, role_id=role.id, granted_by=moderator.id,
            ))
    else:
        if role in target.roles:
            target.roles.remove(role)

    await audit_repo.log_moderator_action(
        session, moderator_id=moderator.id, action="role_change",
        target_type="user", target_id=target_user_id,
        reason=f"{'grant' if body.granted else 'revoke'} {body.role}",
        meta={"role": body.role, "granted": body.granted},
    )
    await session.commit()
    return {"user_id": target_user_id, "role": body.role,
            "granted": body.granted}


async def _notify_worker(session: AsyncSession, edit_id: int) -> None:
    """Postgres LISTEN/NOTIFY → воркер сразу подхватит правку (см. pipeline §3)."""
    try:
        from sqlalchemy import text
        await session.execute(text("SELECT pg_notify('edit_merge', :eid)"),
                              {"eid": edit_id})
        await session.commit()
    except Exception:
        # если notify недоступен — воркер подберёт по polling'у
        pass