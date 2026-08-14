"""Security primitives: password hashing, signed session cookies, CSRF tokens."""
from __future__ import annotations

import hmac
import secrets
from hashlib import pbkdf2_hmac
from typing import Any

from itsdangerous import BadSignature, URLSafeTimedSerializer

from app.core.config import settings

try:  # argon2 preferred; falls back to PBKDF2-HMAC if the package is unavailable
    from argon2 import PasswordHasher
    from argon2.exceptions import VerifyMismatchError, VerificationError

    _argon = PasswordHasher()
    _ARGON_OK = True
except Exception:  # pragma: no cover - depends on optional package
    _argon = None
    _ARGON_OK = False

_PBKDF2_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    if _ARGON_OK:
        return _argon.hash(password)
    salt = secrets.token_bytes(16)
    digest = pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    if stored.startswith("pbkdf2$"):
        _, iters, salt_hex, digest_hex = stored.split("$")
        digest = pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iters)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    if _ARGON_OK:
        try:
            return _argon.verify(stored, password)
        except (VerifyMismatchError, VerificationError):
            return False
    return False


# ---------------------------------------------------------------- sessions
_session_serializer = URLSafeTimedSerializer(settings.SECRET_KEY, salt="aiv-session")


def create_session_token(payload: dict[str, Any], max_age: int | None = None) -> str:
    return _session_serializer.dumps(payload)


def read_session_token(token: str) -> dict[str, Any] | None:
    try:
        return _session_serializer.loads(token, max_age=settings.SESSION_MAX_AGE)
    except BadSignature:
        return None


# ------------------------------------------------------------------ CSRF
def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_valid(provided: str, expected: str | None) -> bool:
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided, expected)
