# app/routers/auth.py
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..deps import CurrentUser, get_current_user
from ..errors import problem
from ..models import User
from ..repositories import users as repo
from ..schemas.auth import (
    LoginIn, RegisterIn, UserOut,
    PasswordResetRequestIn, PasswordResetConfirmIn, ConsentUpdateIn,
)
from ..security import (
    clear_session_cookie, make_session_token, set_session_cookie,
    new_csrf_token, CSRF_COOKIE,
    make_password_reset_token, verify_password_reset_token,
    hash_password,
)
from ..services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
async def register(body: RegisterIn,
                   response: Response,
                   session: AsyncSession = Depends(get_session)):
    data = await auth_service.register(session, body)
    token = make_session_token(data["id"], data["token_version"])
    set_session_cookie(response, token)
    response.set_cookie(CSRF_COOKIE, new_csrf_token(), httponly=False,
                        secure=True, samesite="lax", path="/")
    return data


@router.post("/login", response_model=UserOut)
async def login(body: LoginIn,
                response: Response,
                session: AsyncSession = Depends(get_session)):
    data = await auth_service.login(session, body)
    if data is None:
        # обезличенная ошибка (см. §5.1 db-api)
        raise problem(401, "Unauthorized", "invalid credentials")
    token = make_session_token(data["id"], data["token_version"])
    set_session_cookie(response, token)
    response.set_cookie(CSRF_COOKIE, new_csrf_token(), httponly=False,
                        secure=True, samesite="lax", path="/")
    return data


@router.post("/logout", status_code=204)
async def logout(response: Response):
    clear_session_cookie(response)
    response.delete_cookie(CSRF_COOKIE, path="/")


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser = Depends(get_current_user)):
    return {
        "id": user.id,
        "nickname": user.nickname,
        "trust_level": user.trust_level,
        "roles": sorted(user.roles),
        "status": user.status,
        "token_version": user.token_version,
    }


@router.post("/password-reset/request", status_code=202)
async def password_reset_request(body: PasswordResetRequestIn,
                                  session: AsyncSession = Depends(get_session)):
    from ..security import email_hash
    from ..repositories import users as repo
    eh = email_hash(body.email)
    # токен привязан к token_version: после сброса/смены пароля старый токен
    # становится невалидным (одноразовость).
    user = await repo.get_by_email_hash(session, eh)
    tv = user.token_version if (user and user.status != "deleted") else 0
    token = make_password_reset_token(eh, tv)
    # TODO: отправить письмо через SMTP (не логируя адрес)
    return {"message": "if the email is registered, a reset link has been sent"}


@router.post("/password-reset/confirm")
async def password_reset_confirm(body: PasswordResetConfirmIn,
                                  session: AsyncSession = Depends(get_session)):
    verified = verify_password_reset_token(body.token)
    if verified is None:
        raise problem(400, "Bad Request", "invalid or expired token")
    eh, token_version = verified
    user = await repo.get_by_email_hash(session, eh)
    if user is None or user.status == "deleted":
        raise problem(400, "Bad Request", "invalid or expired token")
    # токен одноразовый: если версия сессии изменилась — ссылка уже использована
    if user.token_version != token_version:
        raise problem(400, "Bad Request", "invalid or expired token")
    user.password_hash = hash_password(body.new_password)
    # инвалидируем все ранее выданные сессии
    user.token_version = (user.token_version or 0) + 1
    await session.commit()
    return {"message": "password updated"}


@router.post("/consent")
async def update_consent(body: ConsentUpdateIn,
                          user: CurrentUser = Depends(get_current_user),
                          session: AsyncSession = Depends(get_session)):
    # consent_version сохраняем в audit_log (см. §5.1)
    from ..repositories import audit as audit_repo
    await audit_repo.log_audit(
        session, actor_id=user.id, action="user.consent_updated",
        target=str(user.id), detail={"version": body.consent_version},
    )
    await session.commit()
    return {"status": "ok"}


@router.delete("/me", status_code=204)
async def delete_me(response: Response,
                     user: CurrentUser = Depends(get_current_user),
                     session: AsyncSession = Depends(get_session)):
    # soft-delete + обнуление хешей (см. vision §6.4)
    from sqlalchemy import update
    await session.execute(
        update(User)
        .where(User.id == user.id)
        .values(status="deleted", deleted_at=func.now(),
                email_hash="", password_hash="",
                token_version=User.token_version + 1)
    )
    # pending-правки → withdrawn
    await session.execute(
        "UPDATE suggested_edits SET status='withdrawn', "
        "review_comment='author deleted account' "
        "WHERE author_id=:uid AND status='pending'",
        {"uid": user.id},
    )
    from ..repositories import audit as audit_repo
    await audit_repo.log_audit(session, actor_id=user.id,
                                action="user.deleted", target=str(user.id))
    await session.commit()
    clear_session_cookie(response)
    response.delete_cookie(CSRF_COOKIE, path="/")