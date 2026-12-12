"""M18 gate (Slice 2): lead quality + suppression. Every saved lead carries an email verification status and a transparent
3-part score (ICP fit, intent freshness, contactability; HOT >= 75, WARM 60-74, < 60 never saved); a lead found again in a later
run refreshes its evidence instead of creating a second row; a domain marked junk (POST /v1/suppressions) is skipped by discovery
and rejected at save time. Migration 009 is additive and safe to apply twice. All HTTP is mocked; names and hosts are synthetic."""
import json
import pathlib
import uuid

import psycopg
import sigkit as K
from apikit import bearer, make_client, user
from test_sig_m12_b2c_public_intent import NOW, PROF, post

from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import lead_quality as lq
from signal_platform.adapters import legacy_sources as ls
from signal_platform.connectors.b2c_public_intent import classify
from signal_platform.db import migrate, session
from signal_platform.runtime import runner


def test_rubric_scores_and_tiers():
    hot = lq.b2b(seg_pts=30, tr_pts=30, email=True, phone=True, website=True)
    assert hot == {"email_verification_status": "mx_verified", "icp_fit_score": 40, "intent_freshness_score": 30, "contactability_score": 30,
                   "lead_score": 100, "lead_tier": "HOT"}
    warm = lq.b2b(seg_pts=20, tr_pts=20, email=False, phone=True, website=True)
    assert warm["email_verification_status"] == "phone_only" and warm["lead_tier"] == "WARM" and 60 <= warm["lead_score"] <= 74
    assert lq.b2b(seg_pts=15, tr_pts=20, email=False, phone=True, website=True) is None      # 55 < 60: never saved
    assert lq.tier(75) == "HOT" and lq.tier(74) == "WARM" and lq.tier(60) == "WARM" and lq.tier(59) is None

def _cand(root):
    return {"root": root, "city": "Nagpur", "seg": "", "snippet": "", "link": root}

def test_discovery_drops_low_scores_and_carries_quality(monkeypatch):
    monkeypatch.setattr(bd.web, "contacts", lambda s, root: {"email": "", "phone": "+919000000001", "name": "Acme Play", "title": "Acme Play",
                                                             "website": root, "text": "", "body": ""})
    judged = {"https://low.example.in": {"seg_pts": 15, "tr_pts": 20}, "https://ok.example.in": {"seg_pts": 20, "tr_pts": 25}}
    def judge(icp, cc, c, got, why=None):
        p = judged[c["root"]]
        return {"type": "launch", "snippet": "opened a new branch", "score": 70, "segment": "Preschools", "phone": got["phone"], "email": "",
                "icp": icp, "text": "x", **p}
    monkeypatch.setattr(bd.intent, "judge", judge)
    monkeypatch.setattr(bd.outreach, "build", lambda *a, **k: {"outreach_hook": "h"})
    feed = bd.Feed()
    assert bd._one(None, _cand("https://low.example.in"), "IN", {}, lambda: True, set(), feed) is None
    sig = bd._one(None, _cand("https://ok.example.in"), "IN", {}, lambda: True, set(), feed)
    assert sig["quality"]["email_verification_status"] == "phone_only" and sig["quality"]["lead_tier"] == "WARM"
    assert feed.stats["filtered_out"] == 1

def test_b2c_lead_quality_is_public_thread():
    ok, lead = classify.judge(PROF, post(), NOW)
    q = lead["quality"]
    assert ok == "ok" and q["email_verification_status"] == "public_thread" and q["contactability_score"] == 0
    assert q["lead_score"] == lead["score"] and q["lead_tier"] == lead["tier"] and q["icp_fit_score"] > 0 and q["intent_freshness_score"] > 0

def _sig(host, evidence):
    return {"source_platform": "b2b_business_discovery", "source_url": f"https://{host}", "company": "Sprout Kids Academy",
            "signal": "Sprout Kids Academy - Preschools in Nagpur | intent: launch - preschool opened a new branch",
            "evidence": evidence, "country": "INDIA", "domain_hint": host, "people": [],
            "contact": {"email": f"admissions@{host}", "phone": "", "website": f"https://{host}"},
            "outreach": {"evidence_snippet": evidence, "source_url": f"https://{host}"},
            "quality": lq.b2b(seg_pts=30, tr_pts=25, email=True, phone=False, website=True)}

def _run(db, tid, ind, monkeypatch, sigs, seen=None):
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        if seen is not None: seen.append(set(skip))
        for s in sigs: sink.put(s)
        sink.done = True
        return list(sigs), None
    monkeypatch.setattr(ls, "run_connector", fake)
    cfg = {"target_keywords": ["preschool"], "target_buyer_segments": ["Preschools"], "target_lead_count": 1, "required_contact_fields": []}
    cid, tok, _h = K.campaign(db, tid, ind, reserve=1, running=False, recipe=json.dumps({"connectors": ["b2b_business_discovery"]}), icp=json.dumps(cfg))
    with db.app() as c, session.tenant_tx(c, tid) as t: tok = runner.sm.transition(t, cid, tok, "RESERVED", "QUEUED")
    with db.app() as c: return runner.run_campaign(c, tid, str(cid), tok)

def test_quality_saved_and_rediscovery_refreshes_instead_of_duplicating(db, monkeypatch):
    host = f"{uuid.uuid4().hex[:8]}.example.in"
    tid, ind = db.new_tenant("education", credits_amount=50)
    assert _run(db, tid, ind, monkeypatch, [_sig(host, "first evidence")]) == "SUCCEEDED"
    _run(db, tid, ind, monkeypatch, [_sig(host, "newer evidence")])
    with db.app() as c, session.tenant_tx(c, tid) as t:
        rows = t.execute("SELECT email_verification_status, icp_fit_score, intent_freshness_score, contactability_score, lead_score, lead_tier, "
                         "last_seen_at, outreach FROM contacts").fetchall()
    assert len(rows) == 1
    r = rows[0]
    assert (r["email_verification_status"], r["lead_tier"], r["lead_score"]) == ("mx_verified", "HOT", 85)
    assert r["last_seen_at"] is not None and r["outreach"]["evidence_snippet"] == "newer evidence"

def test_suppression_api_discovery_skip_and_save_gate(db, monkeypatch):
    host = f"junk-{uuid.uuid4().hex[:6]}.example.in"
    tid, ind = db.new_tenant("hospitality", credits_amount=50)
    other, _ = db.new_tenant("other")
    client, _r = make_client(db)
    admin, member = bearer(user(db, tid, "TENANT_ADMIN"), tid, "TENANT_ADMIN"), bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    assert client.post("/v1/suppressions", json={"domain": f"https://www.{host}/contact", "reason": "directory"}, headers=member).status_code == 403
    res = client.post("/v1/suppressions", json={"domain": f"https://www.{host}/contact", "reason": "directory"}, headers=admin)
    assert res.status_code == 201 and res.json()["domain"] == host
    assert client.post("/v1/suppressions", json={"domain": host}, headers=admin).status_code == 201      # idempotent
    assert client.post("/v1/suppressions", json={"domain": "not a domain"}, headers=admin).status_code == 422
    listed = client.get("/v1/suppressions", headers=member).json()
    assert [x["domain"] for x in listed] == [host]
    other_admin = bearer(user(db, other, "TENANT_ADMIN"), other, "TENANT_ADMIN")
    assert client.get("/v1/suppressions", headers=other_admin).json() == []                                 # tenant isolation
    assert client.delete(f"/v1/suppressions/{listed[0]['id']}", headers=other_admin).status_code == 404
    seen = []
    end = _run(db, tid, ind, monkeypatch, [_sig(host, "e")], seen)
    assert host in seen[0] and end != "SUCCEEDED"
    assert K.count(db, tid, "SELECT count(*) AS n FROM source_items WHERE reason_code = 'SUPPRESSED_DOMAIN'") == 1
    assert client.delete(f"/v1/suppressions/{listed[0]['id']}", headers=admin).status_code == 200
    assert client.get("/v1/suppressions", headers=admin).json() == []

def test_migration_009_applies_twice_cleanly(db):
    applied, skipped = migrate.apply(db.migrator_dsn)
    assert applied == [] and "009" in skipped
    sql = pathlib.Path(next(p for v, _n, p in migrate.files() if v == "009")).read_text(encoding="utf-8")
    with psycopg.connect(db.migrator_dsn, autocommit=True) as c:
        c.execute(sql); c.execute(sql)                                                                     # raw double apply: no error

def test_leads_api_and_csv_expose_quality(db):
    tid, _ = db.new_tenant("other")
    client, _r = make_client(db)
    h = bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    body = client.get("/v1/leads", headers=h).json()
    assert "items" in body
    assert client.get("/v1/leads?mode=B2B&tier=HOT&mx_verified=true&sort=score", headers=h).status_code == 200
    assert client.get("/v1/leads?tier=COLD", headers=h).status_code == 422
    head = client.get("/v1/exports/leads.csv", headers=h).text.splitlines()[0]
    for col in ("email_verification_status", "icp_fit_score", "intent_freshness_score", "contactability_score", "lead_score", "lead_tier"):
        assert col in head
