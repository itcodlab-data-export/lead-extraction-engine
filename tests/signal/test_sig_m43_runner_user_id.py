"""M43 gate (F16d runner by user id): the live OSM seed run got 401 at /v1/auth/runner because the server had the runner secret but no
SIGNAL_RUNNER_TENANT_ID / SIGNAL_RUNNER_LOGIN, and the login is not readable from any route. The runner user can now be named by its
user id instead (SIGNAL_RUNNER_USER_ID, the id /v1/me shows), still inside the one configured tenant. A login, when set, wins. Anything
missing, malformed or from another tenant still fails closed with the same 401. Secrets are generated per run."""
import uuid

import pytest
from apikit import user

SECRET = "r" * 8 + uuid.uuid4().hex
HDR = {"X-Signal-Runner-Token": SECRET}
KEYS = ("SIGNAL_RUNNER_TOKEN", "SIGNAL_RUNNER_TENANT_ID", "SIGNAL_RUNNER_LOGIN", "SIGNAL_RUNNER_USER_ID")


@pytest.fixture
def env(monkeypatch):
    for k in KEYS: monkeypatch.delenv(k, raising=False)
    def set_(**kv):
        for k, v in kv.items(): monkeypatch.setenv("SIGNAL_RUNNER_" + k.upper(), v)
    return set_


def test_runner_user_named_by_id(world, db, env):
    c = world["client"]
    uid = user(db, world["A"], "TENANT_ADMIN")
    env(token=SECRET, tenant_id=world["A"], user_id=uid)
    r = c.post("/v1/auth/runner", headers=HDR)
    assert r.status_code == 200 and r.json()["tenant_id"] == world["A"] and r.json()["role"] == "TENANT_ADMIN"
    me = c.get("/v1/me", headers={"Authorization": "Bearer " + r.json()["access_token"]}).json()
    assert me["user_id"] == uid and me["tenant_id"] == world["A"]
    assert SECRET not in r.text


def test_user_of_another_tenant_or_unknown_id_fails_closed(world, db, env):
    c = world["client"]
    other = user(db, world["B"], "TENANT_ADMIN")
    env(token=SECRET, tenant_id=world["A"], user_id=other)
    assert c.post("/v1/auth/runner", headers=HDR).status_code == 401
    env(user_id=str(uuid.uuid4()))
    assert c.post("/v1/auth/runner", headers=HDR).status_code == 401
    env(user_id="not-a-uuid")
    assert c.post("/v1/auth/runner", headers=HDR).status_code == 401


def test_no_user_named_or_short_secret_fails_closed(world, db, env):
    c = world["client"]
    uid = user(db, world["A"], "TENANT_ADMIN")
    env(token=SECRET, tenant_id=world["A"])
    assert c.post("/v1/auth/runner", headers=HDR).status_code == 401
    env(token="short", user_id=uid)
    assert c.post("/v1/auth/runner", headers={"X-Signal-Runner-Token": "short"}).status_code == 401


def test_login_still_wins_when_set(world, db, env):
    c = world["client"]
    login = f"runner-{uuid.uuid4().hex[:6]}"
    by_login = user(db, world["A"], "TENANT_ADMIN", login=login)
    by_id = user(db, world["A"], "TENANT_ADMIN")
    env(token=SECRET, tenant_id=world["A"], login=login, user_id=by_id)
    r = c.post("/v1/auth/runner", headers=HDR)
    assert r.status_code == 200
    assert c.get("/v1/me", headers={"Authorization": "Bearer " + r.json()["access_token"]}).json()["user_id"] == by_login
