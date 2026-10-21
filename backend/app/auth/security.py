"""Password hashing (Argon2id), password policy, JWT access tokens and refresh-token helpers."""
from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger

log = get_logger("auth")

# Argon2id with the library's current recommended parameters (RFC 9106 low-memory profile).
_hasher = PasswordHasher()
# Verified against when the email is unknown, so response time does not reveal which emails exist.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

COMMON_PASSWORDS = frozenset({
    "password", "password1", "password123", "12345678", "123456789", "1234567890", "qwerty123", "qwertyuiop",
    "iloveyou", "admin123", "welcome1", "letmein1", "abc12345", "11111111", "00000000", "passw0rd",
})
ISSUER = "planwright"
AUDIENCE = "planwright-api"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(stored_hash)
    except InvalidHashError:
        return True


def password_problems(password: str, email: str = "", name: str = "") -> list[str]:
    problems = []
    if len(password) < 8:
        problems.append("at least 8 characters")
    if len(password) > 128:
        problems.append("at most 128 characters")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        problems.append("letters and numbers")
    lowered = password.lower()
    local = email.split("@")[0].lower()
    if lowered in COMMON_PASSWORDS or (len(local) >= 4 and local in lowered) or (name and name.lower() in lowered and len(name) >= 4):
        problems.append("not a common password or your name/email")
    return problems


def check_password_policy(password: str, email: str = "", name: str = "") -> None:
    problems = password_problems(password, email, name)
    if problems:
        raise AppError(ErrorCode.WEAK_PASSWORD, "Password must have " + ", ".join(problems) + ".", 422,
                       fields=["password"])


class TokenService:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        if settings.jwt_secret is not None and settings.jwt_secret.get_secret_value():
            self._secret = settings.jwt_secret.get_secret_value()
        elif settings.app_env == "production":
            raise RuntimeError("JWT_SECRET must be set in production")
        else:
            self._secret = secrets.token_urlsafe(48)
            log.warning("JWT_SECRET not set: using a random per-process secret (development only); "
                        "access tokens reset on restart and are renewed from the refresh cookie")
        if len(self._secret) < 32:
            raise RuntimeError("JWT_SECRET must be at least 32 characters")

    def issue_access(self, user_id: str) -> tuple[str, int]:
        now = datetime.now(timezone.utc)
        ttl = timedelta(minutes=self.s.access_token_minutes)
        claims = {"sub": user_id, "iat": now, "nbf": now, "exp": now + ttl, "iss": ISSUER, "aud": AUDIENCE,
                  "jti": uuid.uuid4().hex, "typ": "access"}
        return jwt.encode(claims, self._secret, algorithm="HS256"), int(ttl.total_seconds())

    def read_access(self, token: str) -> str:
        try:
            claims = jwt.decode(token, self._secret, algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER,
                                options={"require": ["exp", "iat", "sub", "iss", "aud"]})
        except jwt.ExpiredSignatureError:
            raise AppError(ErrorCode.TOKEN_EXPIRED, "Your session expired. Please sign in again.", 401)
        except jwt.PyJWTError:
            raise AppError(ErrorCode.UNAUTHENTICATED, "Please sign in.", 401)
        if claims.get("typ") != "access":
            raise AppError(ErrorCode.UNAUTHENTICATED, "Please sign in.", 401)
        return str(claims["sub"])


def new_refresh_token() -> tuple[str, str]:
    """Returns (token for the cookie, sha256 hash stored server-side)."""
    token = secrets.token_urlsafe(48)
    return token, hash_refresh_token(token)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
