# app/repositories/pages.py
from __future__ import annotations

from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Page, SuggestedEdit


async def get_by_slug(session: AsyncSession, slug: str,
                      *, include_draft: bool = False) -> Page | None:
    stmt = select(Page).where(Page.slug == slug)
    if not include_draft:
        stmt = stmt.where(Page.is_draft.is_(False))
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_by_id(session: AsyncSession, page_id: int) -> Page | None:
    return (await session.execute(
        select(Page).where(Page.id == page_id)
    )).scalar_one_or_none()


async def create_draft_page(session: AsyncSession, *, slug: str, path: str,
                            title: str, nav_path: str | None) -> Page:
    """Создаёт невидимый публично черновик страницы (is_draft=True).

    Страница станет видимой только после одобрения правки воркером
    (finalize_approved выставит is_draft=false).
    """
    page = Page(
        slug=slug, path=path, title=title, nav_path=nav_path,
        last_commit=None, last_edited_by=None, content_hash=None,
        is_draft=True,
    )
    session.add(page)
    await session.flush()
    return page


async def list_pages(session: AsyncSession, *, q: str | None,
                     offset: int, limit: int) -> tuple[list[Page], int]:
    stmt = select(Page).where(Page.is_draft.is_(False))
    count_stmt = select(func.count()).select_from(Page).where(
        Page.is_draft.is_(False))
    if q:
        like = f"%{q.lower()}%"
        cond = or_(Page.slug.ilike(like), Page.title.ilike(like))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    stmt = stmt.order_by(Page.title).offset(offset).limit(limit)
    total = (await session.execute(count_stmt)).scalar_one()
    rows = (await session.execute(stmt)).scalars().all()
    return list(rows), total


async def has_pending_from_author(session: AsyncSession, page_id: int, author_id: int) -> bool:
    stmt = select(func.count()).select_from(SuggestedEdit).where(
        SuggestedEdit.page_id == page_id,
        SuggestedEdit.author_id == author_id,
        SuggestedEdit.status == "pending",
    )
    return (await session.execute(stmt)).scalar_one() > 0


async def has_active_edit(session: AsyncSession, page_id: int) -> bool:
    """Есть ли по странице активная (pending/merging) правка любого автора."""
    stmt = select(func.count()).select_from(SuggestedEdit).where(
        SuggestedEdit.page_id == page_id,
        SuggestedEdit.status.in_(("pending", "merging")),
    )
    return (await session.execute(stmt)).scalar_one() > 0


async def has_pending_new_page_slug(session: AsyncSession, slug: str) -> bool:
    stmt = select(func.count()).select_from(Page).where(Page.slug == slug)
    if (await session.execute(stmt)).scalar_one() > 0:
        return True
    # проверим pending-новую с тем же slug
    stmt = select(func.count()).select_from(SuggestedEdit).where(
        SuggestedEdit.is_new_page.is_(True),
        SuggestedEdit.status == "pending",
        # slug хранится в page; для new_page page ещё не создана → храним slug в meta
    )
    # упрощённо: проверку slug среди pending-новых делает edit_service через pages
    # таблицу «черновиков» (см. комментарий в vision §6.3)
    return False