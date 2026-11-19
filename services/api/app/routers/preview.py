# app/routers/preview.py — internal endpoint для Caddy forward_auth
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..security import verify_preview_token

router = APIRouter(prefix="/internal/preview", tags=["internal"])


@router.get("/verify")
async def verify(request: Request):
    """Caddy вызывает этот эндпоинт (forward_auth) на каждом запросе к preview.

    Ожидает:
      - заголовок Authorization: Bearer <jwt>  ИЛИ  cookie preview_token
      - либо query-параметр ?token=...

    Возвращает:
      200 + X-Preview-Jti  — токен валиден, можно отдавать /srv/previews/<jti>/
      401                    — токен отсутствует/невалиден/истёк
    """
    # 1. cookie
    token = request.cookies.get("preview_token")
    # 2. header
    if not token:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    # 3. query (для прямых ссылок)
    if not token:
        token = request.query_params.get("token")

    if not token:
        return JSONResponse(status_code=401, content={"detail": "no token"})

    payload = verify_preview_token(token)
    if payload is None:
        return JSONResponse(status_code=401, content={"detail": "invalid token"})

    jti = payload.get("jti")
    if not jti:
        return JSONResponse(status_code=401, content={"detail": "invalid token"})

    # пробрасываем jti в Caddy через заголовок
    return JSONResponse(
        status_code=200,
        content={"ok": True, "jti": jti},
        headers={"X-Preview-Jti": jti, "Cache-Control": "no-store"},
    )