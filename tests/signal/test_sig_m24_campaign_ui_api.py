"""M24 gate (Slice W3 screens): the live runner reads wave x/y, the target, the stop reason and per-provider badges (counts and status codes only)
from GET /v1/runs/{id}/progress, also after the Redis doc is gone; the leads list and the CSV export carry the buyer columns (quote, parent post,
voluntary contact). All HTTP is mocked; every host, handle and number is synthetic."""
import uuid

from test_sig_m11_outreach_runner import FakeRedis, queued
from test_sig_m22_waves_runner import ICP

from signal_platform.adapters import exporter
from signal_platform.adapters import legacy_sources as ls
from signal_platform.api import routes_leads, routes_runs
from signal_platform.db import session
from signal_platform.runtime import progress, runner, waves


def _sig(name):
    h = f"w{uuid.uuid4().hex[:10]}.example.in"
    return {"source_platform": name, "source_url": f"https://{h}", "company": f"Toy House {h[:6]}", "signal": "new store launch", "evidence": h,
            "country": "INDIA", "domain_hint": h, "people": [], "contact": {"email": f"info@{h}", "phone": "", "website": f"https://{h}"}}

def _fake(monkeypatch):
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        sink.stats["waterfall"] = {"serper": {"calls": 1, "posts": 0, "fails": 1, "last": 402}, "ddg": {"calls": 3, "posts": 9, "fails": 0, "last": 200}}
        sink.put(_sig(name)); sink.done = True; return [], None
    monkeypatch.setattr(ls, "run_connector", fake)

def test_progress_doc_has_wave_target_stop_reason_and_provider_badges(db, monkeypatch):
    _fake(monkeypatch)
    tid, cid, tok = queued(db, {**ICP, "target_lead_count": 2}, reserve=2, connectors=("b2b_business_discovery",), allow=False, industry="other")
    r = FakeRedis()
    with db.app() as c: assert runner.run_campaign(c, tid, str(cid), tok, redis=r) == "SUCCEEDED"
    live = progress.read(r, tid, cid)
    assert live["target"] == 2 and live["providers"]["serper"] == {"posts": 0, "fails": 2, "last": 402} and live["providers"]["ddg"]["posts"] == 18
    with db.app() as c, session.tenant_tx(c, tid) as t:
        doc = routes_runs._doc(t, FakeRedis(), tid, cid)                      # Redis doc expired: rebuilt from Neon
    assert doc["wave"] == {"current": 1, "total": 4} and doc["stop_reason"] == "target_reached" and doc["target"] == 2
    assert doc["providers"]["ddg"] == {"posts": 18, "fails": 0, "last": 200} and "example.in" not in str(doc["providers"])
    assert waves.provider_badges({"provider_state": {}}) == {}

def test_leads_and_csv_carry_buyer_columns():
    for k in ("buyer_quote", "parent_context", "public_contact_in_post"):
        assert k in routes_leads.OUT_KEYS and k in exporter.COLUMNS
    row = {k: None for k in exporter.COLUMNS} | {"outreach": {"buyer_quote": "=rate kya hai", "parent_context": "Plots near Besa", "public_contact_in_post": "+buyer@example.test",
                                                               "matched_terms": ["plot"]}}
    csv = exporter.to_csv([row])
    head, line = csv.splitlines()[:2]
    assert "buyer_quote" in head and "'=rate kya hai" in line and "'+buyer@example.test" in line     # formula-injection guard still applies
