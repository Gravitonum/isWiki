# app/repositories/edits.py
from __future__ import annotations

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import SuggestedEdit, Page, User


async def get(session: AsyncSession, edit_id: int) -> SuggestedEdit | None:
    stmt = (
        select(SuggestedEdit)
        .where(SuggestedEdit.id == edit_id)
        .options(
            selectinload(SuggestedEdit.author),
            selectinload(SuggestedEdit.page),
            selectinload(SuggestedEdit.reviewer),
        )
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_edit(session: AsyncSession, *,
                      page: Page, author: User,
                      proposed_md: str, comment: str | None,
                      base_commit: str | None,
                      is_new_page: bool = False,
                      new_nav_path: str | None = None) -> SuggestedEdit:
    edit = SuggestedEdit(
        page_id=page.id,
        author_id=author.id,
        proposed_md=proposed_md,
        comment=comment,
        base_commit=base_commit,
        status="pending",
        is_new_page=is_new_page,
        new_nav_path=new_nav_path,
    )
    session.add(edit)
    await session.flush()
    return edit


async def list_by_author(session: AsyncSession, author_id: int, *,
                         status: str | None,
                         offset: int, limit: int) -> tuple[list[SuggestedEdit], int]:
    stmt = select(SuggestedEdit).where(SuggestedEdit.author_id == author_id)
    if status:
        stmt = stmt.where(SuggestedEdit.status == status)
    count_stmt = select(func.count()).select_from(SuggestedEdit).where(
        SuggestedEdit.author_id == author_id)
    if status:
        count_stmt = count_stmt.where(SuggestedEdit.status == status)
    stmt = stmt.order_by(SuggestedEdit.created_at.desc()).offset(offset).limit(limit)
    total = (await session.execute(count_stmt)).scalar_one()
    rows = (await session.execute(stmt)).scalars().all()
    return list(rows), total


async def queue(session: AsyncSession, *,
                status: str | None,
                author_id: int | None,
                page_id: int | None,
                offset: int, limit: int) -> tuple[list[SuggestedEdit], int]:
    stmt = select(SuggestedEdit)
    count_stmt = select(func.count()).select_from(SuggestedEdit)
    if status:
        stmt = stmt.where(SuggestedEdit.status == status)
        count_stmt = count_stmt.where(SuggestedEdit.status == status)
    if author_id:
        stmt = stmt.where(SuggestedEdit.author_id == author_id)
        count_stmt = count_stmt.where(SuggestedEdit.author_id == author_id)
    if page_id:
        stmt = stmt.where(SuggestedEdit.page_id == page_id)
        count_stmt = count_stmt.where(SuggestedEdit.page_id == page_id)
    stmt = (stmt.order_by(SuggestedEdit.created_at)
            .offset(offset).limit(limit)
            .options(selectinload(SuggestedEdit.page),
                     selectinload(SuggestedEdit.author)))
    total = (await session.execute(count_stmt)).scalar_one()
    rows = (await session.execute(stmt)).scalars().all()
    return list(rows), total


async def queue_counts(session: AsyncSession) -> dict[str, int]:
    stmt = select(SuggestedEdit.status, func.count()).group_by(SuggestedEdit.status)
    return {status: cnt for status, cnt in (await session.execute(stmt)).all()}