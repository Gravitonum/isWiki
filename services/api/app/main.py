# app/main.py — точка входа FastAPI
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler

from .config import get_settings
from .db import SessionFactory, dispose_engine
from .deps import limiter
from .errors import register_error_handlers, problem
from .routers import auth, pages, edits, moderation, preview, admin, chat
from .security import verify_session_token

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
    user_id = verify_session_token(token)
    if user_id is None:
        return None
    async with SessionFactory() as session:
        return await _load_user(user_id, session)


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
    log.info("starting isWiki API")
    # прогрев пула БД
    yield
    await dispose_engine()
    log.info("stopped isWiki API")


def create_app() -> FastAPI:
    app = FastAPI(
        title="isWiki API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    # UI-роуты (с серверной проверкой сессии)
    app.add_api_route("/ui/auth.html", ui_auth, methods=["GET"], include_in_schema=False)
    app.add_api_route("/ui/moderation.html", ui_moderation, methods=["GET"], include_in_schema=False)
    app.add_api_route("/ui/edit/{slug_path:path}", ui_edit, methods=["GET"], include_in_schema=False)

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