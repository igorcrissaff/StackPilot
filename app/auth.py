import hashlib
import hmac
import logging
import secrets
import threading
import time
from collections import defaultdict
from urllib.parse import urlparse

from fastapi import HTTPException, Request, status

logger = logging.getLogger(__name__)

_PBKDF2_PREFIX = "pbkdf2_sha256$"
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def hash_password(password: str, iterations: int = 200_000) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"{_PBKDF2_PREFIX}{iterations}${salt}${dk.hex()}"


def verify_password_hash(password: str, stored_hash: str) -> bool:
    try:
        scheme, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except (ValueError, TypeError):
        return False


def require_auth(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": "/login"},
        )
    return user


def verify_credentials(username: str, password: str, expected_user: str, expected_password: str) -> bool:
    user_ok = secrets.compare_digest(username.encode("utf-8"), expected_user.encode("utf-8"))
    if expected_password.startswith(_PBKDF2_PREFIX):
        pass_ok = verify_password_hash(password, expected_password)
    else:
        pass_ok = secrets.compare_digest(password.encode("utf-8"), expected_password.encode("utf-8"))
    return user_ok and pass_ok


def get_csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token or not isinstance(token, str):
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def rotate_session(request: Request, username: str, role: str = "admin") -> str:
    request.session.clear()
    request.session["user"] = username
    request.session["role"] = role
    token = secrets.token_urlsafe(32)
    request.session["csrf_token"] = token
    return token


def require_admin(request: Request) -> str:
    user = require_auth(request)
    role = request.session.get("role", "admin")
    if role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso restrito a administradores.",
        )
    return user


def _check_same_origin(request: Request) -> None:
    expected_host = request.url.netloc
    origin = request.headers.get("origin")
    if origin:
        parsed = urlparse(origin)
        if parsed.netloc != expected_host:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origem da requisição não permitida.",
            )
        return
    referer = request.headers.get("referer")
    if referer:
        parsed = urlparse(referer)
        if parsed.netloc and parsed.netloc != expected_host:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Referer da requisição não permitido.",
            )


async def require_csrf(request: Request) -> None:
    if request.method.upper() not in _UNSAFE_METHODS:
        return

    _check_same_origin(request)

    expected = request.session.get("csrf_token")
    if not expected or not isinstance(expected, str):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token CSRF ausente ou sessão expirada.",
        )

    provided = request.headers.get("x-csrf-token")
    if not provided:
        content_type = request.headers.get("content-type", "").lower()
        if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
            form = await request.form()
            raw = form.get("csrf_token")
            provided = raw if isinstance(raw, str) else None

    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token CSRF inválido.",
        )


class LoginRateLimiter:
    """Rate limiter deslizante por endereço IP para mitigar força bruta no /login."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 60) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._failures: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def _prune(self, ip: str, now: float) -> list[float]:
        cutoff = now - self.window_seconds
        recent = [ts for ts in self._failures.get(ip, []) if ts > cutoff]
        if recent:
            self._failures[ip] = recent
        else:
            self._failures.pop(ip, None)
        return recent

    def is_blocked(self, ip: str, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        with self._lock:
            return len(self._prune(ip, moment)) >= self.max_attempts

    def record_failure(self, ip: str, now: float | None = None) -> None:
        moment = time.monotonic() if now is None else now
        with self._lock:
            recent = self._prune(ip, moment)
            recent.append(moment)
            self._failures[ip] = recent

    def reset(self, ip: str) -> None:
        with self._lock:
            self._failures.pop(ip, None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()
