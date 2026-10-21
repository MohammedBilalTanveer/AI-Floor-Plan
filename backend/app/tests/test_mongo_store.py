"""MongoUserStore against a real MongoDB (skipped when none is reachable). Uses a throwaway database."""
import asyncio
import uuid
from datetime import timedelta

import pytest
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from app.auth.security import TokenService
from app.auth.service import AuthService, LoginRequest, SignupRequest
from app.auth.store import MongoUserStore, utcnow
from app.core.errors import AppError

from .conftest import settings

URL = "mongodb://localhost:27017"


def _mongo_up() -> bool:
    try:
        MongoClient(URL, serverSelectionTimeoutMS=800).admin.command("ping")
        return True
    except PyMongoError:
        return False


pytestmark = pytest.mark.skipif(not _mongo_up(), reason="MongoDB not reachable on localhost:27017")


def test_mongo_store_end_to_end():
    db_name = f"planwright_test_{uuid.uuid4().hex[:8]}"
    s = settings(auth_store="mongo", mongodb_url=URL, mongodb_db=db_name)

    async def scenario():
        store = MongoUserStore(s)
        await store.init()
        svc = AuthService(store, s, TokenService(s))
        try:
            issued = await svc.signup(SignupRequest(name="Asha", email="Asha@Example.com", password="Plan2026x"), "ua", "1.1.1.1")
            uid = issued.result.user.id
            with pytest.raises(AppError) as e:
                await svc.signup(SignupRequest(name="Dup", email="asha@example.com", password="Plan2026x"), None, None)
            assert e.value.code.value == "EMAIL_TAKEN"  # unique index
            logged = await svc.login(LoginRequest(email="asha@example.com", password="Plan2026x"), None, None)
            assert logged.result.user.id == uid
            rotated = await svc.refresh(logged.refresh_token, None, None)
            assert rotated.refresh_token != logged.refresh_token
            assert (await svc.current_user(rotated.result.access_token)).email == "asha@example.com"
            for _ in range(5):
                with pytest.raises(AppError):
                    await svc.login(LoginRequest(email="asha@example.com", password="Wrong2026x"), None, None)
            user = await store.find_by_id(uid)
            assert user["locked_until"] > utcnow()
            assert user["locked_until"] - utcnow() <= timedelta(minutes=s.lockout_minutes)
            raw = await store.sessions.find_one({"user_id": uid})
            assert "token_hash" in raw and len(raw["token_hash"]) == 64  # only the hash is stored
            names = [ix["name"] async for ix in await store.users.list_indexes()]
            assert "email_unique" in names and "google_sub_unique" in names
        finally:
            await store.client.drop_database(db_name)
            await store.close()

    asyncio.run(scenario())
