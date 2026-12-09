"""Shared test builders (fake identities only: example.com, +1555... reserved numbers)."""
import datetime as dt, uuid
from signal_platform.db import session, credits, state_machine as sm

NOW = lambda: dt.datetime.now(dt.timezone.utc)

def campaign(db, tid, ind, reserve=10, running=True, **kw):
    """Create a campaign and drive it CREATED -> VALIDATING -> RESERVED -> QUEUED -> RUNNING. Returns (cid, token, hold)."""
    cols = {"name": "c", "industry_id": ind, **kw}
    with db.app() as c, session.tenant_tx(c, tid) as t:
        cid = t.execute(f"INSERT INTO campaigns (tenant_id, {', '.join(cols)}) VALUES (%s, {', '.join(['%s'] * len(cols))}) RETURNING id",
                        (tid, *cols.values())).fetchone()["id"]
        tok = sm.transition(t, cid, 0, "CREATED", "VALIDATING")
        hold = credits.reserve_credits(t, tid, cid, reserve) if reserve else None
        tok = sm.transition(t, cid, tok, "VALIDATING", "RESERVED")
        if running:
            tok = sm.transition(t, cid, tok, "RESERVED", "QUEUED")
            tok = sm.transition(t, cid, tok, "QUEUED", "RUNNING")
    return cid, tok, hold

def cand(n=None, **kw):
    n = n or uuid.uuid4().hex[:10]
    base = {"company_domain": f"acme-{n}.example.com", "company_name": "Acme", "full_name": "Test Person", "role_title": "CMO",
            "email": f"p{n}@acme-{n}.example.com", "phone": None, "profile_url": None, "origin_class": "PUBLIC_SIGNAL",
            "country_code": "US", "signal_fingerprint": f"fp-{n}", "signal_occurred_at": NOW() - dt.timedelta(days=1)}
    base.update(kw)
    return base

def balance(db, tid):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        return t.execute("SELECT balance, reserved_credits FROM tenant_credit_balances WHERE tenant_id = %s", (tid,)).fetchone()

def count(db, tid, sql, *args):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        return t.execute(sql, args).fetchone()["n"]

def admin_count(db, sql, *args):
    with db.admin() as a:
        return a.execute(sql, args).fetchone()[0]
