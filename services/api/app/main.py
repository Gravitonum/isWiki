# app/main.py — точка входа FastAPI
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler

from .config import get_settings, validate_security_config
from .db import SessionFactory, dispose_engine
from .deps import limiter
from .errors import register_error_handlers, problem
from .routers import auth, pages, edits, moderation, preview, admin, chat
from .security import (
    CSRF_COOKIE, CSRF_HEADER, constant_time_compare, verify_session_token,
)

settings = get_settings()
logging.basicConfig(level=settings.log_level.upper())
log = logging.getLogger("iswiki.api")

_static_dir = Path(__file__).parent / "static" / "ui"


async def _try_current_user(request: Request):
    """Проверяет сессию без Depends — для UI-роутов, чтобы отдавать redirect вместо 401."""
    from .deps import _load_user
    token = request.cookies.get("session")
    if not token:
        return None
    verified = verify_session_token(token)
    if verified is None:
        return None
    user_id, token_version = verified
    async with SessionFactory() as session:
        return await _load_user(user_id, token_version, session)


async def ui_auth():
    return FileResponse(str(_static_dir / "auth.html"))


async def ui_moderation(request: Request):
    user = await _try_current_user(request)
    if user is None or not ({"moderator", "admin"} & user.roles):
        return RedirectResponse("/ui/auth.html?next=/ui/moderation.html", status_code=302)
    return FileResponse(str(_static_dir / "moderation.html"))


async def ui_edit(request: Request, slug_path: str):
    user = await _try_current_user(request)
    if user is None:
        return RedirectResponse(f"/ui/auth.html?next=/ui/edit/{slug_path}", status_code=302)
    return FileResponse(str(_static_dir / "edit.html"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # fail-fast на пустых/дефолтных секретах (см. config.validate_security_config)
    validate_security_config(get_settings())
    log.info("starting isWiki API")
    # прогрев пула БД
    yield
    await dispose_engine()
    log.info("stopped isWiki API")


# Эндпоинты, которые не требуют CSRF-токена: анонимные (chat) или те, что
# только устанавливают сессию/сбрасывают пароль (до появления сессии).
_CSRF_EXEMPT_PATHS = frozenset({
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/logout",
    "/api/v1/auth/password-reset/request",
    "/api/v1/auth/password-reset/confirm",
    "/api/v1/chat/completions",
})


def create_app() -> FastAPI:
    app = FastAPI(
        title="isWiki API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.docs_enabled else None,
    )

    # UI-роуты (с серверной проверкой сессии)
    app.add_api_route("/ui/auth.html", ui_auth, methods=["GET"], include_in_schema=False)
    app.add_api_route("/ui/moderation.html", ui_moderation, methods=["GET"], include_in_schema=False)
    app.add_api_route("/ui/edit/{slug_path:path}", ui_edit, methods=["GET"], include_in_schema=False)

    # CSRF: double-submit токен для аутентифицированных небезопасных запросов.
    # Проверяем только когда есть сессия — анонимные флоу (chat, reset) не ломаем.
    @app.middleware("http")
    async def csrf_guard(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} \
                and request.url.path.startswith("/api/v1") \
                and request.cookies.get("session") \
                and request.url.path not in _CSRF_EXEMPT_PATHS:
            cookie = request.cookies.get(CSRF_COOKIE, "")
            header = request.headers.get(CSRF_HEADER, "")
            if not cookie or not header or not constant_time_compare(cookie, header):
                return JSONResponse(
                    status_code=403,
                    content={
                        "type": "https://iswiki.example/errors/csrf",
                        "title": "Forbidden",
                        "status": 403,
                        "detail": "missing or invalid CSRF token",
                        "instance": str(request.url),
                    },
                    headers={"Cache-Control": "no-store"},
                )
        return await call_next(request)

    # CORS — только с основного домена
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins.split(","),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # rate limiter
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # RFC 7807 / общие обработчики ошибок
    register_error_handlers(app)

    # роутеры
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(pages.router, prefix="/api/v1")
    app.include_router(edits.router, prefix="/api/v1")
    app.include_router(moderation.router, prefix="/api/v1")
    app.include_router(admin.router, prefix="/api/v1")
    app.include_router(preview.router, prefix="/api/v1")  # internal, но под тем же префиксом
    app.include_router(chat.router, prefix="/api/v1")

    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    async def readyz():
        # здесь можно добавить проверку БД (SELECT 1)
        return {"status": "ok"}

    return app


app = create_app()