"""M19 gate (Slice 3): run reliability + transparent drops. A host that keeps failing is skipped for a cool-down (per-domain circuit
breaker); every dropped candidate is counted under one fixed reason (11 keys, zero PII) in the live progress doc, in
GET /v1/runs/{id}/progress and in the campaign.finished summary; the worker keeps a short-lived heartbeat key so a dead run shows as
stalled; unexpected API errors return a fixed body with no internals; one tenant can never read another tenant's run. HTTP is mocked."""
import datetime as dt
import json

import requests
import sigkit as K
from apikit import bearer, make_client, user
from fastapi.testclient import TestClient
from test_sig_m11_outreach_runner import FakeRedis
from test_sig_m12_b2c_public_intent import NOW, PROF, post
from test_sig_m13_identity import ICP as ID_ICP

from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import b2b_http as http
from signal_platform.adapters import legacy_sources as ls
from signal_platform.connectors import b2c_public_intent as b2c
from signal_platform.db import session
from signal_platform.runtime import progress, runner


class Boom:
    def __init__(self): self.calls = 0
    def request(self, *a, **k):
        self.calls += 1
        raise requests.ConnectionError("refused")

def test_circuit_breaker_opens_after_failures_then_recovers(monkeypatch):
    http.breaker_reset()
    clock = [1000.0]
    monkeypatch.setattr(http, "_safe", lambda u: True)
    monkeypatch.setattr(http, "POLITE_SEC", 0)
    monkeypatch.setattr(http, "_now", lambda: clock[0])
    s = Boom()
    for _ in range(http.BREAKER_FAILS): assert http.request_status(s, "GET", "https://down.example.in/contact") == (0, "")
    assert s.calls == http.BREAKER_FAILS
    assert http.request_status(s, "GET", "https://down.example.in/about") == (0, "") and s.calls == http.BREAKER_FAILS   # open: not sent
    assert http.breaker_open("down.example.in") and not http.breaker_open("other.example.in")
    clock[0] += http.BREAKER_COOL_SEC + 1
    http.request_status(s, "GET", "https://down.example.in/") ; assert s.calls == http.BREAKER_FAILS + 1                  # half-open try
    http.breaker_reset()

def _got(**kw):
    return {"email": "", "phone": "", "name": "Acme", "title": "Acme", "website": "https://acme.example.in", "text": "", "body": "", "pages": 1, **kw}

def test_b2b_drop_reasons_are_counted(monkeypatch):
    feed = bd.Feed()
    cand = {"root": "https://acme.example.in", "city": "Surat", "seg": "", "snippet": "", "link": ""}
    for got, key in ((_got(pages=0), "crawl_timeout"), (_got(mx_dropped=1), "invalid_mx"), (_got(), "no_contact")):
        monkeypatch.setattr(bd.web, "contacts", lambda s, root, g=got: g)
        assert bd._one(None, cand, "IN", ID_ICP, lambda: True, set(), feed) is None
        assert feed.stats["drops"][key] >= 1, key
    portal = _got(email="info@propx.example.com", website="https://propx.example.com", title="Property in India",
                  text="Property in India Buy, sell and rent property. 5000+ new launch projects by top builders in Surat",
                  body="Search new launch projects in Surat by top builders. Post property free. India. Call +919000000001")
    monkeypatch.setattr(bd.web, "contacts", lambda s, root: portal)
    assert bd._one(None, {**cand, "root": "https://propx.example.com"}, "IN", ID_ICP, lambda: True, set(), feed) is None
    assert sum(feed.stats["drops"].values()) == 4 and set(feed.stats["drops"]) <= set(progress.DROPS)

def test_b2c_drop_reasons_are_counted(monkeypatch):
    posts = [post(), post(url="https://www.reddit.com/r/pune/comments/x1/flat/", title="Looking for flat in Pune Baner", snippet="budget 60 lakh"),
             post(url="https://www.reddit.com/r/nagpur/comments/x2/ad/", title="Plots for sale near Wardha Road Nagpur booking open",
                  snippet="Free site visit, call for price. Booking open now.")]
    monkeypatch.setattr(b2c, "_collect", lambda *a, **k: posts)
    feed = bd.Feed()
    icp = {"client_offering": "residential plots near Nagpur around 25 Lakhs (MIHAN, Wardha Road)", "target_keywords": ["plot Nagpur"],
           "target_locations": ["Nagpur (MIHAN, Wardha Road)"], "target_buyer_segments": ["Direct Homebuyers Looking for Plots"]}
    b2c.fetch(icp, __import__("time").time() + 30, s=__import__("types").SimpleNamespace(), sink=feed)
    d = feed.stats["drops"]
    assert d["off_geo"] == 1 and d["broker_spam"] == 1 and feed.stats["accepted"] == 1

def _sig(host):
    return {"source_platform": "b2b_business_discovery", "source_url": f"https://{host}", "company": "Sprout Kids Academy",
            "signal": "Sprout Kids Academy - Preschools in Nagpur | intent: launch - preschool", "evidence": "e", "country": "INDIA",
            "domain_hint": host, "people": [], "contact": {"email": f"admissions@{host}", "phone": "", "website": f"https://{host}"},
            "outreach": {"evidence_snippet": "e", "source_url": f"https://{host}"}}

def test_runner_reports_drop_reasons_without_pii(db, monkeypatch):
    host = f"m19-{__import__('uuid').uuid4().hex[:6]}.example.in"
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        if rnd == 0: sink.stats["drops"]["off_geo"] += 2; sink.stats["drops"]["broker_spam"] += 1   # later rounds find nothing new
        sink.put(_sig(host)); sink.put(_sig(host))                    # the second copy is the same item: counted as duplicate
        sink.done = True
        return [], None
    monkeypatch.setattr(ls, "run_connector", fake)
    tid, ind = db.new_tenant("finance", credits_amount=50)
    cfg = {"target_keywords": ["preschool"], "target_buyer_segments": ["Preschools"], "target_lead_count": 2, "required_contact_fields": []}
    cid, tok, _h = K.campaign(db, tid, ind, reserve=2, running=False, recipe=json.dumps({"connectors": ["b2b_business_discovery"]}), icp=json.dumps(cfg))
    with db.app() as c, session.tenant_tx(c, tid) as t: tok = runner.sm.transition(t, cid, tok, "RESERVED", "QUEUED")
    r = FakeRedis()
    with db.app() as c: runner.run_campaign(c, tid, str(cid), tok, redis=r)
    doc = progress.read(r, tid, cid)
    d = doc["drop_reasons"]
    assert set(d) == set(progress.DROPS) and d["off_geo"] == 2 and d["broker_spam"] == 1 and d["duplicate"] >= 1
    assert host not in json.dumps(doc) and "@" not in json.dumps(doc["drop_reasons"])
    with db.app() as c, session.tenant_tx(c, tid) as t:
        meta = t.execute("SELECT metadata_json FROM campaign_events WHERE campaign_id = %s AND event_type = 'campaign.finished'", (cid,)).fetchone()
    assert meta["metadata_json"]["drop_reasons"]["off_geo"] == 2

def test_progress_endpoint_drop_reasons_heartbeat_and_isolation(db):
    a, ind = db.new_tenant("other", credits_amount=10)
    b, _ = db.new_tenant("other")
    cid, _tok, _h = K.campaign(db, a, ind, reserve=1)                     # RUNNING
    client, r = make_client(db)
    ha, hb = bearer(user(db, a, "MEMBER"), a, "MEMBER"), bearer(user(db, b, "MEMBER"), b, "MEMBER")
    r.delete(progress._k(a, cid), progress._hb(a, cid))
    doc = client.get(f"/v1/runs/{cid}/progress", headers=ha).json()
    assert set(doc["drop_reasons"]) == set(progress.DROPS)                 # fallback doc (no Redis progress) still has the keys
    trk = progress.Tracker(r, a, cid, 1); trk.update("Crawling Sites & Contacts", "x", force=True)
    assert r.ttl(progress._hb(a, cid)) > 0
    assert client.get(f"/v1/runs/{cid}/progress", headers=ha).json()["stalled"] is False
    r.delete(progress._hb(a, cid))
    assert client.get(f"/v1/runs/{cid}/progress", headers=ha).json()["stalled"] is True
    assert client.get(f"/v1/runs/{cid}/progress", headers=hb).status_code == 404     # other tenant: not found
    r.delete(progress._k(a, cid))

def test_unexpected_errors_return_a_fixed_body(db):
    client, _r = make_client(db)
    def boom(): raise RuntimeError("password=hunter2 host=db.internal")
    client.app.add_api_route("/v1/_m19_boom", boom)
    res = TestClient(client.app, raise_server_exceptions=False).get("/v1/_m19_boom")
    assert res.status_code == 500 and res.json()["detail"] == "Internal error" and "hunter2" not in res.text and "db.internal" not in res.text

def test_b2c_classify_reason_map_is_complete():
    assert set(b2c.DROP_MAP.values()) <= set(progress.DROPS)
    assert {"portal", "seller", "offgeo", "stale", "no_intent", "low_score"} <= set(b2c.DROP_MAP)
    _ = (NOW, PROF, dt)
