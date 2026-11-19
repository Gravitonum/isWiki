# app/errors.py — RFC 7807 Problem Details + хелперы
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ProblemError(Exception):
    """Базовое приложение-специфичное исключение → Problem Details."""

    def __init__(self, status: int, title: str, detail: str, type_: str | None = None,
                 instance: str | None = None):
        self.status = status
        self.title = title
        self.detail = detail
        self.type = type_ or f"https://iswiki.example/errors/{title.lower().replace(' ', '-')}"
        self.instance = instance


def problem(status: int, title: str, detail: str, type_: str | None = None,
            instance: str | None = None) -> ProblemError:
    return ProblemError(status, title, detail, type_, instance)


def _to_problem(exc: ProblemError, request: Request) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content={
            "type": exc.type,
            "title": exc.title,
            "status": exc.status,
            "detail": exc.detail,
            "instance": str(request.url),
        },
        headers={"Cache-Control": "no-store"},
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProblemError)
    async def _problem_handler(request: Request, exc: ProblemError):
        return _to_problem(exc, request)

    @app.exception_handler(StarletteHTTPException)
    async def _http_handler(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "type": "about:blank",
                "title": exc.detail if isinstance(exc.detail, str) else "HTTP Error",
                "status": exc.status_code,
                "detail": exc.detail if isinstance(exc.detail, str) else str(exc.detail),
                "instance": str(request.url),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "type": "https://iswiki.example/errors/validation-failed",
                "title": "Validation Failed",
                "status": 422,
                "detail": "request validation failed",
                "errors": exc.errors(),
                "instance": str(request.url),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(Exception)
    async def _unhandled_handler(request: Request, exc: Exception):
        # не логируем стек наружу, но прокидываем в journald
        import logging
        logging.exception("unhandled", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={
                "type": "https://iswiki.example/errors/internal",
                "title": "Internal Server Error",
                "status": 500,
                "detail": "internal error",
                "instance": str(request.url),
            },
            headers={"Cache-Control": "no-store"},
        )