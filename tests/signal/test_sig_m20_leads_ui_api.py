"""M20 gate (Slice 4): the API behind the leads filter bar, the filtered CSV export and the real-data insights page.
The CSV export takes the same filters as the leads table (client, mode, tier, MX verified, search), so "Export Filtered CSV" downloads
exactly what is on screen. /v1/insights adds lead-quality counts and the drop-reason totals of finished runs in the last 30 days, all
read from the tenant's own rows (RLS), counts only. All HTTP is mocked; names and hosts are synthetic."""
import csv
import io
import json
import uuid

import sigkit as K
from apikit import bearer, make_client, user
from test_sig_m18_lead_quality_suppression import _sig

from signal_platform.adapters import lead_quality as lq
from signal_platform.adapters import legacy_sources as ls
from signal_platform.db import journal, session
from signal_platform.runtime import progress, runner


def _seed(db, tid, ind, monkeypatch):
    """Two saved leads in one B2B run: one HOT with an MX-checked email, one WARM reachable by phone only."""
    hot, warm = f"hot-{uuid.uuid4().hex[:6]}.example.com", f"warm-{uuid.uuid4().hex[:6]}.example.com"
    w = _sig(warm, "opened a second branch")
    w["company"], w["contact"] = "Bright Steps Play School", {"email": "", "phone": "+9190" + str(uuid.uuid4().int)[:8], "website": f"https://{warm}"}
    w["quality"] = lq.b2b(seg_pts=20, tr_pts=25, email=False, phone=True, website=True)
    sigs = [_sig(hot, "launched a new campus"), w]

    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        for s in sigs: sink.put(s)
        sink.done = True
        return list(sigs), None
    monkeypatch.setattr(ls, "run_connector", fake)
    cfg = {"target_keywords": ["preschool"], "target_buyer_segments": ["Preschools"], "target_lead_count": 2, "required_contact_fields": []}
    cid, tok, _h = K.campaign(db, tid, ind, reserve=2, running=False, recipe=json.dumps({"connectors": ["b2b_business_discovery"]}), icp=json.dumps(cfg))
    with db.app() as c, session.tenant_tx(c, tid) as t: tok = runner.sm.transition(t, cid, tok, "RESERVED", "QUEUED")
    with db.app() as c: assert runner.run_campaign(c, tid, str(cid), tok) == "SUCCEEDED"
    return hot, warm, cid

def _csv(client, h, qs=""):
    res = client.get(f"/v1/exports/leads.csv{qs}", headers=h)
    assert res.status_code == 200, res.text
    return list(csv.DictReader(io.StringIO(res.text)))

def test_csv_export_applies_the_leads_table_filters(db, monkeypatch):
    tid, ind = db.new_tenant("education", credits_amount=50)
    other, _ = db.new_tenant("other")
    hot, warm, _cid = _seed(db, tid, ind, monkeypatch)
    client, _r = make_client(db)
    h = bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    assert {r["domain"] for r in _csv(client, h)} == {hot, warm}
    assert [r["domain"] for r in _csv(client, h, "?tier=HOT")] == [hot]
    assert [r["domain"] for r in _csv(client, h, "?tier=WARM")] == [warm]
    assert [r["domain"] for r in _csv(client, h, "?mx_verified=true")] == [hot]
    assert [r["domain"] for r in _csv(client, h, "?q=bright")] == [warm]
    assert {r["domain"] for r in _csv(client, h, "?mode=B2B")} == {hot, warm} and _csv(client, h, "?mode=B2C") == []
    assert _csv(client, h, f"?client={uuid.uuid4()}") == []
    for bad in ("?tier=COLD", "?mode=B2X", "?q=" + "x" * 101):
        assert client.get(f"/v1/exports/leads.csv{bad}", headers=h).status_code == 422
    other_h = bearer(user(db, other, "MEMBER"), other, "MEMBER")
    assert _csv(client, other_h) == []                                                             # tenant isolation (RLS)
    assert client.get("/v1/exports/leads.xlsx?tier=HOT", headers=h).status_code == 200

def test_leads_table_and_export_agree(db, monkeypatch):
    tid, ind = db.new_tenant("education", credits_amount=50)
    _seed(db, tid, ind, monkeypatch)
    client, _r = make_client(db)
    h = bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    for qs in ("", "?tier=HOT", "?mx_verified=true", "?q=bright", "?mode=B2C"):
        table = client.get(f"/v1/leads{qs}", headers=h).json()["items"]
        assert sorted(x["domain"] for x in table) == sorted(r["domain"] for r in _csv(client, h, qs))

def test_insights_quality_and_drop_reasons_are_real_counts(db, monkeypatch):
    tid, ind = db.new_tenant("education", credits_amount=50)
    other, _ = db.new_tenant("other")
    _hot, _warm, cid = _seed(db, tid, ind, monkeypatch)
    with db.app() as c, session.tenant_tx(c, tid, "SYSTEM") as t:
        journal.emit_event(t, tid, "campaign.finished", {"state": "SUCCEEDED", "accepted": 0, "drop_reasons": {"off_geo": 3, "low_score": 2}}, cid)
        journal.emit_event(t, tid, "campaign.finished", {"state": "SUCCEEDED", "accepted": 0, "drop_reasons": {"off_geo": 1, "bogus": 9}}, cid)
    client, _r = make_client(db)
    body = client.get("/v1/insights", headers=bearer(user(db, tid, "MEMBER"), tid, "MEMBER")).json()
    q = body["quality"]
    assert (q["total"], q["hot"], q["warm"], q["mx_verified"], q["phone_only"], q["public_thread"], q["b2b"], q["b2c"]) == (2, 1, 1, 1, 1, 0, 2, 0)
    assert 60 <= q["avg_score"] <= 100
    drops = {d["reason"]: d["n"] for d in body["drop_reasons"]}
    assert drops["off_geo"] == 4 and drops["low_score"] == 2 and "bogus" not in drops                # fixed keys only
    assert set(drops) <= set(progress.DROPS)
    blob = json.dumps(body)
    assert "example.com" not in blob and "+91" not in blob                                           # counts only, zero PII
    empty = client.get("/v1/insights", headers=bearer(user(db, other, "MEMBER"), other, "MEMBER")).json()
    assert empty["quality"]["total"] == 0 and empty["drop_reasons"] == []                             # tenant isolation
