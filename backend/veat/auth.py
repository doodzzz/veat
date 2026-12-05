"""Single-administrator authentication.

The password is stored as an scrypt hash. Sessions are opaque random tokens held
server-side (hashed) and sent as an HttpOnly, SameSite=Strict cookie.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time

from fastapi import HTTPException, Request, Response

from . import meta
from .config import get_config

COOKIE = "veat_session"
_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "dklen": 32, "maxmem": 64 * 1024 * 1024}
MIN_PASSWORD_LEN = 10

# Simple global throttle: after 5 consecutive failures, lock logins for 30 s.
_fail_lock = threading.Lock()
_failures = 0
_locked_until = 0.0


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)


def password_is_set() -> bool:
    return meta.get_setting("admin_password") is not None


def set_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LEN} characters.")
    salt = secrets.token_bytes(16)
    meta.set_setting("admin_password", {"salt": salt.hex(), "hash": _hash(password, salt).hex()})
    meta.delete_all_sessions()


def verify_password(password: str) -> bool:
    rec = meta.get_setting("admin_password")
    if not rec:
        return False
    return hmac.compare_digest(_hash(password, bytes.fromhex(rec["salt"])), bytes.fromhex(rec["hash"]))


def _token_id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def login(password: str, request: Request, response: Response) -> None:
    global _failures, _locked_until
    with _fail_lock:
        if time.time() < _locked_until:
            raise HTTPException(429, "Too many failed attempts. Try again shortly.")
    ok = verify_password(password)
    with _fail_lock:
        if not ok:
            _failures += 1
            if _failures >= 5:
                _locked_until, _failures = time.time() + 30, 0
            raise HTTPException(401, "Incorrect password.")
        _failures = 0
    token = secrets.token_urlsafe(32)
    ttl = get_config().session_hours * 3600
    meta.create_session(_token_id(token), ttl)
    response.set_cookie(
        COOKIE, token, max_age=ttl, httponly=True, samesite="strict",
        secure=request.url.scheme == "https", path="/",
    )


def logout(request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        meta.delete_session(_token_id(token))
    response.delete_cookie(COOKIE, path="/")


def is_authenticated(request: Request) -> bool:
    token = request.cookies.get(COOKIE)
    return bool(token) and meta.session_valid(_token_id(token))


def require_auth(request: Request) -> None:
    """FastAPI dependency guarding every data route."""
    if not is_authenticated(request):
        raise HTTPException(401, "Authentication required.")
