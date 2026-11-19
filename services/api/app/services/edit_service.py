# app/services/edit_service.py
from __future__ import annotations

import hashlib

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import problem
from ..repositories import pages as page_repo
from ..repositories import users as user_repo
from ..repositories import edits as edit_repo
from ..schemas.pages import NewPageIn
from ..schemas.edits import EditCreateIn


async def submit_edit(session: AsyncSession, *, author, body: EditCreateIn) -> dict:
    # 1. автор не забанен (проверено в deps, но перепроверим на случай race)
    ban = await user_repo.active_ban(session, author.id)
    if ban:
        raise problem(403, "Forbidden", "account banned",
                      type_="https://iswiki.example/errors/account-banned")

    # 2. страница существует
    page = await page_repo.get_by_id(session, body.page_id)
    if page is None:
        raise problem(404, "Not Found", "page not found")

    # 3. нет pending от того же автора на эту страницу
    if await page_repo.has_pending_from_author(session, body.page_id, author.id):
        raise problem(409, "Pending Edit Exists",
                      "you already have a pending edit for this page")

    # 4. base_commit — из pages.last_commit (или HEAD main, если None)
    base_commit = page.last_commit

    edit = await edit_repo.create_edit(
        session,
        page=page,
        author=author,
        proposed_md=body.proposed_md,
        comment=body.comment,
        base_commit=base_commit,
    )

    from ..repositories import audit as audit_repo
    await audit_repo.log_audit(
        session,
        actor_id=author.id,
        action="edit.submitted",
        target=str(edit.id),
        detail={"page_id": page.id, "base_commit": base_commit,
                "diff_hash": hashlib.sha256(
                    (body.proposed_md + str(base_commit)).encode()).hexdigest()},
    )
    await session.commit()
    return _edit_dict(edit, page, author)


async def submit_new_page(session: AsyncSession, *, author, body: NewPageIn) -> dict:
    ban = await user_repo.active_ban(session, author.id)
    if ban:
        raise problem(403, "Forbidden", "account banned")

    # slug/path не должны конфликтовать
    if await page_repo.get_by_slug(session, body.slug):
        raise problem(409, "Slug Taken", "slug already exists")
    # (проверку pending-новых со тем же slug см. vision §6.3; упрощённо — через
    #  таблицу pages; при MVP достаточно проверки выше)

    # создаём «фантомную» page-запись? нет: для new_page сначала создаём
    # suggested_edit с is_new_page=True, а page создаст worker при approve.
    # Здесь создаём минимальную «placeholder» page-запись в статусе pending через
    # отдельную таблицу draft_pages (опц.). Для простоты — используем
    # ту же pages, но с last_commit=None и пометкой в suggested_edits.
    page = await page_repo.create_draft_page(
        session, slug=body.slug, path=body.path, title=body.title,
        nav_path=body.nav_path,
    )
    edit = await edit_repo.create_edit(
        session,
        page=page,
        author=author,
        proposed_md=body.proposed_md,
        comment=body.comment,
        base_commit=None,
        is_new_page=True,
        new_nav_path=body.nav_path,
    )
    from ..repositories import audit as audit_repo
    await audit_repo.log_audit(
        session, actor_id=author.id, action="edit.submitted_new_page",
        target=str(edit.id),
        detail={"slug": body.slug, "path": body.path},
    )
    await session.commit()
    return _edit_dict(edit, page, author)


def _edit_dict(edit, page, author) -> dict:
    return {
        "id": edit.id,
        "page_id": edit.page_id,
        "page_slug": page.slug,
        "page_title": page.title,
        "author_id": edit.author_id,
        "author_nickname": author.nickname,
        "status": edit.status,
        "base_commit": edit.base_commit,
        "comment": edit.comment,
        "review_comment": edit.review_comment,
        "is_new_page": edit.is_new_page,
        "created_at": edit.created_at.isoformat() if edit.created_at else None,
        "updated_at": edit.updated_at.isoformat() if edit.updated_at else None,
    }