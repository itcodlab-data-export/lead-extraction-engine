"""API test kit: a real app on the session's PostgreSQL 16 DB + real Redis (db 15)."""
import os, uuid
import pytest, redis
from fastapi.testclient import TestClient
from signal_platform.api.app import create_app
from signal_platform.api.deps import Settings
from signal_platform.db import session
from signal_platform.security import jwt_auth, source_registry

REDIS_URL = os.environ.get("SIGNAL_REDIS_URL", "redis://localhost:6379/15")

def make_client(db):
    r = redis.Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=5)
    return TestClient(create_app(Settings(app_dsn=db.app_dsn, redis_url=None), redis=r)), r

def user(db, tid, role, login=None):
    uid = str(uuid.uuid4())
    with db.app() as c, session.tenant_tx(c, tid, "SUPER_ADMIN") as t:
        t.execute("INSERT INTO users (id, tenant_id, login, role, password_hash) VALUES (%s, %s, %s, %s, %s)",
                  (uid, tid, login or f"{role.lower()}-{uid[:6]}", role, jwt_auth.hash_password("correct horse battery")))
    return uid

def bearer(uid, tid, role):
    return {"Authorization": "Bearer " + jwt_auth.issue(uid, tid, role)}

def enable(db, tid, *names):
    with db.app() as c, session.tenant_tx(c, tid, "TENANT_ADMIN") as t:
        for n in names: source_registry.set_permission(t, tid, n, True)

@pytest.fixture(scope="module")
def world(db):
    """Two workspaces (A, B) with admin + member each, and a platform super admin."""
    a, ind = db.new_tenant("saas_b2b", credits_amount=500)
    b, _ = db.new_tenant("saas_b2b", credits_amount=300)
    plat, _ = db.new_tenant("other")
    w = {"A": a, "B": b, "P": plat, "ind": ind}
    for k, tid in (("A", a), ("B", b)):
        w[k + "_admin"] = bearer(user(db, tid, "TENANT_ADMIN"), tid, "TENANT_ADMIN")
        w[k + "_member"] = bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    w["super"] = bearer(user(db, plat, "SUPER_ADMIN"), plat, "SUPER_ADMIN")
    enable(db, a, "hiring", "ats"); enable(db, b, "hiring")
    client, r = make_client(db)
    w["client"], w["redis"] = client, r
    return w
