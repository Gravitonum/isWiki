# app/schemas/common.py — общие хелперы и паттерны
from __future__ import annotations

import re

# ник: 3–32 символа, буквы/цифры/подчёркивание/дефис (Unicode-friendly, кириллица ок)
re_nickname = re.compile(r"^[\w-]{3,32}$", re.UNICODE)


def paginate(page: int, page_size: int) -> tuple[int, int]:
    """(page, page_size) → (offset, limit) с дефолтами и клампом."""
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    return (page - 1) * page_size, page_size


def ok_json(data, status_code: int = 200):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=status_code, content=data)