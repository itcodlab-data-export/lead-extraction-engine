"""Hardcore Slice 1 (012): client companies + hard per-company cross-campaign lead dedup, on real PostgreSQL 16.
Within ONE client company the same lead (same email / phone / public profile, same B2C permalink, same B2C platform+handle, or the
same B2B root domain) is never saved or delivered twice, across waves and across that company's 2nd / 3rd campaign. A blocked
repeat costs 0 credits, increments company_duplicates_blocked and never counts toward the goal. Another company is its own scope."""
import pathlib, threading, uuid
import psycopg, pytest
from signal_platform.db import session, settle, migrate
from apikit import user, bearer, make_client, enable
import sigkit as K

def acc(db, tid, cid, tok, hold, cand):
    with db.app() as c:
        return settle.settle_accepted_item_atomic(c, tid, cid, tok, hold, "hiring", uuid.uuid4().hex, "cur", cand)

def company(db, tid, name=None):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        return t.execute("INSERT INTO client_companies (tenant_id, name) VALUES (%s, %s) RETURNING id",
                         (tid, name or f"Co {uuid.uuid4().hex[:6]}")).fetchone()["id"]

def camp(db, tid, ind, co, **kw):
    return K.campaign(db, tid, ind, reserve=20, client_company_id=co, **kw)

def blocked(db, tid, cid):
    return K.count(db, tid, "SELECT company_duplicates_blocked AS n FROM campaigns WHERE id = %s", cid)

def b2c(n=None, **kw):
    n = n or uuid.uuid4().hex[:8]
    base = dict(company_domain=None, email=None, lead_mode="B2C", country_code="IN",
                profile_url=f"https://www.youtube.com/watch?v=v{n}&lc=c{n}",
                outreach={"platform": "youtube", "public_handle": f"@buyer{n}"})
    base.update(kw)
    return K.cand(n, **base)

def test_migration_012_applies_twice_cleanly_and_keeps_force_rls(db):
    applied, skipped = migrate.apply(db.migrator_dsn)
    assert applied == [] and "012" in skipped
    sql = pathlib.Path(next(p for v, _n, p in migrate.files() if v == "012")).read_text(encoding="utf-8")
    with psycopg.connect(db.migrator_dsn, autocommit=True) as c:
        c.execute(sql); c.execute(sql)                                                                     # raw double apply: no error
        forced = c.execute("""SELECT relname, relforcerowsecurity FROM pg_class WHERE relname IN
                              ('clients','client_companies','campaigns','campaign_deliveries','company_lead_dedup_locks')""").fetchall()
    assert len(forced) == 5 and all(f for _n, f in forced)

def test_campaign_without_company_lands_in_client_or_general(db):
    tid, ind = db.new_tenant("other", credits_amount=100)
    cid, _tok, _h = K.campaign(db, tid, ind, reserve=0)
    with db.app() as c, session.tenant_tx(c, tid) as t:
        cl = t.execute("INSERT INTO clients (tenant_id, name) VALUES (%s, 'Mauli') RETURNING id", (tid,)).fetchone()["id"]
        k2 = t.execute("INSERT INTO campaigns (tenant_id, name, industry_id, client_id) VALUES (%s, 'k', %s, %s) RETURNING client_company_id",
                       (tid, ind, cl)).fetchone()["client_company_id"]
        gen = t.execute("""SELECT cc.name, k.target_leads, k.lifecycle_state, k.waves_completed, k.company_duplicates_blocked
                           FROM campaigns k JOIN client_companies cc ON cc.id = k.client_company_id WHERE k.id = %s""", (cid,)).fetchone()
    assert k2 == cl
    assert (gen["name"], gen["target_leads"], gen["lifecycle_state"], gen["waves_completed"], gen["company_duplicates_blocked"]) == \
           ("General", 100, "RUNNING", 0, 0)
    with db.app() as c, session.tenant_tx(c, tid) as t, pytest.raises(psycopg.errors.CheckViolation):
        t.execute("UPDATE campaigns SET target_leads = 5 WHERE id = %s", (cid,))

def test_same_company_two_campaigns_blocks_every_repeat(db):
    tid, ind = db.new_tenant("finance", credits_amount=100)
    co = company(db, tid)
    c1, k1, h1 = camp(db, tid, ind, co)
    c2, k2, h2 = camp(db, tid, ind, co)
    p = K.cand()
    assert acc(db, tid, c1, k1, h1, p)["status"] == "ACCEPTED"
    assert acc(db, tid, c1, k1, h1, dict(p, signal_fingerprint="fp-later-wave"))["reason"] == "COMPANY_DUPLICATE"   # later wave
    r = acc(db, tid, c2, k2, h2, dict(p, signal_fingerprint="fp-campaign-2", signal_occurred_at=K.NOW()))          # 2nd campaign
    assert r == {"status": "REJECTED", "reason": "COMPANY_DUPLICATE", "credits": 0}
    other_person_same_domain = K.cand(company_domain=p["company_domain"], email=f"other@{p['company_domain']}")
    assert acc(db, tid, c2, k2, h2, other_person_same_domain)["reason"] == "COMPANY_DUPLICATE"                    # B2B root domain
    assert (blocked(db, tid, c1), blocked(db, tid, c2)) == (1, 2)
    assert K.count(db, tid, "SELECT count(*) AS n FROM campaign_deliveries WHERE client_company_id = %s", co) == 1  # goal: net-new only
    assert K.balance(db, tid)["balance"] == 99                                                                     # 0 credits for repeats
    assert acc(db, tid, c2, k2, h2, K.cand())["status"] == "ACCEPTED"                                              # a new lead still flows

def test_b2c_permalink_and_handle_are_company_scoped_keys(db):
    tid, ind = db.new_tenant("real_estate", credits_amount=100)
    co = company(db, tid)
    c1, k1, h1 = camp(db, tid, ind, co, campaign_mode="B2C", max_signal_age_days=365)
    c2, k2, h2 = camp(db, tid, ind, co, campaign_mode="B2C", max_signal_age_days=365)
    lead = b2c()
    assert acc(db, tid, c1, k1, h1, lead)["status"] == "ACCEPTED"
    same_handle_new_post = b2c(outreach=dict(lead["outreach"]))
    assert acc(db, tid, c2, k2, h2, same_handle_new_post)["reason"] == "COMPANY_DUPLICATE"
    same_post_no_handle = dict(b2c(), profile_url=lead["profile_url"].replace("https://www.", "https://"), outreach={})
    assert acc(db, tid, c2, k2, h2, same_post_no_handle)["reason"] == "COMPANY_DUPLICATE"
    assert blocked(db, tid, c2) == 2
    with db.app() as c, session.tenant_tx(c, tid) as t:
        keys = t.execute("""SELECT count(contact_hmac) AS c, count(canonical_permalink) AS p, count(dedup_fingerprint) AS f
                            FROM company_lead_dedup_locks WHERE client_company_id = %s""", (co,)).fetchone()
        raw = t.execute("SELECT count(*) AS n FROM company_lead_dedup_locks WHERE contact_hmac LIKE '%%youtube%%'").fetchone()["n"]
    assert (keys["c"], keys["p"], keys["f"], raw) == (1, 1, 1, 0)                                                  # HMACs only

def test_separate_company_captures_independently(db):
    tid, ind = db.new_tenant("healthcare", credits_amount=100)
    a, b = company(db, tid), company(db, tid)
    ca, ka, ha = camp(db, tid, ind, a)
    cb, kb, hb = camp(db, tid, ind, b)
    p = K.cand()
    assert acc(db, tid, ca, ka, ha, p)["status"] == "ACCEPTED"
    assert acc(db, tid, cb, kb, hb, dict(p))["status"] == "ACCEPTED"                    # same lead, other company: delivered
    assert acc(db, tid, cb, kb, hb, dict(p, signal_fingerprint="fp-x"))["reason"] == "COMPANY_DUPLICATE"
    assert K.count(db, tid, "SELECT count(DISTINCT client_company_id) AS n FROM campaign_deliveries") == 2
    assert (blocked(db, tid, ca), blocked(db, tid, cb)) == (0, 1)

def test_concurrent_same_lead_same_company_one_wins(db):
    tid, ind = db.new_tenant("saas_b2b", credits_amount=100)
    co = company(db, tid)
    runs = [camp(db, tid, ind, co) for _ in range(2)]
    p, res, bar = K.cand(), [], threading.Barrier(2)
    def go(cid, tok, hold, fp):
        bar.wait(); res.append(acc(db, tid, cid, tok, hold, dict(p, signal_fingerprint=fp))["status"])
    ts = [threading.Thread(target=go, args=(*r, f"fp-{i}")) for i, r in enumerate(runs)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(res) == ["ACCEPTED", "REJECTED"]
    assert K.count(db, tid, "SELECT count(*) AS n FROM campaign_deliveries WHERE client_company_id = %s", co) == 1

def test_companies_api_crud_stats_and_campaign_fields(db):
    tid, ind = db.new_tenant("other", credits_amount=200)
    enable(db, tid, "hiring")
    client, _r = make_client(db)
    admin = bearer(user(db, tid, "TENANT_ADMIN"), tid, "TENANT_ADMIN")
    member = bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    r = client.post("/v1/companies", json={"name": "JJ Interior", "industry": "interiors", "primary_city": "Nagpur"}, headers=admin)
    assert r.status_code == 201
    co = r.json()
    assert (co["net_new_verified_leads"], co["active_campaigns"], co["duplicates_blocked"]) == (0, 0, 0)
    assert client.post("/v1/companies", json={"name": "JJ Interior"}, headers=admin).status_code == 409
    assert client.post("/v1/companies", json={"name": "X"}, headers=member).status_code == 403
    assert client.patch(f"/v1/companies/{co['id']}", json={"notes": "warm"}, headers=admin).json()["notes"] == "warm"
    body = {"name": "k", "connectors": ["hiring"], "credits": 5, "client_company_id": co["id"], "target_leads": 250}
    cr = client.post("/v1/campaigns", json=body, headers=admin)
    assert cr.status_code == 201, cr.text
    got = client.get(f"/v1/campaigns/{cr.json()['id']}", headers=member).json()
    assert (got["client_company_id"], got["target_leads"], got["lifecycle_state"]) == (co["id"], 250, "RUNNING")
    assert client.post("/v1/campaigns", json={**body, "target_leads": 5}, headers=admin).status_code == 422
    assert client.post("/v1/campaigns", json={**body, "client_company_id": str(uuid.uuid4())}, headers=admin).status_code == 422
    plain = client.post("/v1/campaigns", json={"name": "p", "connectors": ["hiring"], "credits": 5, "target_lead_count": 5000}, headers=admin)
    assert plain.status_code == 201
    pg = client.get(f"/v1/campaigns/{plain.json()['id']}", headers=member).json()
    assert pg["target_leads"] == 1000 and pg["client_company_id"] != co["id"]
    listed = client.get(f"/v1/campaigns?company={co['id']}", headers=member).json()
    assert [k["id"] for k in listed] == [cr.json()["id"]]
    assert client.get(f"/v1/companies/{co['id']}", headers=member).json()["active_campaigns"] == 1
    assert client.get(f"/v1/leads?company={co['id']}", headers=member).json()["total"] == 0
    assert client.delete(f"/v1/companies/{co['id']}", headers=admin).json()["status"] == "archived"
    assert co["id"] not in [x["id"] for x in client.get("/v1/companies", headers=member).json()]
    assert client.post("/v1/campaigns", json=body, headers=admin).status_code == 422                 # archived: no new campaigns
    other, _ = db.new_tenant("other")
    oh = bearer(user(db, other, "TENANT_ADMIN"), other, "TENANT_ADMIN")
    assert client.get(f"/v1/companies/{co['id']}", headers=oh).status_code == 404                     # RLS: other tenant sees nothing

def test_company_stats_count_net_new_only(db):
    tid, ind = db.new_tenant("finance", credits_amount=100)
    client, _r = make_client(db)
    h = bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    co = company(db, tid)
    c1, k1, h1 = camp(db, tid, ind, co)
    c2, k2, h2 = camp(db, tid, ind, co)
    leads = [K.cand() for _ in range(3)]
    for p in leads: assert acc(db, tid, c1, k1, h1, p)["status"] == "ACCEPTED"
    for p in leads[:2]: assert acc(db, tid, c2, k2, h2, dict(p, signal_fingerprint="fp-again"))["reason"] == "COMPANY_DUPLICATE"
    s = client.get(f"/v1/companies/{co}", headers=h).json()
    assert (s["net_new_verified_leads"], s["duplicates_blocked"], s["campaigns_total"]) == (3, 2, 2)
    assert client.get(f"/v1/leads?company={co}", headers=h).json()["total"] == 3

def test_b2c_unnamed_author_is_not_a_handle_key():
    from signal_platform.connectors.b2c_public_intent import platforms
    assert settle.ANON == platforms.ANON.lower()
    anon = settle.dedup_keys({"outreach": {"platform": "Reddit", "public_handle": platforms.ANON}}, [], "B2C")
    assert anon == []
    a = settle._permalink("https://www.youtube.com/watch?v=v1&lc=c1&si=track")
    assert a == settle._permalink("https://youtube.com/watch?lc=c1&v=v1") != settle._permalink("https://youtube.com/watch?v=v1&lc=c2")
