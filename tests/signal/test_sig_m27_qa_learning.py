"""M27 gate (Slice S3): the QA auditor marks every saved lead passed / review / scrap after a run; Mark Scrap & Learn turns the lead's
domain / public handle / typed phrase into an active pattern at once; the auditor activates a pattern at 2 hits; active patterns are
skipped by discovery and rejected before settlement (LEARNED_SCRAP); the Redis prefilter holds digests, never the domain or handle;
/v1/qa/metrics is counts only. All hosts, handles and numbers are synthetic."""
import json
import pathlib
import uuid

import psycopg
import sigkit as K
from apikit import bearer, make_client, user
from test_sig_m18_lead_quality_suppression import _run, _sig
from test_sig_m20_leads_ui_api import _csv, _seed

from signal_platform.connectors.b2c_public_intent import platforms
from signal_platform.db import migrate, session
from signal_platform.runtime import qa_auditor_worker as qa, qa_learning as ql


# ---------- pure ----------

def test_norm_rejects_shared_platforms_anonymous_and_short_values():
    assert ql.norm("domain", "https://www.Acme-Plots.example.com/x") == "acme-plots.example.com"
    for shared in ("reddit.com", "www.youtube.com", "m.facebook.com", "t.me"):
        assert ql.norm("domain", shared) is None
    assert ql.norm("handle", "@PlotKing_NGP") == "plotking_ngp" and ql.norm("handle", "Public Thread Author") is None
    assert ql.norm("phrase", "  Booking OPEN!!  ") == "booking open" and ql.norm("phrase", "ab") is None
    assert ql.norm("nope", "x") is None


def test_blocked_matches_suffixes_handles_and_whole_phrases():
    pf = ql.prefilter({"domain": {"junk.example.com"}, "handle": {"plotking_ngp"}, "phrase": ["booking open"]})
    assert "junk.example.com" not in json.dumps(sorted(pf["domain"])) and "plotking" not in json.dumps(sorted(pf["handle"]))
    assert ql.blocked(pf, domain="https://shop.junk.example.com") == "domain"
    assert ql.blocked(pf, domain="info@junk.example.com") == "domain"
    assert ql.blocked(pf, domain="notjunk.example.com") is None
    assert ql.blocked(pf, handle="@PlotKing_NGP") == "handle"
    assert ql.blocked(pf, text="Plots in Besa, BOOKING open now") == "phrase"
    assert ql.blocked(pf, text="rebooking opened") is None and ql.blocked(None, domain="junk.example.com") is None
    pub = {"contact": {"profile_url": "https://www.reddit.com/r/x/comments/1/a/b"}, "outreach": {"platform": "Reddit", "public_handle": "u1", "buyer_quote": "plot lena hai"}}
    assert ql.signal_parts(pub)[0] is None and ql.signal_parts(pub)[1] == "u1"
    biz = {"contact": {"website": "https://a.example.com"}, "outreach": {"evidence_snippet": "new branch"}}
    assert ql.signal_parts(biz)[0] == "https://a.example.com"


def test_auditor_verdict_rules():
    pf = ql.prefilter({"domain": set(), "handle": set(), "phrase": []})
    ok = {"email": "a@x.example.com", "phone": None, "domain": "x.example.com", "lead_score": 80, "outreach": {"source_url": "https://x.example.com"}}
    assert qa.verdict(ok, pf) == ("passed", "ok", None)
    assert qa.verdict({**ok, "lead_score": 40}, pf) == ("review", "low_score", None)
    assert qa.verdict({**ok, "email": None}, pf) == ("review", "no_contact", None)
    portal = {**ok, "domain": "agent.example.com", "outreach": {"source_url": "https://www.99acres.com/x"}}
    assert qa.verdict(portal, pf) == ("scrap", "portal", ("domain", "agent.example.com"))
    pub = {"email": None, "phone": None, "domain": None, "lead_score": 78,
           "outreach": {"platform": "YouTube", "public_handle": "@dealer9", "source_url": "https://www.youtube.com/watch?v=abcdefghijk&lc=Ug1"}}
    assert qa.verdict({**pub, "outreach": {**pub["outreach"], "buyer_quote": "I want a plot in Nagpur, budget 24 lakh"}}, pf)[0] == "passed"
    broker = {**pub, "outreach": {**pub["outreach"], "buyer_quote": "We have plots in Besa, call for site visit"}}
    assert qa.verdict(broker, pf) == ("scrap", "broker", ("handle", "@dealer9"))
    video = {**pub, "outreach": {**pub["outreach"], "source_url": "https://www.youtube.com/watch?v=abcdefghijk", "buyer_quote": "rate kya hai"}}
    assert qa.verdict(video, pf) == ("scrap", "video_page", None)
    learned = ql.prefilter({"domain": {"x.example.com"}, "handle": set(), "phrase": []})
    assert qa.verdict(ok, learned) == ("scrap", "learned_domain", None)


# ---------- database ----------

def test_patterns_activate_at_two_hits_or_manual_and_are_tenant_scoped(db):
    a, _ = db.new_tenant("other"); b, _ = db.new_tenant("other")
    with db.app() as c, session.tenant_tx(c, a, "SYSTEM") as t:
        assert ql.record(t, a, "handle", "@dealer9") == ("dealer9", "candidate")
        assert ql.record(t, a, "handle", "dealer9") == ("dealer9", "auto_active")
        assert ql.record(t, a, "phrase", "Booking open", source="manual") == ("booking open", "auto_active")
        assert ql.record(t, a, "domain", "reddit.com") is None
        t.execute("UPDATE qa_learned_patterns SET status = 'disabled' WHERE pattern = 'booking open'")
        assert ql.record(t, a, "phrase", "booking open", source="manual")[1] == "disabled"           # a person's "off" stays off
        assert ql.active(t) == {"domain": set(), "handle": {"dealer9"}, "phrase": []}
    with db.app() as c, session.tenant_tx(c, b, "SYSTEM") as t:
        assert ql.active(t) == {"domain": set(), "handle": set(), "phrase": []}


def test_migration_011_applies_twice_cleanly(db):
    applied, skipped = migrate.apply(db.migrator_dsn)
    assert applied == [] and "011" in skipped
    sql = pathlib.Path(next(p for v, _n, p in migrate.files() if v == "011")).read_text(encoding="utf-8")
    with psycopg.connect(db.migrator_dsn, autocommit=True) as c:
        c.execute(sql); c.execute(sql)


def test_run_audits_its_leads_and_filters_and_csv_show_qa(db, monkeypatch):
    tid, ind = db.new_tenant("education", credits_amount=50)
    hot, warm, _cid = _seed(db, tid, ind, monkeypatch)
    with db.app() as c, session.tenant_tx(c, tid) as t:
        rows = t.execute("SELECT qa_status, qa_reason, qa_checked_at FROM contacts").fetchall()
    assert len(rows) == 2 and all(r["qa_checked_at"] and r["qa_status"] == "passed" for r in rows)
    client, _r = make_client(db)
    h = bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    assert len(client.get("/v1/leads?qa=passed", headers=h).json()["items"]) == 2
    assert client.get("/v1/leads?qa=unchecked", headers=h).json()["items"] == []
    assert client.get("/v1/leads?qa=bogus", headers=h).status_code == 422
    assert {r["qa_status"] for r in _csv(client, h)} == {"passed"}


def test_mark_scrap_learns_and_the_next_run_skips_and_rejects(db, monkeypatch):
    tid, ind = db.new_tenant("education", credits_amount=50)
    hot, warm, _cid = _seed(db, tid, ind, monkeypatch)
    client, r = make_client(db)
    h = bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    admin = bearer(user(db, tid, "TENANT_ADMIN"), tid, "TENANT_ADMIN")
    lead = next(x for x in client.get("/v1/leads", headers=h).json()["items"] if x["domain"] == hot)
    res = client.post(f"/v1/leads/{lead['id']}/mark-scrap", headers=h, json={"reason": "broker", "phrase": "Booking open"})
    assert res.status_code == 200, res.text
    assert res.json()["learned"] == ["domain", "phrase"] and res.json()["qa_status"] == "scrap"
    assert client.post(f"/v1/leads/{lead['id']}/mark-scrap", headers=h, json={"reason": "nope"}).status_code == 422
    mirror = r.get(f"sig:qa:{tid}")
    assert mirror and hot not in mirror and ql.digest(hot) in mirror and "booking open" in mirror
    assert [x["domain"] for x in client.get("/v1/leads?qa=scrap", headers=h).json()["items"]] == [hot]
    assert [x["domain"] for x in client.get("/v1/leads?qa=not_scrap", headers=h).json()["items"]] == [warm]
    m = client.get("/v1/qa/metrics", headers=h).json()
    assert m["leads"] == {"passed": 1, "review": 0, "scrap": 1, "unchecked": 0} and m["scrap_rate"] == 0.5
    assert m["patterns"]["domain"]["auto_active"] == 1 and m["patterns"]["phrase"]["auto_active"] == 1
    assert hot not in json.dumps(m) and "booking" not in json.dumps(m)                       # counts only
    # next run: the scrapped domain is in the discovery skip set and a signal from it is rejected before settlement
    seen = []
    assert _run(db, tid, ind, monkeypatch, [_sig(f"shop.{hot}", "another branch")], seen=seen) != "SUCCEEDED"     # nothing saved
    assert hot in seen[0]
    with db.app() as c, session.tenant_tx(c, tid) as t:
        codes = [x["reason_code"] for x in t.execute("SELECT reason_code FROM source_items WHERE status = 'REJECTED'").fetchall()]
    assert "LEARNED_SCRAP" in codes
    # patterns: admins only; switching one off removes it from the active set
    assert client.get("/v1/qa/patterns", headers=h).status_code == 403
    pats = client.get("/v1/qa/patterns", headers=admin).json()
    pid = next(p["id"] for p in pats if p["kind"] == "domain")
    assert client.patch(f"/v1/qa/patterns/{pid}", headers=admin, json={"status": "disabled"}).json()["status"] == "disabled"
    assert ql.digest(hot) not in r.get(f"sig:qa:{tid}")
    assert client.patch("/v1/qa/patterns/999999999", headers=admin, json={"status": "disabled"}).status_code == 404
    assert client.post("/v1/qa/audit", headers=h).status_code == 403
    assert client.post("/v1/qa/audit", headers=admin).json()["checked"] == 0               # nothing left unchecked
    other, _ = db.new_tenant("other")
    oh = bearer(user(db, other, "MEMBER"), other, "MEMBER")
    assert client.post(f"/v1/leads/{lead['id']}/mark-scrap", headers=oh, json={"reason": "broker"}).status_code == 404
    assert client.get("/v1/qa/metrics", headers=oh).json()["total"] == 0


def test_auditor_learns_a_broker_handle_at_two_hits(db):
    tid, ind = db.new_tenant("other", credits_amount=10)
    cid, tok, hold = K.campaign(db, tid, ind, reserve=5)
    from signal_platform.db import settle
    quote = "We have plots in Besa, call for site visit"
    with db.app() as c:
        for i in range(2):
            n = uuid.uuid4().hex[:8]
            res = settle.settle_accepted_item_atomic(c, tid, cid, tok, hold["id"] if isinstance(hold, dict) else hold, "b2c_public_intent", f"it-{n}", f"c{i}", K.cand(
                n=n, email=None, full_name=None, company_domain=None, company_name=f"Public Buyer {n}", profile_url=platforms.canon(f"https://www.youtube.com/watch?v=abcdefghij{i}&lc=Ug{n}"),
                outreach={"platform": "YouTube", "public_handle": "@dealer9", "buyer_quote": quote,
                          "source_url": f"https://www.youtube.com/watch?v=abcdefghij{i}&lc=Ug{n}"}))
            assert res["status"] == "ACCEPTED", res
    with db.app() as c:
        out = qa.audit(c, tid)
    assert out["checked"] == 2 and out["scrap"] == 2 and out["learned"] == 2 and out["activated"] == 1
    with db.app() as c, session.tenant_tx(c, tid, "SYSTEM") as t:
        assert ql.active(t)["handle"] == {"dealer9"}
