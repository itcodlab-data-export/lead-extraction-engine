"""M2 gate: JWT/RBAC + header spoofing, pre-flight, campaigns, SSE replay parity, leads CRM, exports, blocklist, admin, dev console."""
import datetime as dt, io, time
import jwt as pyjwt
from openpyxl import load_workbook
from signal_platform.db import session, settle
from signal_platform.security import jwt_auth
import sigkit as K

def _settled(db, tid, n=3, **kw):
    cid, tok, hold = K.campaign(db, tid, _ind(db, tid), reserve=n + 2)
    out = []
    with db.app() as c:
        for i in range(n):
            out.append(settle.settle_accepted_item_atomic(c, tid, cid, tok, hold, "hiring", f"i{i}-{time.time()}", "c", K.cand(**kw)))
    return cid, out

def _ind(db, tid):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        return t.execute("SELECT primary_industry_id AS i FROM tenants WHERE id = %s", (tid,)).fetchone()["i"]

def test_auth_required_and_bad_tokens(world):
    c = world["client"]
    assert c.get("/v1/overview").status_code == 401
    assert c.get("/v1/overview", headers={"Authorization": "Bearer nope"}).status_code == 401
    forged = pyjwt.encode({"sub": "x", "tid": world["B"], "role": "SUPER_ADMIN", "iss": jwt_auth.ISSUER, "aud": jwt_auth.AUDIENCE,
                           "iat": dt.datetime.now(dt.timezone.utc), "exp": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)},
                          "attacker-key-" + "z" * 40, algorithm="HS256")
    assert c.get("/v1/overview", headers={"Authorization": "Bearer " + forged}).status_code == 401
    expired = jwt_auth.issue("u", world["A"], "MEMBER", ttl_minutes=-1)
    assert c.get("/v1/overview", headers={"Authorization": "Bearer " + expired}).status_code == 401

def test_tenant_header_spoofing_is_ignored(world):
    c = world["client"]
    spoof = {**world["A_member"], "X-Tenant-Id": world["B"], "X-Tenant-ID": world["B"], "X-Role": "SUPER_ADMIN"}
    me = c.get("/v1/me", headers=spoof).json()
    assert me["tenant_id"] == world["A"] and me["role"] == "MEMBER"
    assert c.get("/v1/overview", headers=spoof).json()["credits"]["balance"] == 500
    assert c.get("/v1/admin/tenants", headers=spoof).status_code == 403

def test_rbac(world):
    c = world["client"]
    body = {"name": "x", "connectors": ["hiring"], "credits": 5}
    assert c.post("/v1/campaigns", json=body, headers=world["A_member"]).status_code == 403
    assert c.get("/v1/admin/tenants", headers=world["A_admin"]).status_code == 403
    assert c.get("/v1/dev/console", headers=world["A_admin"]).status_code == 403

def test_preflight_reports_all_problems_then_create_pause_cancel_idempotent(world):
    c, h = world["client"], world["A_admin"]
    bad = c.post("/v1/campaigns", json={"name": "x", "connectors": ["nope", "youtube", "funding"], "credits": 99999}, headers=h)
    probs = bad.json()["detail"]["preflight"]
    assert bad.status_code == 422 and "insufficient credits" in probs and any("unknown connector" in p for p in probs)
    assert any("needs credentials" in p for p in probs)
    hk = {**h, "Idempotency-Key": "create-0001-abcdef"}
    r1 = c.post("/v1/campaigns", json={"name": "Q1", "connectors": ["hiring", "ats"], "credits": 20, "country_code": "US"}, headers=hk)
    r2 = c.post("/v1/campaigns", json={"name": "Q1", "connectors": ["hiring", "ats"], "credits": 20, "country_code": "US"}, headers=hk)
    assert r1.status_code == 201 and r1.json() == r2.json() and r1.json()["state"] == "QUEUED"
    cid = r1.json()["id"]
    assert c.get("/v1/overview", headers=h).json()["credits"]["reserved"] == 20
    assert c.post(f"/v1/campaigns/{cid}/pause", headers=h).json()["state"] == "PAUSED"
    assert c.post(f"/v1/campaigns/{cid}/cancel", headers=h).json()["state"] == "CANCELLED"
    assert c.post(f"/v1/campaigns/{cid}/resume", headers=h).status_code == 409
    assert c.get("/v1/overview", headers=h).json()["credits"]["reserved"] == 0
    assert c.get(f"/v1/campaigns/{cid}", headers=world["B_admin"]).status_code == 404      # other tenant cannot see it

def _sse_ids(text):
    return [int(line[4:]) for line in text.splitlines() if line.startswith("id: ")]

def test_sse_last_event_id_replay_parity(world, db):
    cid, _ = _settled(db, world["A"], n=4)
    c, h = world["client"], world["A_member"]
    full = _sse_ids(c.get(f"/v1/campaigns/{cid}/events?follow=0", headers=h).text)
    with db.app() as conn, session.tenant_tx(conn, world["A"]) as t:
        pg = [r["id"] for r in t.execute("SELECT id FROM campaign_events WHERE campaign_id = %s ORDER BY id", (cid,))]
    assert full == pg and len(full) >= 4
    k = full[1]
    resumed = _sse_ids(c.get(f"/v1/campaigns/{cid}/events?follow=0", headers={**h, "Last-Event-ID": str(k)}).text)
    assert resumed == [i for i in pg if i > k]
    assert c.get(f"/v1/campaigns/{cid}/events?follow=0", headers=world["B_member"]).status_code == 404

def test_leads_crm_flow(world, db):
    _settled(db, world["A"], n=3)
    c, h = world["client"], world["A_member"]
    page = c.get("/v1/leads?size=2&sort=created_at&order=asc", headers=h).json()
    assert page["total"] >= 3 and len(page["items"]) == 2
    lid = page["items"][0]["id"]
    r = c.patch(f"/v1/leads/{lid}", json={"crm_stage": "Won", "rating_stars": 5, "reaction_tag": "hot"}, headers=h).json()
    assert r["won_shield"] == "OK" and r["engaged_at"] and r["crm_stage"] == "Won"
    d = c.get(f"/v1/leads/{lid}", headers=h).json()
    assert d["lock"]["won_shield_until"] is not None
    assert c.get("/v1/leads?stage=Won", headers=h).json()["total"] >= 1
    assert c.post(f"/v1/leads/{lid}/not-my-buyer", headers=h).json()["not_my_buyer"] is True
    assert c.post(f"/v1/leads/{lid}/erase", headers=h).status_code == 403
    assert c.post(f"/v1/leads/{lid}/erase", headers=world["A_admin"]).json()["erased"]["contacts"] == 1
    assert c.get(f"/v1/leads/{lid}", headers=world["B_member"]).status_code == 404

def test_exports_are_tenant_scoped_and_injection_safe(world, db):
    _settled(db, world["B"], n=1, full_name="=HYPERLINK(1)")
    c = world["client"]
    csv_b = c.get("/v1/exports/leads.csv", headers=world["B_member"]).text
    assert "'=HYPERLINK(1)" in csv_b
    csv_a = c.get("/v1/exports/leads.csv", headers=world["A_member"]).text
    assert "HYPERLINK" not in csv_a
    wb = load_workbook(io.BytesIO(c.get("/v1/exports/leads.xlsx", headers=world["B_member"]).content))
    assert wb.active.max_row >= 2 and wb.active["A1"].value == "contact_id"

def test_blocklist_blocks_delivery(world, db):
    c, h = world["client"], world["B_admin"]
    assert c.post("/v1/blocklist", json={"category": "COMPETITOR", "kind": "DOMAIN", "value": "https://www.rival.example.com"}, headers=h).status_code == 201
    assert c.post("/v1/blocklist", json={"category": "STAFF", "kind": "EMAIL", "value": "not-an-email"}, headers=h).status_code == 422
    _, res = _settled(db, world["B"], n=1, company_domain="rival.example.com")
    assert res[0]["reason"] == "BLOCKLISTED"
    assert any(b["value"] == "rival.example.com" for b in c.get("/v1/blocklist", headers=h).json())

def test_super_admin_tenant_lifecycle_and_console(world):
    c, s = world["client"], world["super"]
    r = c.post("/v1/admin/tenants", json={"name": "New Co", "industry_slug": "finance", "admin_login": "owner",
                                          "admin_password": "a-long-test-password", "credits": 25}, headers=s)
    tid = r.json()["id"]
    tok = c.post("/v1/auth/token", json={"tenant_id": tid, "login": "owner", "password": "a-long-test-password"}).json()
    assert tok["role"] == "TENANT_ADMIN"
    assert c.post("/v1/auth/token", json={"tenant_id": tid, "login": "owner", "password": "wrong-password"}).status_code == 401
    assert c.post(f"/v1/admin/tenants/{tid}/credits", json={"amount": 75, "reason": "promo"}, headers=s).json()["balance"] == 100
    assert c.put(f"/v1/admin/tenants/{tid}/industry", json={"industry_slug": "healthcare"}, headers=s).status_code == 200
    assert c.put(f"/v1/admin/tenants/{tid}/quotas", json={"daily_lock_quota": 7}, headers=s).json()["daily_lock_quota"] == 7
    assert any(t["id"] == tid and t["industry"] == "healthcare" for t in c.get("/v1/admin/tenants", headers=s).json())
    assert {x["name"] for x in c.get("/v1/admin/connectors", headers=s).json()} >= {"hiring", "funding"}
    con = c.get("/v1/dev/console", headers=s).json()
    assert con["version"] == "2.3.0" and con["migration_revision"] == "009" and len(con["sig_register"]) == 40
    assert c.post("/v1/dev/console", headers=s).status_code == 405
