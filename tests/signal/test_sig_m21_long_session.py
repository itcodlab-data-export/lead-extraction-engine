"""M21: the dashboard sign-in lasts 30 days by default (owner asked for no hourly logouts), stays configurable and clamped, and an
expired token is still refused."""
import jwt
import pytest

from signal_platform.security import jwt_auth

TID = "11111111-1111-1111-1111-111111111111"

@pytest.fixture(autouse=True)
def _secret(monkeypatch):
    import os
    if len(os.environ.get("JWT_SECRET", "")) < 32: monkeypatch.setenv("JWT_SECRET", "x" * 40)
    monkeypatch.delenv("SIGNAL_SESSION_TTL_MIN", raising=False)

def _life_min(tok):
    c = jwt.decode(tok, options={"verify_signature": False})
    return (c["exp"] - c["iat"]) / 60

def test_default_session_is_thirty_days():
    assert jwt_auth.session_minutes() == 43200
    assert _life_min(jwt_auth.issue("u", TID, "TENANT_ADMIN")) == pytest.approx(43200, abs=1)
    assert jwt_auth.verify(jwt_auth.issue("u", TID, "MEMBER")).tenant_id == TID

@pytest.mark.parametrize("raw,want", [("120", 120), ("1", 5), ("999999", 43200), ("abc", 43200), ("", 43200)])
def test_session_env_is_clamped(monkeypatch, raw, want):
    monkeypatch.setenv("SIGNAL_SESSION_TTL_MIN", raw)
    assert jwt_auth.session_minutes() == want

def test_expired_token_still_refused():
    with pytest.raises(jwt_auth.AuthError):
        jwt_auth.verify(jwt_auth.issue("u", TID, "MEMBER", ttl_minutes=-1))

def test_web_keeps_token_across_tabs():
    with open("apps/web/src/lib/api.ts", encoding="utf-8") as f:
        src = f.read()
    assert "localStorage.setItem(TOKEN_KEY" in src and "sessionStorage.removeItem(TOKEN_KEY)" in src

def test_refresh_keeps_identity_and_sign_in_time():
    import time
    old = jwt_auth.issue("u", TID, "TENANT_ADMIN", ttl_minutes=60, auth_at=int(time.time()) - 3600)
    new = jwt_auth.refresh(old)
    p, c = jwt_auth.verify(new), jwt.decode(new, options={"verify_signature": False})
    assert (p.user_id, p.tenant_id, p.role) == ("u", TID, "TENANT_ADMIN")
    assert c["auth"] == jwt.decode(old, options={"verify_signature": False})["auth"]
    assert _life_min(new) > 43000

def test_refresh_never_outlives_thirty_days_from_sign_in():
    import time
    old = jwt_auth.issue("u", TID, "MEMBER", auth_at=int(time.time()) - 43190 * 60)
    assert _life_min(jwt_auth.refresh(old)) < 15
    with pytest.raises(jwt_auth.AuthError):
        jwt_auth.refresh(jwt_auth.issue("u", TID, "MEMBER", ttl_minutes=-1))

def test_refresh_endpoint(world):
    c = world["client"]
    assert c.post("/v1/auth/refresh").status_code == 401
    assert c.post("/v1/auth/refresh", headers={"Authorization": "Bearer nope"}).status_code == 401
    r = c.post("/v1/auth/refresh", headers=world["A_member"])
    assert r.status_code == 200 and r.json()["expires_in"] == 43200 * 60
    me = c.get("/v1/me", headers={"Authorization": "Bearer " + r.json()["access_token"]}).json()
    assert me["tenant_id"] == world["A"] and me["role"] == "MEMBER"
