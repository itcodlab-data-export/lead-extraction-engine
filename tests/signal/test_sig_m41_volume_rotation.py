"""M41 gate (F17 volume): every campaign started at query round 0, so each new run with the same brief asked the same first searches,
met the same videos and sites, and saved mostly duplicates (B7: 17 YouTube buyers judged ok, 12 of them already saved). A campaign now
starts at its own stable query offset, and a resumed run keeps it. YouTube searches every Nagpur locality for both main assets, looks
at container videos up to 3 years old and reads deeper into comment pages. A campaign marked worker_pool=github is left in the queue by
the Render worker and runs only on the GitHub Actions bulk worker. All discovery is mocked; hosts are synthetic."""
import json
import pathlib
import uuid

import pytest
from pydantic import ValidationError
from test_sig_m11_outreach_runner import queued

from signal_platform.adapters import legacy_sources as ls
from signal_platform.api import schemas
from signal_platform.connectors.b2c_public_intent import profile, youtube
from signal_platform.packs import registry
from signal_platform.db import session
from signal_platform.runtime import runner, waves

ICP = {"target_keywords": ["toys"], "target_buyer_segments": ["Toy Wholesalers"], "target_locations": ["Nagpur, India"],
       "client_offering": "Wholesale toys", "required_contact_fields": [], "target_lead_count": 1}

def _sig(name):
    h = f"q{uuid.uuid4().hex[:10]}.example.in"
    return {"source_platform": name, "source_url": f"https://{h}", "company": f"Toy House {h[:6]}", "signal": "new store launch", "evidence": h,
            "country": "INDIA", "domain_hint": h, "people": [], "contact": {"email": f"info@{h}", "phone": "", "website": f"https://{h}"}}

def _fake(rounds):
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        rounds.append(rnd); sink.put(_sig(name)); sink.done = True; return [], None
    return fake

def _state(db, tid, cid):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        return t.execute("SELECT state FROM campaigns WHERE id = %s", (cid,)).fetchone()["state"]

# ---- query offset ----
def test_offset_is_stable_per_campaign_and_spreads_runs(monkeypatch):
    monkeypatch.delenv("SIGNAL_QUERY_OFFSET")
    ids = [str(uuid.uuid4()) for _ in range(40)]
    offs = [waves.offset(i) for i in ids]
    assert offs == [waves.offset(i) for i in ids] and all(0 <= o < waves.OFFSET_SPAN for o in offs)
    assert len(set(offs)) >= 35 and waves.offset(None) == 0
    assert waves.rnd(1, 2, 100) == 100 + waves.BURSTS + 2 and waves.rnd(1, 2) == waves.BURSTS + 2
    assert waves.fresh(4, ids[0])["cursor_state"]["offset"] == offs[0] and waves.fresh(4)["cursor_state"]["offset"] == 0
    monkeypatch.setenv("SIGNAL_QUERY_OFFSET", "0")
    assert waves.offset(ids[0]) == 0

def test_a_new_campaign_asks_from_its_own_offset_and_keeps_it(db, monkeypatch):
    monkeypatch.delenv("SIGNAL_QUERY_OFFSET")
    rounds = []
    monkeypatch.setattr(ls, "run_connector", _fake(rounds))
    tid, cid, tok = queued(db, ICP, reserve=1, connectors=("b2b_business_discovery",), allow=False, industry="other")
    with db.app() as c: assert runner.run_campaign(c, tid, str(cid), tok) == "SUCCEEDED"
    with db.app() as c, session.tenant_tx(c, tid) as t: cp = waves.load(t, cid)
    assert rounds[0] == waves.offset(str(cid)) and cp["cursor_state"]["offset"] == waves.offset(str(cid))

def test_a_resumed_run_keeps_its_saved_offset(db, monkeypatch):
    monkeypatch.delenv("SIGNAL_QUERY_OFFSET")
    rounds = []
    monkeypatch.setattr(ls, "run_connector", _fake(rounds))
    tid, cid, tok = queued(db, ICP, reserve=1, connectors=("b2b_business_discovery",), allow=False, industry="other")
    cp = waves.fresh(4, str(cid)); cp.update(current_wave=2); cp["cursor_state"].update(connector=0, burst=1, offset=500)
    with db.app() as c, session.tenant_tx(c, tid, "SYSTEM") as t: waves.save(t, tid, cid, cp)
    with db.app() as c: assert runner.run_campaign(c, tid, str(cid), tok) == "SUCCEEDED"
    assert rounds[0] == waves.rnd(1, 1, 500)

# ---- worker pool ----
def test_campaign_accepts_only_known_worker_pools():
    base = {"name": "x", "connectors": ["b2b_business_discovery"], "credits": 5}
    assert schemas.CampaignCreate(**base).worker_pool == "api"
    assert schemas.CampaignCreate(**base, worker_pool="github").worker_pool == "github"
    with pytest.raises(ValidationError):
        schemas.CampaignCreate(**base, worker_pool="laptop")

def test_github_pool_campaign_waits_for_the_github_worker(db, monkeypatch):
    rounds = []
    monkeypatch.setattr(ls, "run_connector", _fake(rounds))
    tid, cid, tok = queued(db, {**ICP, "worker_pool": "github"}, reserve=1, connectors=("b2b_business_discovery",), allow=False, industry="other")
    with db.app() as c: assert runner.run_campaign(c, tid, str(cid), tok) is None      # the Render worker leaves it queued
    assert rounds == [] and _state(db, tid, cid) == "QUEUED"
    monkeypatch.setenv("SIGNAL_WORKER_POOL", "github")
    assert runner.pool_ok({"worker_pool": "github"}) and runner.pool_ok({}) and runner.pool_ok(None)

def test_api_pool_campaigns_run_anywhere(monkeypatch):
    monkeypatch.setenv("SIGNAL_WORKER_POOL", "github")
    assert runner.pool_ok({"worker_pool": "api"}) and runner.pool_ok({})
    monkeypatch.delenv("SIGNAL_WORKER_POOL")
    assert not runner.pool_ok({"worker_pool": "github"})

def test_bulk_worker_workflow_joins_the_github_pool():
    wf = (pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/signal_bulk_worker.yml").read_text()
    assert 'SIGNAL_WORKER_POOL: "github"' in wf and 'SIGNAL_WORKER: "0"' in wf

# ---- YouTube depth ----
NAGPUR = {"industry_pack": "in_home_construction", "sub_niche": "land_plots_flats", "mode": "b2c_public_intent",
          "target_locations": ["Nagpur, Maharashtra"], "target_buyer_segments": ["Home buyers with Rs 20L to 30L budget", "Nagpur salaried families"]}

def test_every_locality_is_searched_for_both_main_assets():
    prof = profile.build(registry.apply(dict(NAGPUR)))
    a0, a1 = prof["assets"][0], prof["assets"][1]
    seen = {q for r in range(200) for q in youtube.search_queries(prof, r, n=3)}
    for c in ("wardha road", "mihan", "besa", "beltarodi", "hingna"):
        if c in prof["corridors"]:
            assert f"{c} nagpur {a0}" in seen and f"{c} nagpur {a1}" in seen

def test_container_window_and_comment_depth(monkeypatch):
    assert youtube.WINDOW_DAYS >= 1095 and youtube.PAGES >= 3 and youtube.BUSY_EXTRA >= 5
    calls = []
    def get(s, path, **p):
        calls.append((path, p))
        if path == "search": return 200, {"items": [{"id": {"videoId": "vid1"}, "snippet": {"title": "Besa Nagpur plot tour", "description": "", "channelId": "ch"}}]}
        if path == "videos": return 200, {"items": [{"id": "vid1", "statistics": {"commentCount": str(youtube.BUSY + 1)}}]}
        return 200, {"items": [], "nextPageToken": "t"}
    monkeypatch.setattr(youtube, "_get", get)
    monkeypatch.setattr(youtube, "key", lambda: "k")
    monkeypatch.setattr(youtube, "container_ok", lambda prof, v: True)
    prof = profile.build(registry.apply(dict(NAGPUR)))
    youtube.collect(None, prof, 0, lambda *a, **k: True, searches=1)
    after = [p["publishedAfter"] for path, p in calls if path == "search"][0]
    assert after[:4] <= str(int(__import__("datetime").date.today().year) - 3)
    assert sum(path == "commentThreads" for path, _ in calls) == youtube.PAGES + youtube.BUSY_EXTRA
