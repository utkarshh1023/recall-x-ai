from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.main import app
from app.models import AuditLog, AuthToken, User


def test_register_login_and_profile(user):
    assert user.get("/api/account").json()["email"] == user.email
    r = TestClient(app).post("/api/auth/login", json={"email": user.email.upper(), "password": user.password})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_duplicate_email_and_weak_password(user):
    c = TestClient(app)
    assert c.post("/api/auth/register", json={"email": user.email, "name": "x", "password": "long enough pw"}).status_code == 409
    assert c.post("/api/auth/register", json={"email": "a@example.com", "name": "x", "password": "short"}).status_code == 422


def test_wrong_password_and_unknown_user_look_the_same(user):
    c = TestClient(app)
    a = c.post("/api/auth/login", json={"email": user.email, "password": "wrong password"})
    b = c.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong password"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_password_is_hashed_and_failures_are_audited(user, db):
    TestClient(app).post("/api/auth/login", json={"email": user.email, "password": "nope nope nope"})
    row = db.scalar(select(User).where(User.email == user.email))
    assert user.password not in row.password_hash and row.password_hash.startswith("$2")
    assert "login_failed" in db.scalars(select(AuditLog.action).where(AuditLog.user_id == user.id)).all()


@pytest.mark.parametrize("claims,key", [
    ({"type": "access", "ver": 0}, "another-secret-key-that-is-long-enough"),
    ({"type": "refresh", "ver": 0}, None),
    ({"type": "access", "ver": 9}, None),
    ({"type": "access", "ver": 0, "exp": datetime.now(UTC) - timedelta(minutes=1)}, None)])
def test_forged_or_expired_tokens_are_rejected(user, claims, key):
    payload = {"sub": user.id, "exp": datetime.now(UTC) + timedelta(minutes=5)} | claims
    token = jwt.encode(payload, key or get_settings().secret_key, algorithm="HS256")
    assert TestClient(app).get("/api/account", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_unsigned_token_is_rejected(user):
    token = jwt.encode({"sub": user.id, "type": "access", "ver": 0, "exp": datetime.now(UTC) + timedelta(minutes=5)}, None, algorithm="none")
    assert TestClient(app).get("/api/account", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_refresh_rotates_and_reuse_ends_every_session(user, db):
    old = user.client.cookies.get("recallx_refresh")
    assert user.post("/api/auth/refresh").status_code == 200
    new = user.client.cookies.get("recallx_refresh")
    assert new != old
    from app.core.security import token_digest
    row = db.scalar(select(AuthToken).where(AuthToken.token_hash == token_digest(old)))
    row.used_at = row.used_at - timedelta(minutes=5)
    db.commit()
    thief = TestClient(app, cookies={"recallx_refresh": old})
    assert thief.post("/api/auth/refresh").status_code == 204
    assert user.post("/api/auth/refresh").status_code == 204


def test_no_session_is_not_an_error():
    r = TestClient(app).post("/api/auth/refresh")
    assert r.status_code == 204 and r.content == b""


def test_password_reset_flow(user, monkeypatch):
    links = []
    monkeypatch.setattr("app.api.auth.send_reset", lambda address, link: links.append(link))
    c = TestClient(app)
    known = c.post("/api/auth/password/forgot", json={"email": user.email})
    unknown = c.post("/api/auth/password/forgot", json={"email": "nobody@example.com"})
    assert known.json() == unknown.json() and len(links) == 1
    token = links[0].split("token=")[1]
    assert c.post("/api/auth/password/reset", json={"token": token, "password": "a brand new password"}).status_code == 204
    assert c.post("/api/auth/password/reset", json={"token": token, "password": "a brand new password"}).status_code == 400
    assert user.get("/api/account").status_code == 401, "old access tokens must stop working"
    assert c.post("/api/auth/login", json={"email": user.email, "password": "a brand new password"}).status_code == 200


def test_auth_rate_limit(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_rate_limit_per_minute", 0)
    assert TestClient(app).post("/api/auth/login", json={"email": "a@b.com", "password": "x"}).status_code == 429


def test_login_limit_per_account_from_many_addresses(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_rate_limit_per_minute", 3)
    body = {"email": "many-addresses@example.com", "password": "wrong"}
    codes = [TestClient(app, client=(f"10.9.0.{i}", 1)).post("/api/auth/login", json=body).status_code for i in range(8)]
    assert codes[0] == 401 and codes[-1] == 429


def test_registration_can_be_closed(monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    body = {"email": "late@example.com", "name": "Late", "password": "a long enough password"}
    assert TestClient(app).post("/api/auth/register", json=body).status_code == 403


def test_production_refuses_the_default_secret():
    with pytest.raises(ValueError):
        Settings(environment="production", secret_key="dev-only-secret-change-me-0123456789abcdef")


def test_admin_endpoint_needs_role(user, db):
    assert user.get("/api/admin/overview").status_code == 403
    db.get(User, user.id).role = "admin"
    db.commit()
    body = user.get("/api/admin/overview").json()
    assert body["users"] >= 1 and "email" not in str(body["audit"])
