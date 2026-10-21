"""Sign-up / sign-in / Google / sessions / route protection / per-user isolation (in-memory user store)."""
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth import service as auth_service
from app.auth.routes import REFRESH_COOKIE
from app.auth.security import hash_password, password_problems, verify_password
from app.main import create_app

from .conftest import app_settings, make_input

CSRF = {"X-Requested-With": "planwright"}
PW = "Plan2026x"


@pytest.fixture
def app_client():
    app = create_app(app_settings(rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000,
                              google_client_id="test-client.apps.googleusercontent.com"))
    with TestClient(app) as c:
        yield app, c


def signup(c, email="asha@example.com", name="Asha", password=PW):
    return c.post("/api/v1/auth/signup", json={"name": name, "email": email, "password": password})


def bearer(r):
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ------------------------------------------------------------------ primitives


def test_argon2_hashing_and_policy():
    h = hash_password(PW)
    assert h.startswith("$argon2id$") and PW not in h
    assert verify_password(h, PW) and not verify_password(h, "wrong-pass1") and not verify_password(None, PW)
    assert password_problems("short1")
    assert password_problems("onlyletters")
    assert password_problems("password123")
    assert password_problems("asha2026x", email="asha2026@example.com")
    assert not password_problems(PW, email="asha@example.com")


# ------------------------------------------------------------------ signup / login


def test_signup_login_me_flow(app_client):
    _, c = app_client
    r = signup(c, email="  Asha@Example.COM ")
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "asha@example.com" and body["user"]["providers"] == ["password"]
    assert "password_hash" not in r.text and REFRESH_COOKIE in r.cookies
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api/v1/auth" in cookie
    assert c.get("/api/v1/auth/me", headers=bearer(r)).json()["email"] == "asha@example.com"

    assert signup(c).json()["error"]["code"] == "EMAIL_TAKEN"
    r = c.post("/api/v1/auth/login", json={"email": "ASHA@example.com", "password": PW})
    assert r.status_code == 200 and r.json()["user"]["name"] == "Asha"


def test_weak_password_and_bad_email_rejected(app_client):
    _, c = app_client
    r = signup(c, password="password123")
    assert r.status_code == 422 and r.json()["error"]["code"] == "WEAK_PASSWORD"
    r = signup(c, email="not-an-email")
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT"


def test_login_errors_say_what_went_wrong_and_lockout(app_client):
    _, c = app_client
    signup(c)
    unknown = c.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": PW})
    assert unknown.status_code == 401 and unknown.json()["error"]["code"] == "ACCOUNT_NOT_FOUND"
    assert "No account" in unknown.json()["error"]["message"] and unknown.json()["error"]["fields"] == ["email"]

    lefts = []
    for _ in range(4):
        wrong = c.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "Wrong2026x"}).json()["error"]
        assert wrong["code"] == "INVALID_CREDENTIALS" and wrong["fields"] == ["password"]
        lefts.append(wrong["details"]["attempts_left"])
    assert lefts == [4, 3, 2, 1] and "1 attempt left" in wrong["suggestion"]
    fifth = c.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "Wrong2026x"})
    assert fifth.status_code == 423 and fifth.json()["error"]["code"] == "ACCOUNT_LOCKED"
    r = c.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": PW})  # even the right password waits
    assert r.status_code == 423 and r.json()["error"]["details"]["retry_after_minutes"] == 15


def test_auth_rate_limit():
    app = create_app(app_settings(auth_rate_limit_per_minute=3))
    with TestClient(app) as c:
        codes = [c.post("/api/v1/auth/login", json={"email": "x@example.com", "password": PW}).status_code for _ in range(4)]
    assert codes[:3] == [401, 401, 401] and codes[3] == 429


# ------------------------------------------------------------------ sessions


def test_refresh_rotation_reuse_detection_and_logout(app_client):
    app, c = app_client
    first = signup(c).cookies[REFRESH_COOKIE]
    assert c.post("/api/v1/auth/refresh").status_code == 403  # CSRF header required
    r = c.post("/api/v1/auth/refresh", headers=CSRF)
    assert r.status_code == 200 and r.json()["access_token"]
    second = r.cookies[REFRESH_COOKIE]
    assert second != first

    # replaying the rotated token after the grace window revokes every session
    store = app.state.auth.store
    old = next(s for s in store.sessions.values() if s["replaced_by"])
    old["revoked_at"] -= timedelta(seconds=auth_service.ROTATION_GRACE_SECONDS + 1)
    c.cookies.set(REFRESH_COOKIE, first, path="/api/v1/auth")
    assert c.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401
    c.cookies.set(REFRESH_COOKIE, second, path="/api/v1/auth")
    assert c.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401  # the thief's chain is dead too

    c.cookies.clear()
    r = c.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": PW})
    assert c.post("/api/v1/auth/logout", headers=CSRF).status_code == 204
    c.cookies.set(REFRESH_COOKIE, r.cookies[REFRESH_COOKIE], path="/api/v1/auth")
    assert c.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401


def test_tampered_and_expired_tokens_rejected(app_client):
    app, c = app_client
    r = signup(c)
    token = r.json()["access_token"]
    claims = jwt.decode(token, options={"verify_signature": False})
    forged = jwt.encode({**claims, "sub": "someone-else"}, "not-the-secret", algorithm="HS256")
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"}).json()["error"]["code"] == "UNAUTHENTICATED"
    secret = app.state.auth.tokens._secret
    expired = jwt.encode({**claims, "exp": claims["iat"] - 1}, secret, algorithm="HS256")
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).json()["error"]["code"] == "TOKEN_EXPIRED"
    assert c.get("/api/v1/auth/me").status_code == 401


# ------------------------------------------------------------------ google


def test_google_signin_creates_then_links(app_client, monkeypatch):
    app, c = app_client
    seen = {}

    def fake_verify(credential, client_id):
        seen["aud"] = client_id
        if credential == "bad-token-xxxxxxxxxxxxxxxx":
            raise ValueError("Wrong number of segments")
        return {"iss": "https://accounts.google.com", "sub": "g-123", "email": "Ravi@Gmail.com", "email_verified": True,
                "name": "Ravi", "picture": "https://example.com/r.png"}

    app.state.auth.google_verifier = fake_verify
    assert c.post("/api/v1/auth/google", json={"credential": "bad-token-xxxxxxxxxxxxxxxx"}).json()["error"]["code"] == "GOOGLE_AUTH_FAILED"
    r = c.post("/api/v1/auth/google", json={"credential": "good-token-xxxxxxxxxxxxxxx"})
    assert r.status_code == 200 and seen["aud"] == "test-client.apps.googleusercontent.com"
    assert r.json()["user"]["providers"] == ["google"] and r.json()["user"]["email_verified"]
    # password sign-in is not possible for a Google-only account
    err = c.post("/api/v1/auth/login", json={"email": "ravi@gmail.com", "password": PW}).json()["error"]
    assert err["code"] == "USE_GOOGLE_SIGN_IN" and "Google" in err["message"] and "Continue with Google" in err["suggestion"]

    # an existing password account with the same verified email gets Google linked, not duplicated
    signup(c, email="meera@example.com", name="Meera")
    app.state.auth.google_verifier = lambda cred, cid: {"iss": "accounts.google.com", "sub": "g-999",
                                                        "email": "meera@example.com", "email_verified": True}
    user = c.post("/api/v1/auth/google", json={"credential": "x" * 30}).json()["user"]
    assert sorted(user["providers"]) == ["google", "password"]
    assert len(app.state.auth.store.users) == 2


def test_google_unverified_email_and_disabled_provider(app_client):
    app, c = app_client
    app.state.auth.google_verifier = lambda cred, cid: {"iss": "accounts.google.com", "sub": "1", "email": "a@b.com",
                                                        "email_verified": False}
    assert c.post("/api/v1/auth/google", json={"credential": "x" * 30}).json()["error"]["code"] == "GOOGLE_AUTH_FAILED"
    app2 = create_app(app_settings())
    with TestClient(app2) as c2:
        assert c2.post("/api/v1/auth/google", json={"credential": "x" * 30}).json()["error"]["code"] == "PROVIDER_NOT_ENABLED"
        assert c2.get("/api/v1/capabilities").json()["auth"]["providers"] == ["password"]


# ------------------------------------------------------------------ protection and isolation


def test_routes_require_sign_in_and_data_is_per_user(app_client):
    _, c = app_client
    for method, path in [("get", "/api/v1/projects"), ("post", "/api/v1/requirements/validate"),
                         ("get", "/api/v1/plans/x"), ("get", "/api/v1/jobs/x"), ("post", "/api/v1/plans/generate")]:
        r = getattr(c, method)(path, **({"json": {}} if method == "post" else {}))
        assert r.status_code == 401, path
    assert c.get("/api/v1/health").status_code == 200 and c.get("/api/v1/capabilities").status_code == 200

    a = bearer(signup(c, email="a@example.com", name="Anil"))
    b = bearer(signup(c, email="b@example.com", name="Bina"))
    pa = c.post("/api/v1/projects", json={"name": "A's house"}, headers=a).json()
    assert "owner_id" not in pa
    assert [p["name"] for p in c.get("/api/v1/projects", headers=b).json()] == []
    assert c.get(f"/api/v1/projects/{pa['id']}", headers=b).status_code == 404
    assert c.delete(f"/api/v1/projects/{pa['id']}", headers=b).status_code == 404
    job = c.post("/api/v1/plans/generate", json={"requirements": make_input().model_dump()}, headers=a).json()
    assert c.get(f"/api/v1/jobs/{job['job_id']}", headers=b).status_code == 404
    assert c.get(f"/api/v1/jobs/{job['job_id']}", headers=a).status_code == 200


def test_first_account_adopts_pre_auth_projects(app_client):
    app, c = app_client
    legacy = app.state.store.create_project("Made before accounts")
    me = bearer(signup(c))
    assert [p["name"] for p in c.get("/api/v1/projects", headers=me).json()] == ["Made before accounts"]
    other = bearer(signup(c, email="z@example.com", name="Zoya"))
    assert c.get(f"/api/v1/projects/{legacy['id']}", headers=other).status_code == 404
