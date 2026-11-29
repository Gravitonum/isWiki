# app/routers/pages.py
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..deps import CurrentUser, get_current_user, ModeratorDep
from ..errors import problem
from ..repositories import pages as page_repo
from ..repositories import users as user_repo
from ..schemas.pages import PageOut, PageDetailOut, PageCreateIn, NewPageIn
from ..schemas.common import paginate
from ..services import edit_service

router = APIRouter(prefix="/pages", tags=["pages"])


@router.get("", response_model=dict)
async def list_pages(q: str | None = Query(default=None),
                     page: int = Query(default=1, ge=1),
                     page_size: int = Query(default=20, ge=1, le=100),
                     session: AsyncSession = Depends(get_session)):
    offset, limit = paginate(page, page_size)
    items, total = await page_repo.list_pages(session, q=q, offset=offset, limit=limit)
    return {
        "items": [
            PageOut(
                id=p.id, slug=p.slug, path=p.path, title=p.title,
                nav_path=p.nav_path,
                last_edited_at=p.last_edited_at.isoformat() if p.last_edited_at else None,
                last_edited_by_nickname=None,  # join для MVP опускаем
            ).model_dump() for p in items
        ],
        "total": total,
    }


@router.post("", response_model=dict, status_code=201)
async def create_page(body: PageCreateIn,
                      _mod: CurrentUser = ModeratorDep,
                      session: AsyncSession = Depends(get_session)):
    # moderator+ может создать страницу напрямую
    from ..models import Page
    from ..schemas.common import paginate  # noqa: F401
    import hashlib
    existing = await page_repo.get_by_slug(session, body.slug, include_draft=True)
    if existing:
        raise problem(409, "Slug Taken", "slug already exists")
    p = Page(slug=body.slug, path=body.path, title=body.title,
             nav_path=body.nav_path, last_commit=None,
             last_edited_by=None, content_hash=None)
    session.add(p)
    await session.commit()
    return {"id": p.id, "slug": p.slug, "path": p.path, "title": p.title}


@router.post("/{slug:path}/draft", response_model=dict, status_code=201)
async def create_draft(slug: str,
                        body: NewPageIn,
                        user: CurrentUser = Depends(get_current_user),
                        session: AsyncSession = Depends(get_session)):
    """Автор создаёт черновик правки существующей страницы."""
    # slug может содержать слэши (энергия/водяное-колесо)
    slug = slug.rstrip("/")
    page = await page_repo.get_by_slug(session, slug)
    if page is None:
        raise problem(404, "Not Found", "page not found")
    result = await edit_service.submit_edit(
        session, author=user,
        body=_edit_in_from_new(body, page.id),
    )
    return result


@router.post("/new", response_model=dict, status_code=201)
async def create_new_page(body: NewPageIn,
                          user: CurrentUser = Depends(get_current_user),
                          session: AsyncSession = Depends(get_session)):
    """Автор предлагает новую страницу (одобряет модератор → worker создаёт)."""
    result = await edit_service.submit_new_page(session, author=user, body=body)
    return result


@router.get("/{slug}/history")
async def page_history(slug: str,
                       session: AsyncSession = Depends(get_session)):
    # в MVP — заглушка; в проде читаем `git log --follow` через api-хелпер
    return {"items": []}


# ---------- helpers ----------
def _edit_in_from_new(body: NewPageIn, page_id: int):
    from ..schemas.edits import EditCreateIn
    return EditCreateIn(page_id=page_id, proposed_md=body.proposed_md,
                        comment=body.comment)


def _read_content_from_repo(path: str) -> str:
    import pathlib
    from ..config import get_settings
    p = pathlib.Path(get_settings().repo_path) / path
    try:
        return p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


# ─── catch-all GET (в самом конце, чтобы не перехватывать POST-роуты) ───
@router.get("/{slug:path}", response_model=PageDetailOut)
async def get_page(slug: str,
                   session: AsyncSession = Depends(get_session)):
    slug = slug.rstrip("/")
    p = await page_repo.get_by_slug(session, slug)
    if p is None:
        raise problem(404, "Not Found", "page not found")
    content = _read_content_from_repo(p.path)
    return PageDetailOut(
        id=p.id, slug=p.slug, path=p.path, title=p.title,
        nav_path=p.nav_path,
        last_edited_at=p.last_edited_at.isoformat() if p.last_edited_at else None,
        last_edited_by_nickname=None,
        content=content,
    )