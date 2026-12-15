"""M1 gate: 7-gate settlement + anti-saturation locks (SIG-31..39) on real PostgreSQL 16."""
import datetime as dt, threading, uuid
import psycopg, pytest
from signal_platform.db import session, settle, hmac_keys, journal, state_machine as sm
import sigkit as K

def acc(db, tid, cid, tok, hold, cand, item=None):
    with db.app() as c:
        return settle.settle_accepted_item_atomic(c, tid, cid, tok, hold, "hiring", item or uuid.uuid4().hex, "cur", cand)

def setup(db, industry="saas_b2b", credits_amount=50, reserve=20, **kw):
    tid, ind = db.new_tenant(industry, credits_amount=credits_amount, **{k: v for k, v in kw.items() if k in ("daily_lock_quota", "max_won_shields_per_30d")})
    cid, tok, hold = K.campaign(db, tid, ind, reserve=reserve, **{k: v for k, v in kw.items() if k not in ("daily_lock_quota", "max_won_shields_per_30d")})
    return tid, ind, cid, tok, hold

def test_accept_charges_one_credit_and_writes_everything(db):
    tid, ind, cid, tok, hold = setup(db)
    r = acc(db, tid, cid, tok, hold, K.cand())
    assert r["status"] == "ACCEPTED" and r["credits"] == 1
    b = K.balance(db, tid); assert (b["balance"], b["reserved_credits"]) == (49, 19)
    assert K.count(db, tid, "SELECT count(*) AS n FROM campaign_deliveries") == 1
    assert K.count(db, tid, "SELECT items_done AS n FROM cursor_checkpoints WHERE campaign_id = %s", cid) == 1
    assert K.count(db, tid, "SELECT count(*) AS n FROM event_outbox WHERE topic = 'lead.delivered'") == 1

def test_concurrent_same_industry_race_one_wins(db):
    t1, ind1, c1, k1, h1 = setup(db, "real_estate"); t2, _, c2, k2, h2 = setup(db, "real_estate")
    person, res, bar = K.cand(), {}, threading.Barrier(2)
    def go(name, tid, cid, tok, hold):
        bar.wait(); res[name] = acc(db, tid, cid, tok, hold, dict(person))["status"]
    ts = [threading.Thread(target=go, args=a) for a in (("a", t1, c1, k1, h1), ("b", t2, c2, k2, h2))]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(res.values()) == ["ACCEPTED", "REJECTED"]
    loser = t1 if res["a"] == "REJECTED" else t2
    assert K.balance(db, loser)["balance"] == 50                       # 0 credits for the loser

def test_multi_id_bypass_blocked_and_cross_industry_allowed(db):
    t1, _, c1, k1, h1 = setup(db, "healthcare"); t2, _, c2, k2, h2 = setup(db, "healthcare"); t3, _, c3, k3, h3 = setup(db, "finance")
    p = K.cand(phone="+15555550111")
    assert acc(db, t1, c1, k1, h1, p)["status"] == "ACCEPTED"
    phone_only = K.cand(email=None, phone="+15555550111")             # same person, different identifier
    r = acc(db, t2, c2, k2, h2, phone_only); assert (r["status"], r["reason"]) == ("REJECTED", "INDUSTRY_LOCKED")
    assert acc(db, t3, c3, k3, h3, dict(p, signal_fingerprint="fp-x"))["status"] == "ACCEPTED"   # other industry ok

def test_velocity_cap_and_cooling(db):
    p = K.cand()
    tenants = [setup(db, ind) for ind in ("education", "hospitality", "home_services", "toy_manufacturing")]
    assert acc(db, *tenants[0][:1], *tenants[0][2:], p)["status"] == "ACCEPTED"
    assert acc(db, *tenants[1][:1], *tenants[1][2:], p)["status"] == "ACCEPTED"
    r = acc(db, *tenants[2][:1], *tenants[2][2:], p); assert r["reason"] == "COOLING"
    with db.admin() as a: a.execute("UPDATE cross_industry_velocity SET touched_at = touched_at - interval '8 days'")
    assert acc(db, *tenants[2][:1], *tenants[2][2:], p)["status"] == "ACCEPTED"
    r = acc(db, *tenants[3][:1], *tenants[3][2:], p); assert r["reason"] == "VELOCITY_CAP"
    assert K.balance(db, tenants[3][0])["balance"] == 50

def test_daily_lock_quota_and_idle_reaper(db):
    tid, ind, cid, tok, hold = setup(db, "agency_marketing", daily_lock_quota=2)
    assert [acc(db, tid, cid, tok, hold, K.cand())["status"] for _ in range(3)] == ["ACCEPTED", "ACCEPTED", "REJECTED"]
    o, oi, oc, ot, oh = setup(db, "agency_marketing")
    with db.admin() as a:
        h = a.execute("SELECT id_hmac FROM industry_lead_locks WHERE locked_by_tenant_id = %s LIMIT 1", (tid,)).fetchone()[0]
        a.execute("UPDATE industry_lead_locks SET idle_release_at = now() - interval '1 second', locked_at = locked_at - interval '14 days' WHERE locked_by_tenant_id = %s", (tid,))
    with db.app() as c, session.platform_tx(c) as t: assert t.execute("SELECT reap_idle_locks() AS n").fetchone()["n"] == 2
    assert K.admin_count(db, "SELECT count(*) FROM industry_lead_locks WHERE id_hmac = %s AND released_at IS NOT NULL", h) == 1

def test_won_shield_and_abuse_cap(db):
    tid, ind, cid, tok, hold = setup(db, "shopify_d2c", max_won_shields_per_30d=1)
    p1, p2 = K.cand(), K.cand()
    acc(db, tid, cid, tok, hold, p1); acc(db, tid, cid, tok, hold, p2)
    def shield(p, days=120):
        with db.app() as c, session.tenant_tx(c, tid) as t:
            hs = hmac_keys.lock_hmacs(hmac_keys.identity(p["email"]))
            return t.execute("SELECT apply_won_shield(%s, %s::smallint, %s, %s) AS r", (tid, ind, hs, days)).fetchone()["r"]
    assert shield(p1) == "OK"
    assert K.admin_count(db, "SELECT count(*) FROM industry_lead_locks WHERE won_shield_until > now() + interval '119 days' AND locked_until >= won_shield_until") == 1
    assert shield(p2) == "SHIELD_CAP"
    with pytest.raises(psycopg.errors.CheckViolation): shield(p2, 30)

def _next_client_company(db, tid, cid):
    """012: one B2B root domain is one lead per client company, so each decision maker is filed for its own client company here."""
    with db.app() as c, session.tenant_tx(c, tid) as t:
        co = t.execute("INSERT INTO client_companies (tenant_id, name) VALUES (%s, %s) RETURNING id", (tid, uuid.uuid4().hex[:8])).fetchone()["id"]
        t.execute("UPDATE campaigns SET client_company_id = %s WHERE id = %s", (co, cid))

def test_b2b_company_lock_five_decision_makers(db):
    t1, _, c1, k1, h1 = setup(db, "saas_b2b"); t2, _, c2, k2, h2 = setup(db, "saas_b2b")
    dom = f"corp-{uuid.uuid4().hex[:6]}.example.com"
    people = [K.cand(company_domain=dom, email=f"dm{i}-{uuid.uuid4().hex[:4]}@{dom}") for i in range(5)]
    got = []
    for p in people: _next_client_company(db, t1, c1); got.append(acc(db, t1, c1, k1, h1, p)["status"])
    assert got == ["ACCEPTED"] * 5
    assert K.count(db, t1, "SELECT count(*) AS n FROM contacts c JOIN companies co ON co.id = c.company_id WHERE co.root_domain = %s", dom) == 5
    r = acc(db, t2, c2, k2, h2, K.cand(company_domain=dom, email=f"new@{dom}")); assert r["reason"] == "COMPANY_LOCKED"

def test_blocklist_geo_origin_rejections_cost_zero(db):
    tid, ind, cid, tok, hold = setup(db, "other", country_code="IN")
    with db.app() as c, session.tenant_tx(c, tid) as t:
        t.execute("INSERT INTO tenant_blocklist (tenant_id, category, match_type, value) VALUES (%s,'SELF_DOMAIN','DOMAIN','self.example.com')", (tid,))
    cases = {"BLOCKLISTED": K.cand(company_domain="self.example.com", country_code="IN"), "GEO": K.cand(country_code="US"),
             "ORIGIN": K.cand(origin_class="PRIVATE_PAID_AD", country_code="IN"),
             "STALE_SIGNAL": K.cand(country_code="IN", signal_occurred_at=K.NOW() - dt.timedelta(days=45))}
    for code, cd in cases.items(): assert acc(db, tid, cid, tok, hold, cd)["reason"] == code
    assert K.balance(db, tid)["balance"] == 50 and K.admin_count(db, "SELECT count(*) FROM industry_lead_locks WHERE locked_by_tenant_id = %s", tid) == 0

def test_resignal_old_blocked_forever_fresh_after_day_31(db):
    """012 tightened this: inside one client company a lead is never delivered again (no day-31 re-signal); the old fingerprint and
    a fresh one are both blocked, before and after 31 days, at 0 credits."""
    tid, ind, cid, tok, hold = setup(db, "finance")
    p = K.cand()
    assert acc(db, tid, cid, tok, hold, p)["status"] == "ACCEPTED"
    assert acc(db, tid, cid, tok, hold, dict(p))["reason"] == "COMPANY_DUPLICATE"
    fresh = dict(p, signal_fingerprint="fp-new", signal_occurred_at=K.NOW())
    assert acc(db, tid, cid, tok, hold, fresh)["reason"] == "COMPANY_DUPLICATE"
    with db.admin() as a: a.execute("UPDATE campaign_deliveries SET delivered_at = now() - interval '31 days', signal_occurred_at = now() - interval '32 days' WHERE tenant_id = %s", (tid,))
    assert acc(db, tid, cid, tok, hold, fresh)["reason"] == "COMPANY_DUPLICATE"
    assert acc(db, tid, cid, tok, hold, dict(p))["reason"] == "COMPANY_DUPLICATE"       # the old fingerprint stays blocked
    assert K.balance(db, tid)["balance"] == 49

def test_mid_tx_failure_rolls_back_lock_credit_delivery(db, monkeypatch):
    tid, ind, cid, tok, hold = setup(db, "education")
    def boom(*a, **k): raise RuntimeError("injected failure after charge")
    monkeypatch.setattr(journal, "enqueue", boom)
    with pytest.raises(RuntimeError): acc(db, tid, cid, tok, hold, K.cand())
    b = K.balance(db, tid); assert (b["balance"], b["reserved_credits"]) == (50, 20)
    assert K.admin_count(db, "SELECT count(*) FROM industry_lead_locks WHERE locked_by_tenant_id = %s", tid) == 0
    assert K.count(db, tid, "SELECT count(*) AS n FROM campaign_deliveries") == 0
    assert K.count(db, tid, "SELECT count(*) AS n FROM credit_ledger WHERE entry_type = 'CONSUME'") == 0

def test_rejected_and_dlq_settle_zero_credit_cursor_advance_and_stale_token(db):
    tid, ind, cid, tok, hold = setup(db, "hospitality")
    with db.app() as c:
        assert settle.settle_rejected_item_atomic(c, tid, cid, tok, "hiring", "i1", "c1", "LOW_SCORE")["credits"] == 0
        assert settle.settle_dlq_item_atomic(c, tid, cid, tok, "hiring", "i2", "c2", "PARSE_ERROR", {"raw": "x"})["status"] == "DLQ"
        with pytest.raises(sm.StaleFencing): settle.settle_rejected_item_atomic(c, tid, cid, tok + 99, "hiring", "i3", "c3", "X")
    assert K.count(db, tid, "SELECT items_done AS n FROM cursor_checkpoints WHERE campaign_id = %s", cid) == 2
    assert K.balance(db, tid)["balance"] == 50
    assert K.count(db, tid, "SELECT count(*) AS n FROM dlq_items") == 1
