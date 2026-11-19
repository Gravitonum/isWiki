# app/repositories/audit.py
from __future__ import annotations

import json

from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AuditLog, ModeratorAction


async def log_audit(session: AsyncSession, *,
                    actor_id: int | None,
                    action: str,
                    target: str | None = None,
                    detail: dict | None = None,
                    actor_ip: str | None = None) -> None:
    # detail хранится как JSON-строка в TEXT-колонке (см. миграцию 0001)
    session.add(AuditLog(
        actor_id=actor_id, action=action, target=target,
        detail=json.dumps(detail or {}, ensure_ascii=False),
        actor_ip=actor_ip,
    ))


async def log_moderator_action(session: AsyncSession, *,
                               moderator_id: int,
                               action: str,
                               target_type: str,
                               target_id: int,
                               reason: str,
                               meta: dict | None = None) -> None:
    session.add(ModeratorAction(
        moderator_id=moderator_id, action=action,
        target_type=target_type, target_id=target_id,
        reason=reason, meta=json.dumps(meta or {}, ensure_ascii=False),
    ))