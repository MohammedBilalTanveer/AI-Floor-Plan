"""User and session persistence: MongoDB in the app, an in-memory twin for tests.

Collections
  users    : email (unique, lower-case), name, password_hash | null, google_sub (unique when set),
             avatar_url, providers [password|google], email_verified, failed_logins, locked_until,
             created_at, last_login_at
  sessions : token_hash (sha256 of the refresh token, unique), user_id, created_at, expires_at (TTL),
             revoked_at, replaced_by, user_agent, ip
"""
from __future__ import annotations

import copy
import uuid
from datetime import datetime, timezone
from typing import Any, Protocol

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, AsyncMongoClient
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger

log = get_logger("auth.store")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserStore(Protocol):
    async def init(self) -> None: ...
    async def close(self) -> None: ...
    async def count_users(self) -> int: ...
    async def find_by_email(self, email: str) -> dict | None: ...
    async def find_by_id(self, user_id: str) -> dict | None: ...
    async def find_by_google_sub(self, sub: str) -> dict | None: ...
    async def insert_user(self, doc: dict) -> dict: ...
    async def update_user(self, user_id: str, set_fields: dict, inc: dict | None = None,
                          add_to_set: dict | None = None) -> dict | None: ...
    async def insert_session(self, doc: dict) -> None: ...
    async def find_session(self, token_hash: str) -> dict | None: ...
    async def update_session(self, token_hash: str, set_fields: dict) -> None: ...
    async def revoke_user_sessions(self, user_id: str) -> None: ...


def _unavailable(e: Exception) -> AppError:
    log.error("mongodb error: %s", type(e).__name__)
    return AppError(ErrorCode.AUTH_UNAVAILABLE, "Sign-in is temporarily unavailable. Please try again shortly.", 503)


class MongoUserStore:
    def __init__(self, settings: Settings) -> None:
        self.client: AsyncMongoClient = AsyncMongoClient(settings.mongodb_url.get_secret_value(), tz_aware=True,
                                                         serverSelectionTimeoutMS=3000, appname="planwright")
        db = self.client[settings.mongodb_db]
        self.users = db["users"]
        self.sessions = db["sessions"]
        self._ready = False

    async def init(self) -> None:
        try:
            await self.users.create_index([("email", ASCENDING)], unique=True, name="email_unique")
            await self.users.create_index([("google_sub", ASCENDING)], unique=True, name="google_sub_unique",
                                          partialFilterExpression={"google_sub": {"$type": "string"}})
            await self.sessions.create_index([("token_hash", ASCENDING)], unique=True, name="token_unique")
            await self.sessions.create_index([("user_id", ASCENDING)], name="by_user")
            await self.sessions.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl")
            self._ready = True
        except PyMongoError as e:
            log.error("could not prepare MongoDB indexes (%s); will retry on first use", type(e).__name__)

    async def _ensure(self) -> None:
        if not self._ready:
            await self.init()
            if not self._ready:
                raise _unavailable(RuntimeError("init failed"))

    async def close(self) -> None:
        await self.client.close()

    @staticmethod
    def _out(doc: dict | None) -> dict | None:
        if doc is None:
            return None
        doc = dict(doc)
        doc["id"] = str(doc.pop("_id"))
        return doc

    @staticmethod
    def _oid(user_id: str) -> ObjectId | None:
        try:
            return ObjectId(user_id)
        except (InvalidId, TypeError):
            return None

    async def count_users(self) -> int:
        await self._ensure()
        try:
            return await self.users.count_documents({}, limit=2)
        except PyMongoError as e:
            raise _unavailable(e)

    async def find_by_email(self, email: str) -> dict | None:
        await self._ensure()
        try:
            return self._out(await self.users.find_one({"email": email}))
        except PyMongoError as e:
            raise _unavailable(e)

    async def find_by_id(self, user_id: str) -> dict | None:
        oid = self._oid(user_id)
        if oid is None:
            return None
        await self._ensure()
        try:
            return self._out(await self.users.find_one({"_id": oid}))
        except PyMongoError as e:
            raise _unavailable(e)

    async def find_by_google_sub(self, sub: str) -> dict | None:
        await self._ensure()
        try:
            return self._out(await self.users.find_one({"google_sub": sub}))
        except PyMongoError as e:
            raise _unavailable(e)

    async def insert_user(self, doc: dict) -> dict:
        await self._ensure()
        try:
            res = await self.users.insert_one(dict(doc))
        except DuplicateKeyError:
            raise AppError(ErrorCode.EMAIL_TAKEN, "An account with this email already exists.", 409,
                           fields=["email"], suggestion="Sign in instead — or use “Continue with Google” if you signed up with Google.")
        except PyMongoError as e:
            raise _unavailable(e)
        return {**doc, "id": str(res.inserted_id)}

    async def update_user(self, user_id: str, set_fields: dict, inc: dict | None = None,
                          add_to_set: dict | None = None) -> dict | None:
        oid = self._oid(user_id)
        if oid is None:
            return None
        await self._ensure()
        update: dict[str, Any] = {}
        if set_fields:
            update["$set"] = set_fields
        if inc:
            update["$inc"] = inc
        if add_to_set:
            update["$addToSet"] = add_to_set
        try:
            doc = await self.users.find_one_and_update({"_id": oid}, update, return_document=True)
        except DuplicateKeyError:
            raise AppError(ErrorCode.GOOGLE_AUTH_FAILED, "This Google account is linked to another user.", 409)
        except PyMongoError as e:
            raise _unavailable(e)
        return self._out(doc)

    async def insert_session(self, doc: dict) -> None:
        await self._ensure()
        try:
            await self.sessions.insert_one(dict(doc))
        except PyMongoError as e:
            raise _unavailable(e)

    async def find_session(self, token_hash: str) -> dict | None:
        await self._ensure()
        try:
            return await self.sessions.find_one({"token_hash": token_hash})
        except PyMongoError as e:
            raise _unavailable(e)

    async def update_session(self, token_hash: str, set_fields: dict) -> None:
        await self._ensure()
        try:
            await self.sessions.update_one({"token_hash": token_hash}, {"$set": set_fields})
        except PyMongoError as e:
            raise _unavailable(e)

    async def revoke_user_sessions(self, user_id: str) -> None:
        await self._ensure()
        try:
            await self.sessions.update_many({"user_id": user_id, "revoked_at": None}, {"$set": {"revoked_at": utcnow()}})
        except PyMongoError as e:
            raise _unavailable(e)


class MemoryUserStore:
    """Same behaviour as MongoUserStore (unique email / google_sub), in memory. Tests only."""

    def __init__(self) -> None:
        self.users: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}

    async def init(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def count_users(self) -> int:
        return len(self.users)

    async def find_by_email(self, email: str) -> dict | None:
        return copy.deepcopy(next((u for u in self.users.values() if u["email"] == email), None))

    async def find_by_id(self, user_id: str) -> dict | None:
        return copy.deepcopy(self.users.get(user_id))

    async def find_by_google_sub(self, sub: str) -> dict | None:
        return copy.deepcopy(next((u for u in self.users.values() if u.get("google_sub") == sub), None))

    async def insert_user(self, doc: dict) -> dict:
        if await self.find_by_email(doc["email"]):
            raise AppError(ErrorCode.EMAIL_TAKEN, "An account with this email already exists.", 409,
                           fields=["email"], suggestion="Sign in instead — or use “Continue with Google” if you signed up with Google.")
        uid = uuid.uuid4().hex
        self.users[uid] = {**copy.deepcopy(doc), "id": uid}
        return copy.deepcopy(self.users[uid])

    async def update_user(self, user_id: str, set_fields: dict, inc: dict | None = None,
                          add_to_set: dict | None = None) -> dict | None:
        u = self.users.get(user_id)
        if u is None:
            return None
        if "google_sub" in set_fields and any(x.get("google_sub") == set_fields["google_sub"] and x["id"] != user_id
                                              for x in self.users.values()):
            raise AppError(ErrorCode.GOOGLE_AUTH_FAILED, "This Google account is linked to another user.", 409)
        u.update(copy.deepcopy(set_fields))
        for k, v in (inc or {}).items():
            u[k] = u.get(k, 0) + v
        for k, v in (add_to_set or {}).items():
            u.setdefault(k, [])
            if v not in u[k]:
                u[k].append(v)
        return copy.deepcopy(u)

    async def insert_session(self, doc: dict) -> None:
        self.sessions[doc["token_hash"]] = copy.deepcopy(doc)

    async def find_session(self, token_hash: str) -> dict | None:
        return copy.deepcopy(self.sessions.get(token_hash))

    async def update_session(self, token_hash: str, set_fields: dict) -> None:
        if token_hash in self.sessions:
            self.sessions[token_hash].update(copy.deepcopy(set_fields))

    async def revoke_user_sessions(self, user_id: str) -> None:
        for s in self.sessions.values():
            if s["user_id"] == user_id and s.get("revoked_at") is None:
                s["revoked_at"] = utcnow()


def make_store(settings: Settings) -> UserStore:
    return MemoryUserStore() if settings.auth_store == "memory" else MongoUserStore(settings)
