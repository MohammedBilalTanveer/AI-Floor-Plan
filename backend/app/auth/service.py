"""Authentication use cases.

Security properties
* Passwords: Argon2id, policy-checked, re-hashed when parameters change; unknown emails are still
  verified against a dummy hash so every sign-in costs the same.
* Sign-in errors are specific (not registered / Google-only account / wrong password with attempts
  left / locked) because sign-up already reveals whether an email exists. After ``max_failed_logins``
  failures an account is locked for ``lockout_minutes``; per-IP rate limits apply on top (see routes).
* Sessions: short-lived JWT access token (memory only on the client) + opaque refresh token in an
  httpOnly SameSite=Strict cookie, stored hashed. Refresh tokens rotate on every use; presenting an
  already-rotated token revokes every session of that user (token theft detection).
* Google: ID tokens are verified server-side (signature, audience = our client ID, issuer, expiry,
  verified email) before an account is created or linked.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Callable

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.auth.security import (
    TokenService,
    check_password_policy,
    hash_password,
    hash_refresh_token,
    needs_rehash,
    new_refresh_token,
    verify_password,
)
from app.auth.store import UserStore, utcnow
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger

log = get_logger("auth")
# Two tabs refreshing at the same moment present the same token; that is not theft.
ROTATION_GRACE_SECONDS = 30


# ------------------------------------------------------------------ contracts
class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Enter your name")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class GoogleRequest(BaseModel):
    credential: str = Field(min_length=20, max_length=4096)


class UserPublic(BaseModel):
    id: str
    name: str
    email: str
    avatar_url: str | None = None
    providers: list[str]
    email_verified: bool
    created_at: str


class AuthResult(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic


@dataclass
class Issued:
    result: AuthResult
    refresh_token: str


def public(u: dict) -> UserPublic:
    return UserPublic(id=u["id"], name=u.get("name") or u["email"].split("@")[0], email=u["email"],
                      avatar_url=u.get("avatar_url"), providers=u.get("providers", []),
                      email_verified=bool(u.get("email_verified")), created_at=u["created_at"].isoformat())


def normalize_email(email: str) -> str:
    return email.strip().lower()


GoogleVerifier = Callable[[str, str], dict]


def verify_google_token(credential: str, client_id: str) -> dict:
    """Verify a Google Identity Services ID token (network call for Google's certs, cached by google-auth)."""
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token

    return id_token.verify_oauth2_token(credential, g_requests.Request(), audience=client_id, clock_skew_in_seconds=10)


class AuthService:
    def __init__(self, store: UserStore, settings: Settings, tokens: TokenService,
                 google_verifier: GoogleVerifier = verify_google_token,
                 on_first_user: Callable[[str], Any] | None = None) -> None:
        self.store = store
        self.s = settings
        self.tokens = tokens
        self.google_verifier = google_verifier
        self.on_first_user = on_first_user  # adopts pre-auth projects for the very first account

    # ------------------------------------------------------------ sessions
    async def _issue(self, user: dict, user_agent: str | None, ip: str | None) -> Issued:
        token, token_hash = new_refresh_token()
        now = utcnow()
        await self.store.insert_session({
            "token_hash": token_hash, "user_id": user["id"], "created_at": now,
            "expires_at": now + timedelta(days=self.s.refresh_token_days), "revoked_at": None, "replaced_by": None,
            "user_agent": (user_agent or "")[:200], "ip": ip,
        })
        access, ttl = self.tokens.issue_access(user["id"])
        return Issued(AuthResult(access_token=access, expires_in=ttl, user=public(user)), token)

    async def refresh(self, refresh_token: str | None, user_agent: str | None, ip: str | None) -> Issued:
        if not refresh_token:
            raise AppError(ErrorCode.SESSION_INVALID, "Please sign in.", 401)
        token_hash = hash_refresh_token(refresh_token)
        session = await self.store.find_session(token_hash)
        if session is None:
            raise AppError(ErrorCode.SESSION_INVALID, "Please sign in.", 401)
        if session.get("revoked_at") is not None:
            recent = utcnow() - session["revoked_at"] < timedelta(seconds=ROTATION_GRACE_SECONDS)
            if session.get("replaced_by") and not recent:
                # an old, already-rotated token was replayed: assume theft and end every session
                log.warning("refresh token reuse detected for user %s; revoking all sessions", session["user_id"])
                await self.store.revoke_user_sessions(session["user_id"])
            raise AppError(ErrorCode.SESSION_INVALID, "Please sign in again.", 401)
        if session["expires_at"] <= utcnow():
            raise AppError(ErrorCode.SESSION_INVALID, "Your session expired. Please sign in again.", 401)
        user = await self.store.find_by_id(session["user_id"])
        if user is None:
            raise AppError(ErrorCode.SESSION_INVALID, "Please sign in.", 401)
        issued = await self._issue(user, user_agent, ip)
        await self.store.update_session(token_hash, {"revoked_at": utcnow(),
                                                     "replaced_by": hash_refresh_token(issued.refresh_token)})
        return issued

    async def logout(self, refresh_token: str | None) -> None:
        if refresh_token:
            await self.store.update_session(hash_refresh_token(refresh_token), {"revoked_at": utcnow()})

    async def logout_everywhere(self, user_id: str) -> None:
        await self.store.revoke_user_sessions(user_id)

    async def current_user(self, access_token: str) -> UserPublic:
        user = await self.store.find_by_id(self.tokens.read_access(access_token))
        if user is None:
            raise AppError(ErrorCode.UNAUTHENTICATED, "Please sign in.", 401)
        return public(user)

    # ------------------------------------------------------------ password
    async def signup(self, req: SignupRequest, user_agent: str | None, ip: str | None) -> Issued:
        email = normalize_email(req.email)
        check_password_policy(req.password, email, req.name)
        first = await self.store.count_users() == 0
        now = utcnow()
        user = await self.store.insert_user({
            "email": email, "name": req.name, "password_hash": hash_password(req.password), "google_sub": None,
            "avatar_url": None, "providers": ["password"], "email_verified": False,
            "failed_logins": 0, "locked_until": None, "created_at": now, "last_login_at": now,
        })
        log.info("user signed up: %s", user["id"])
        if first and self.on_first_user:
            self.on_first_user(user["id"])
        return await self._issue(user, user_agent, ip)

    async def login(self, req: LoginRequest, user_agent: str | None, ip: str | None) -> Issued:
        # Errors say exactly what went wrong (unknown email, Google-only account, wrong password, locked).
        # Sign-up already reveals whether an email is registered, so this exposes nothing new; per-IP rate
        # limits and the per-account lockout bound guessing.
        email = normalize_email(req.email)
        user = await self.store.find_by_email(email)
        if user is None:
            verify_password(None, req.password)  # equalise timing
            raise AppError(ErrorCode.ACCOUNT_NOT_FOUND, "No account is registered with this email address.", 401,
                           fields=["email"], suggestion="Check the spelling, or create a free account.")
        now = utcnow()
        locked = user.get("locked_until")
        if locked is not None and locked > now:
            raise self._locked(locked - now)
        if not user.get("password_hash"):
            verify_password(None, req.password)
            raise AppError(ErrorCode.USE_GOOGLE_SIGN_IN,
                           "This email is registered with Google sign-in, so it has no password.", 401,
                           fields=["email"], suggestion="Use the “Continue with Google” button instead.")
        if not verify_password(user["password_hash"], req.password):
            updated = await self.store.update_user(user["id"], {}, inc={"failed_logins": 1})
            failures = (updated or {}).get("failed_logins", 0)
            if failures >= self.s.max_failed_logins:
                await self.store.update_user(user["id"], {
                    "locked_until": now + timedelta(minutes=self.s.lockout_minutes), "failed_logins": 0})
                log.warning("account locked after repeated failures: %s", user["id"])
                raise self._locked(timedelta(minutes=self.s.lockout_minutes))
            left = self.s.max_failed_logins - failures
            raise AppError(ErrorCode.INVALID_CREDENTIALS, "Incorrect password.", 401, fields=["password"],
                           details={"attempts_left": left},
                           suggestion=(f"{left} attempt{'s' if left != 1 else ''} left before sign-in is paused for "
                                       f"{self.s.lockout_minutes} minutes." if left <= 3 else "Check your password and try again."))
        fields: dict = {"failed_logins": 0, "locked_until": None, "last_login_at": now}
        if needs_rehash(user["password_hash"]):
            fields["password_hash"] = hash_password(req.password)
        user = await self.store.update_user(user["id"], fields) or user
        return await self._issue(user, user_agent, ip)

    @staticmethod
    def _locked(remaining: timedelta) -> AppError:
        minutes = max(1, int(remaining.total_seconds() // 60) + (1 if remaining.total_seconds() % 60 else 0))
        return AppError(ErrorCode.ACCOUNT_LOCKED, "Too many incorrect passwords — sign-in is paused for your security.", 423,
                        details={"retry_after_minutes": minutes},
                        suggestion=f"Try again in {minutes} minute{'s' if minutes != 1 else ''}.")

    # ------------------------------------------------------------ google
    async def google(self, req: GoogleRequest, user_agent: str | None, ip: str | None) -> Issued:
        if not self.s.google_client_id:
            raise AppError(ErrorCode.PROVIDER_NOT_ENABLED, "Google sign-in isn't set up on this server yet.", 400,
                           suggestion="Use your email and password for now.")
        try:
            info = await asyncio.to_thread(self.google_verifier, req.credential, self.s.google_client_id)
        except Exception as e:  # ValueError for bad tokens, transport errors for network problems
            log.info("google token rejected: %s", type(e).__name__)
            raise AppError(ErrorCode.GOOGLE_AUTH_FAILED, "Google sign-in didn't complete.", 401,
                           suggestion="Please try again, or use your email and password.")
        if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
            raise AppError(ErrorCode.GOOGLE_AUTH_FAILED, "Google sign-in didn't complete.", 401,
                           suggestion="Please try again, or use your email and password.")
        if not info.get("email") or not info.get("email_verified"):
            raise AppError(ErrorCode.GOOGLE_AUTH_FAILED, "Your Google account's email address is not verified.", 401,
                           suggestion="Verify your email with Google, or sign up with email and password.")
        sub = str(info["sub"])
        email = normalize_email(info["email"])
        now = utcnow()
        user = await self.store.find_by_google_sub(sub)
        if user is None:
            existing = await self.store.find_by_email(email)
            if existing is not None:
                # link: Google has verified ownership of this email address
                user = await self.store.update_user(existing["id"], {
                    "google_sub": sub, "email_verified": True, "avatar_url": existing.get("avatar_url") or info.get("picture"),
                    "last_login_at": now, "failed_logins": 0, "locked_until": None,
                }, add_to_set={"providers": "google"})
            else:
                first = await self.store.count_users() == 0
                user = await self.store.insert_user({
                    "email": email, "name": info.get("name") or email.split("@")[0], "password_hash": None,
                    "google_sub": sub, "avatar_url": info.get("picture"), "providers": ["google"],
                    "email_verified": True, "failed_logins": 0, "locked_until": None,
                    "created_at": now, "last_login_at": now,
                })
                if first and self.on_first_user:
                    self.on_first_user(user["id"])
        else:
            user = await self.store.update_user(user["id"], {"last_login_at": now}) or user
        assert user is not None
        return await self._issue(user, user_agent, ip)
