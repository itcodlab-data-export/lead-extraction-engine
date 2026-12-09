"""M1 gate: RLS penetration + pooled zero-leak (SIG-04), credit race/rollback/reaper (SIG-09), idempotency (SIG-23)."""
import threading, uuid
import psycopg, pytest
from signal_platform.db import session, credits, idempotency
import sigkit as K

def test_cross_tenant_rls_and_empty_context(db):
    a, ind = db.new_tenant(credits_amount=50)
    b, _ = db.new_tenant(credits_amount=70)
    with db.app() as c:
        with session.tenant_tx(c, a) as t:
            rows = t.execute("SELECT tenant_id, balance FROM tenant_credit_balances").fetchall()
            assert [str(r["tenant_id"]) for r in rows] == [a]
            assert t.execute("SELECT count(*) AS n FROM credit_ledger WHERE tenant_id = %s", (b,)).fetchone()["n"] == 0
            with pytest.raises(psycopg.errors.InsufficientPrivilege):   # WITH CHECK blocks writing B's rows
                with t.transaction(): t.execute("INSERT INTO tenant_blocklist (tenant_id, category, match_type, value) VALUES (%s,'COMPETITOR','DOMAIN','x.example.com')", (b,))
        for table in ("tenant_credit_balances", "credit_ledger", "tenants", "campaigns", "contacts", "campaign_events"):
            assert c.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0, table   # no context = 0 rows

def test_pooled_connection_reuse_zero_leak(db):
    a, _ = db.new_tenant(credits_amount=1)
    b, _ = db.new_tenant(credits_amount=1)
    with db.app() as c:                     # one physical connection reused like a pool
        with session.tenant_tx(c, a) as t: assert session.current_tenant(t) == a
        assert session.current_tenant(c) is None
        with session.tenant_tx(c, b) as t: assert [str(r["tenant_id"]) for r in t.execute("SELECT tenant_id FROM tenant_credit_balances")] == [b]
        try:
            with session.tenant_tx(c, a): raise RuntimeError("boom")
        except RuntimeError: pass
        assert session.current_tenant(c) is None
        assert c.execute("SELECT count(*) AS n FROM tenant_credit_balances").fetchone()["n"] == 0

def test_tenant_context_rejects_non_uuid(db):
    with db.app() as c, pytest.raises(ValueError):
        with session.tenant_tx(c, "x'; DROP TABLE tenants; --"): pass

def test_concurrent_credit_race_one_wins(db):
    tid, ind = db.new_tenant(credits_amount=100)
    c1, _, _ = K.campaign(db, tid, ind, reserve=0, running=False)
    c2, _, _ = K.campaign(db, tid, ind, reserve=0, running=False)
    barrier, results = threading.Barrier(2), []
    def go(cid):
        with db.app() as c:
            try:
                with session.tenant_tx(c, tid) as t:
                    barrier.wait(); credits.reserve_credits(t, tid, cid, 100); results.append("ok")
            except credits.InsufficientCredits: results.append("insufficient")
    ts = [threading.Thread(target=go, args=(x,)) for x in (c1, c2)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(results) == ["insufficient", "ok"]
    b = K.balance(db, tid)
    assert b["balance"] == 100 and b["reserved_credits"] == 100 and b["balance"] >= b["reserved_credits"]

def test_db_check_blocks_over_reservation_even_if_code_bypassed(db):
    tid, _ = db.new_tenant(credits_amount=5)
    with db.app() as c, pytest.raises(psycopg.errors.CheckViolation):
        with session.tenant_tx(c, tid) as t: t.execute("UPDATE tenant_credit_balances SET reserved_credits = 6")

def test_release_and_expired_hold_reaper(db):
    tid, ind = db.new_tenant(credits_amount=20)
    cid, tok, hold = K.campaign(db, tid, ind, reserve=10)
    assert K.balance(db, tid)["reserved_credits"] == 10
    with db.admin() as a: a.execute("UPDATE credit_holds SET expires_at = now() - interval '1 minute' WHERE id = %s", (hold,))
    with db.app() as c, session.tenant_tx(c, tid) as t: assert credits.reap_expired_holds(t, tid) == 10
    b = K.balance(db, tid); assert (b["balance"], b["reserved_credits"]) == (20, 0)
    assert K.count(db, tid, "SELECT count(*) AS n FROM credit_holds WHERE id = %s AND status = 'EXPIRED'", hold) == 1
    with db.app() as c, session.tenant_tx(c, tid) as t: assert credits.reap_expired_holds(t, tid) == 0   # idempotent
    cid2, _, hold2 = K.campaign(db, tid, ind, reserve=7)
    with db.app() as c, session.tenant_tx(c, tid) as t: assert credits.release_unused_hold(t, tid, hold2) == 7
    assert K.balance(db, tid)["reserved_credits"] == 0

def test_quota_fail_closed(db):
    tid, ind = db.new_tenant(credits_amount=100, daily_credit_cap=5)
    cid, _, _ = K.campaign(db, tid, ind, reserve=0, running=False)
    with db.app() as c, pytest.raises(credits.QuotaExceeded):
        with session.tenant_tx(c, tid) as t: credits.reserve_credits(t, tid, cid, 6)

def test_manual_grant_is_audited(db):
    tid, _ = db.new_tenant(credits_amount=9)
    assert K.count(db, tid, "SELECT count(*) AS n FROM admin_audit_log WHERE action = 'credits.grant'") == 1
    assert K.count(db, tid, "SELECT count(*) AS n FROM credit_ledger WHERE entry_type = 'GRANT' AND amount = 9") == 1

def test_idempotency_key_replay(db):
    tid, _ = db.new_tenant()
    calls, key = [], uuid.uuid4().hex
    for _ in range(2):
        with db.app() as c, session.tenant_tx(c, tid) as t:
            resp, replayed = idempotency.run_once(t, tid, "campaign.create", key, lambda: calls.append(1) or {"id": 1})
    assert calls == [1] and replayed is True and resp == {"id": 1}
