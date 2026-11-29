# app/security.py — argon2, HMAC-email, JWT-preview, CSRF, cookies
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone

import jwt
from passlib.context import CryptContext

from .config import get_settings

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")


# ---------- argon2 password ----------
def hash_password(raw: str) -> str:
    return pwd_context.hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(raw, hashed)
    except ValueError:
        return False


# ---------- HMAC email ----------
def email_hash(email: str) -> str:
    """HMAC-SHA256(email, server_secret) → hex. Единственная форма хранения адреса."""
    s = get_settings()
    norm = email.strip().lower()
    return hmac.new(s.server_secret.encode(), norm.encode(), hashlib.sha256).hexdigest()


def email_domain(email: str) -> str:
    return email.strip().lower().rsplit("@", 1)[-1]


def nickname_norm(nickname: str) -> str:
    return nickname.strip().lower()


# ---------- preview JWT ----------
def make_preview_token(edit_id: int, ttl_seconds: int = 600) -> str:
    s = get_settings()
    now = int(time.time())
    payload = {
        "edit_id": edit_id,
        "iat": now,
        "exp": now + ttl_seconds,
        "jti": secrets.token_urlsafe(8),
    }
    return jwt.encode(payload, s.preview_token_secret, algorithm="HS256")


def verify_preview_token(token: str) -> dict | None:
    s = get_settings()
    try:
        return jwt.decode(token, s.preview_token_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


# ---------- session cookie ----------
def make_session_token(user_id: int, token_version: int = 0,
                       ttl_seconds: int = 60 * 60 * 24 * 7) -> str:
    s = get_settings()
    now = int(time.time())
    payload = {"sub": str(user_id), "tv": token_version, "iat": now,
               "exp": now + ttl_seconds, "jti": secrets.token_urlsafe(8)}
    return jwt.encode(payload, s.session_secret, algorithm="HS256")


def verify_session_token(token: str) -> tuple[int, int] | None:
    """Возвращает (user_id, token_version) или None."""
    s = get_settings()
    try:
        data = jwt.decode(token, s.session_secret, algorithms=["HS256"])
        return int(data["sub"]), int(data.get("tv", 0))
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def set_session_cookie(response, token: str) -> None:
    response.set_cookie(
        key="session",
        value=token,
        max_age=60 * 60 * 24 * 7,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response) -> None:
    response.delete_cookie("session", path="/")


# ---------- CSRF (double-submit) ----------
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def constant_time_compare(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


# ---------- password-reset token ----------
def make_password_reset_token(email_h: str, token_version: int = 0,
                              ttl_seconds: int = 3600) -> str:
    s = get_settings()
    now = int(time.time())
    payload = {"sub": email_h, "tv": token_version, "iat": now,
               "exp": now + ttl_seconds, "jti": secrets.token_urlsafe(8)}
    return jwt.encode(payload, s.server_secret, algorithm="HS256")


def verify_password_reset_token(token: str) -> tuple[str, int] | None:
    """Возвращает (email_hash, token_version) или None."""
    s = get_settings()
    try:
        data = jwt.decode(token, s.server_secret, algorithms=["HS256"])
        return data["sub"], int(data.get("tv", 0))
    except (jwt.PyJWTError, KeyError, ValueError):
        return None