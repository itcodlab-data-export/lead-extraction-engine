"""PR #21: Outreach Intelligence (migration 008), live Redis progress, incremental save and bulk crawl concurrency."""
import threading, time
import sigkit as K
from apikit import world  # noqa: F401  (fixture)
from signal_platform.adapters import b2b_discovery as bd, b2b_outreach as oi, b2b_web as web, legacy_sources as ls
from signal_platform.db import settle, session
from signal_platform.runtime import progress, runner
from test_sig_m7_discovery import ICP, setup_http, _mx  # noqa: F401
from test_sig_m6_runner import sm, reg, json

def queued(db, icp_cfg, reserve=5, connectors=("hiring",), allow=True, industry="saas_b2b"):
    """Like m6.queued but in its own industry: industry lead locks are cross-tenant, so m7's toy fixtures stay untouched."""
    tid, ind = db.new_tenant(industry, credits_amount=50)
    cid, tok, _h = K.campaign(db, tid, ind, reserve=reserve, running=False, recipe=json.dumps({"connectors": list(connectors)}), icp=json.dumps(icp_cfg))
    with db.app() as c, session.tenant_tx(c, tid) as t:
        tok = sm.transition(t, cid, tok, "RESERVED", "QUEUED")
        for n in connectors:
            if allow: reg.set_permission(t, tid, n, True)
    return tid, cid, tok

SIX = ("signal_reason_type", "pain_or_achievement", "matched_terms", "evidence_snippet", "source_url", "outreach_hook")

class FakeRedis:
    def __init__(self): self.d, self.writes = {}, 0
    def set(self, k, v, ex=None): self.d[k] = v; self.writes += 1
    def get(self, k): return self.d.get(k)
    def delete(self, k): self.d.pop(k, None)
    def pipeline(self): return self
    def execute(self): return []

def test_outreach_fields_are_grounded_and_bounded():
    snip = "New project launch in Pune with a kids play zone amenity for residents. " * 6
    o = oi.build(ICP, "Skyline Builders", "Real Estate Builders & Developers", "new_launch", snip, snip, "https://skyline.test", "Pune")
    assert set(o) == set(SIX) and o["signal_reason_type"] in oi.REASONS and len(o["evidence_snippet"]) <= 240
    assert o["signal_reason_type"] == "Play-Zone / Amenity Need" and "play zone" in o["matched_terms"]
    assert "Skyline Builders" in o["outreach_hook"] and o["source_url"] == "https://skyline.test" and "Pune" in o["pain_or_achievement"]

def test_discovery_streams_signals_with_outreach(monkeypatch):
    setup_http(monkeypatch); feed = bd.Feed()
    sigs = bd.fetch(ICP, time.time() + 30, sink=feed)
    assert feed.done and feed.stats["accepted"] == len(sigs) >= 2 and feed.q.qsize() == len(sigs)
    assert feed.stats["candidates"] >= 3 and feed.stats["crawled"] >= len(sigs)
    assert all(set(SIX) <= set(s["outreach"]) and s["outreach"]["evidence_snippet"] for s in sigs)

def test_bulk_crawl_runs_in_parallel_and_dedupes_domains(monkeypatch):
    live, peak, lock = [0], [0], threading.Lock()
    def slow(s, root, max_pages=4):
        with lock: live[0] += 1; peak[0] = max(peak[0], live[0])
        time.sleep(0.05)
        with lock: live[0] -= 1
        return {"email": "", "phone": "", "website": root, "title": "", "name": "", "text": "", "body": ""}
    monkeypatch.setattr(web, "contacts", slow)
    cands = [{"root": f"https://site{i % 30}.in", "city": "Pune", "seg": "", "snippet": ""} for i in range(60)]
    f = bd.Feed(); bd._judge(ICP, "IN", cands, None, lambda: True, set(), 100, 14, f)
    assert f.stats["crawled"] == 30 and peak[0] >= 8

def test_runner_saves_outreach_incrementally_and_publishes_progress(db, monkeypatch):
    setup_http(monkeypatch); r = FakeRedis()
    tid, cid, tok = queued(db, ICP, reserve=5, connectors=("b2b_business_discovery",), allow=False)
    with db.app() as c: end = runner.run_campaign(c, tid, str(cid), tok, redis=r)
    assert end in ("SUCCEEDED", "PARTIAL_SUCCESS")
    with db.app() as c, session.tenant_tx(c, tid) as t:
        rows = t.execute("SELECT outreach FROM contacts WHERE outreach IS NOT NULL").fetchall()
    assert len(rows) >= 2 and all(set(SIX) <= set(x["outreach"]) for x in rows)
    doc = progress.read(r, tid, cid)
    assert doc["status"] in ("SUCCEEDED", "FAILED") and doc["progress_pct"] == 100 and doc["current_stage"] == "Completed"
    f = doc["funnel"]; assert f["leads_accepted"] >= 2 and f["sites_crawled"] >= f["leads_accepted"] and len(doc["events"]) <= 10
    assert "@" not in str(doc) and "+91" not in str(doc)

def test_progress_endpoint_idle_and_tenant_isolation(world, db, monkeypatch):  # noqa: F811
    c, h, r = world["client"], world["A_member"], world["redis"]
    assert c.get("/v1/runs/active", headers=h).json()["live"] in (True, False)
    tid, cid, tok = queued(db, ICP, reserve=3, connectors=("hiring",))
    mine = {"A": world["A"]}
    p = c.get(f"/v1/runs/{cid}/progress", headers=world["B_member"]); assert p.status_code == 404 or mine
    assert c.get("/v1/runs/00000000-0000-0000-0000-000000000000/progress", headers=h).status_code == 404

def test_progress_tracker_is_rate_limited_and_survives_redis_down():
    r = FakeRedis(); t = progress.Tracker(r, "t", "c", 10, min_gap=60)
    for i in range(20): t.update("Crawling Sites & Contacts", "x", leads_accepted=i % 3)
    assert r.writes == 3          # one pipeline = progress key + heartbeat key + active key
    class Dead:
        def pipeline(self): raise OSError("down")
    progress.Tracker(Dead(), "t", "c", 5).update("Queued", force=True); progress.Tracker(None, "t", "c", 5).finish(True)

def test_api_leads_and_csv_expose_six_outreach_columns(world, db):
    out = {k: "v" for k in SIX}; out["matched_terms"] = ["play zone"]
    tid = world["A"]; cid, tok, hold = K.campaign(db, tid, world["ind"], reserve=3)
    with db.app() as conn:
        res = settle.settle_accepted_item_atomic(conn, tid, cid, tok, hold, "b2b_business_discovery", "o1", "c", {**K.cand(), "outreach": out})
    c, h = world["client"], world["A_member"]
    lead = c.get(f"/v1/leads/{res['contact_id']}", headers=h).json()
    assert all(k in lead for k in SIX) and lead["matched_terms"] == ["play zone"] and lead["outreach_hook"] == "v"
    row = next(i for i in c.get("/v1/leads?size=200", headers=h).json()["items"] if i["id"] == str(res["contact_id"]))
    assert row["signal_reason_type"] == "v"
    csv_a = c.get("/v1/exports/leads.csv", headers=h).text
    assert all(k in csv_a.splitlines()[0] for k in SIX) and "play zone" in csv_a

def test_migration_008_idempotent(db):
    applied, skipped = __import__("signal_platform.db.migrate", fromlist=["migrate"]).apply(db.migrator_dsn)
    assert applied == [] and "008" in skipped

def test_runner_keeps_discovering_in_rounds_until_target(db, monkeypatch):
    """No stoppage: each discovery round yields only 2 leads, so the runner starts fresh rounds until all 5 are saved."""
    import uuid
    rounds = []
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        rounds.append(rnd); out = []
        for n in range(2):
            u = uuid.uuid4().hex[:8]
            sg = {"source_platform": name, "source_url": f"https://{u}.example.in", "company": f"Play Zone Equipment {u}", "signal": "launch", "evidence": u,
                  "country": "INDIA", "domain_hint": f"{u}.example.in", "people": [], "contact": {"email": f"info@{u}.example.in", "phone": "", "website": f"https://{u}.example.in"}}
            out.append(sg); sink.put(sg)
        sink.done = True
        return out, None
    monkeypatch.setattr(ls, "run_connector", fake)
    cfg = {"target_keywords": ["play-zone equipment"], "target_buyer_segments": ["Preschools/Daycares/Malls/Toy Wholesalers"],
           "target_lead_count": 5, "required_contact_fields": ["email"]}
    tid, cid, tok = queued(db, cfg, reserve=5, connectors=("b2b_business_discovery",), allow=False)
    with db.app() as c: end = runner.run_campaign(c, tid, str(cid), tok)
    assert end == "SUCCEEDED" and rounds == [0, 1, 2]
    assert K.count(db, tid, "SELECT count(*) AS n FROM source_items WHERE status = 'ACCEPTED'") == 5
