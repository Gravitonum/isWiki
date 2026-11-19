# app/routers/edits.py
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..deps import CurrentUser, get_current_user, ModeratorDep, rate_limit
from ..errors import problem
from ..repositories import edits as edit_repo
from ..schemas.edits import EditCreateIn, EditOut
from ..schemas.common import paginate
from ..services import edit_service

router = APIRouter(prefix="/edits", tags=["edits"])


@router.post("", response_model=dict, status_code=201)
@rate_limit("10/hour")
async def create_edit(request: Request, body: EditCreateIn,
                       user: CurrentUser = Depends(get_current_user),
                       session: AsyncSession = Depends(get_session)):
    """Создать правку существующей страницы → в очередь модерации."""
    result = await edit_service.submit_edit(session, author=user, body=body)
    return result


@router.get("/mine", response_model=dict)
async def my_edits(status: str | None = Query(default=None),
                   page: int = Query(default=1, ge=1),
                   page_size: int = Query(default=20, ge=1, le=100),
                   user: CurrentUser = Depends(get_current_user),
                   session: AsyncSession = Depends(get_session)):
    offset, limit = paginate(page, page_size)
    items, total = await edit_repo.list_by_author(
        session, user.id, status=status, offset=offset, limit=limit)
    return {"items": [_edit_out(e) for e in items], "total": total}


@router.get("/{edit_id}", response_model=dict)
async def get_edit(edit_id: int,
                   user: CurrentUser = Depends(get_current_user),
                   session: AsyncSession = Depends(get_session)):
    edit = await edit_repo.get(session, edit_id)
    if edit is None:
        raise problem(404, "Not Found", "edit not found")
    # автор видит свою, модератор — любую
    if edit.author_id != user.id and not ({"moderator", "admin"} & user.roles):
        raise problem(403, "Forbidden", "not your edit")
    return _edit_out(edit)


@router.delete("/{edit_id}", status_code=204)
async def withdraw_edit(edit_id: int,
                        user: CurrentUser = Depends(get_current_user),
                        session: AsyncSession = Depends(get_session)):
    edit = await edit_repo.get(session, edit_id)
    if edit is None:
        raise problem(404, "Not Found", "edit not found")
    if edit.author_id != user.id:
        raise problem(403, "Forbidden", "not your edit")
    if edit.status != "pending":
        raise problem(409, "Invalid State", f"edit is {edit.status}")
    edit.status = "withdrawn"
    from ..repositories import audit as audit_repo
    await audit_repo.log_audit(session, actor_id=user.id,
                                action="edit.withdrawn", target=str(edit_id))
    await session.commit()


@router.get("/{edit_id}/diff")
async def edit_diff(edit_id: int,
                    user: CurrentUser = Depends(get_current_user),
                    session: AsyncSession = Depends(get_session)):
    edit = await edit_repo.get(session, edit_id)
    if edit is None:
        raise problem(404, "Not Found", "edit not found")
    if edit.author_id != user.id and not ({"moderator", "admin"} & user.roles):
        raise problem(403, "Forbidden", "not your edit")
    # diff считаем на лету: base_commit..proposed_md
    import difflib
    from ..routers.pages import _read_content_from_repo
    base_content = ""
    if edit.base_commit:
        # в MVP — просто текущий файл; в проде — git show base_commit:path
        page = edit.page
        base_content = _read_content_from_repo(page.path)
    proposed_lines = edit.proposed_md.splitlines(keepends=True)
    base_lines = base_content.splitlines(keepends=True)
    diff = "".join(difflib.unified_diff(
        base_lines, proposed_lines,
        fromfile=f"a/{edit.page.path}",
        tofile=f"b/{edit.page.path}",
    ))
    return {"edit_id": edit.id, "diff": diff}


@router.get("/{edit_id}/preview")
async def edit_preview(edit_id: int,
                       _mod: CurrentUser = ModeratorDep,
                       session: AsyncSession = Depends(get_session)):
    """Выдаёт preview-токен (JWT, TTL 600 с). Сборку делает worker."""
    from ..security import make_preview_token
    edit = await edit_repo.get(session, edit_id)
    if edit is None:
        raise problem(404, "Not Found", "edit not found")
    token = make_preview_token(edit.id)
    # в проде worker подхватит задачу и соберёт; здесь возвращаем URL
    return {
        "preview_url": f"https://preview.iswiki.example/{token}/",
        "expires_in": 600,
    }


def _edit_out(edit) -> dict:
    return {
        "id": edit.id,
        "page_id": edit.page_id,
        "page_slug": edit.page.slug if edit.page else None,
        "page_title": edit.page.title if edit.page else None,
        "author_id": edit.author_id,
        "author_nickname": edit.author.nickname if edit.author else None,
        "status": edit.status,
        "base_commit": edit.base_commit,
        "comment": edit.comment,
        "review_comment": edit.review_comment,
        "reviewed_by_nickname": edit.reviewer.nickname if edit.reviewer else None,
        "is_new_page": edit.is_new_page,
        "created_at": edit.created_at.isoformat() if edit.created_at else None,
        "updated_at": edit.updated_at.isoformat() if edit.updated_at else None,
    }