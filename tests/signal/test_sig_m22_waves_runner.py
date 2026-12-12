"""M22 gate (Slice W1): multi-wave campaigns, deterministic planner, checkpoint + resume, headless runner token and CLI.
Waves stop the moment the target is reached, open the next wave when a wave runs dry, never save the same item twice across
waves, resume a requeued run from its saved wave, and stop with exactly one reason. The runner token maps to one tenant, is
compared in constant time, fails closed, and its JWT is never refreshed. Migration 010 applies twice. All discovery is mocked."""
import json
import os
import pathlib
import stat
import subprocess
import uuid

import psycopg
import pytest
import sigkit as K
import signal_runner as cli
from apikit import user
from test_sig_m11_outreach_runner import FakeRedis, queued

from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import legacy_sources as ls
from signal_platform.db import migrate, session
from signal_platform.runtime import campaign_planner as planner
from signal_platform.runtime import progress, runner, waves

ICP = {"target_keywords": ["toys"], "target_buyer_segments": ["Toy Wholesalers", "Play School"], "target_locations": ["Nagpur (MIHAN, Wardha Road), India"],
       "client_offering": "Wholesale toys and play-zone equipment", "required_contact_fields": []}

def _sig(name, host):
    return {"source_platform": name, "source_url": f"https://{host}", "company": f"Toy House {host[:6]}", "signal": "new store launch", "evidence": host,
            "country": "INDIA", "domain_hint": host, "people": [], "contact": {"email": f"info@{host}", "phone": "", "website": f"https://{host}"}}

def _uniq():
    return f"w{uuid.uuid4().hex[:10]}.example.in"

def _cp(db, tid, cid):
    with db.app() as c, session.tenant_tx(c, tid) as t: return waves.load(t, cid)

def _run(db, tid, cid, tok, r=None):
    with db.app() as c: return runner.run_campaign(c, tid, str(cid), tok, redis=r)

# ---------- planner ----------
def test_planner_is_deterministic_with_four_waves_and_gates():
    a, b = planner.plan(ICP, "b2b"), planner.plan(dict(ICP), "b2b")
    assert a == b and [w["name"] for w in a["waves"]] == list(waves.NAMES) and a["total_waves"] == 4
    assert a["waves"][0]["providers"]["b2b_business_discovery"] == ["serper", "ddg"]
    assert a["waves"][2]["providers"]["b2b_business_discovery"] == ["news_rss", "osm"]
    assert a["geo_lock"]["country"] == "IN" and "Nagpur" in a["geo_lock"]["places"]
    assert "99acres.com" in a["blocklists"]["portals"] and a["contact_gate"]["needs_one_of"][0] == "email_mx_verified"
    assert all(a["waves"][w]["queries"]["b2b_business_discovery"] for w in range(4))
    assert a["waves"][0]["queries"] != a["waves"][1]["queries"]                    # wave 2 asks new questions
    assert "MIHAN" in a["waves"][1]["icp"]["target_keywords"]                       # expansion adds nearby localities
    h = planner.plan({**ICP, "competitors": ["Rival.example.in"]}, "hybrid", max_waves=2)
    assert h["connectors"] == ["b2b_business_discovery", "b2c_public_intent"] and h["total_waves"] == 2
    assert h["blocklists"]["competitors"] == ["rival.example.in"] and set(h["contact_gate"]) == {"b2b", "b2c"}
    assert planner.plan(ICP, "b2c")["contact_gate"]["contact"] == "only_if_posted_by_buyer"

def test_wave_helpers():
    assert waves.stop_reason(5, 5, False) == "target_reached" and waves.stop_reason(4, 5, True) == "budget_cap"
    assert waves.stop_reason(4, 5, False) == "supply_exhausted"
    assert waves.total(None) == 4 and waves.total(9) == 4 and waves.total(0) == 1 and waves.total("2") == 2
    assert 45 <= waves.BURST_SEC <= 60 and waves.rnd(1, 0) == waves.BURSTS

def test_wave_providers_limit_b2b_sources(monkeypatch):
    used = []
    monkeypatch.setattr(bd.serper, "candidates", lambda *a, **k: used.append("serper") or [])
    monkeypatch.setattr(bd, "_engines", lambda *a, **k: used.append("ddg") or [])
    monkeypatch.setattr(bd.news, "candidates", lambda *a, **k: used.append("news_rss") or [])
    monkeypatch.setattr(bd, "_osm", lambda *a, **k: used.append("osm") or [])
    monkeypatch.setattr(bd, "_judge", lambda *a, **k: [])
    bd.fetch({**ICP, "_providers": ["news_rss", "osm"]}, 10 ** 12, s=bd.http.session())
    assert used == ["news_rss", "osm"]
    used.clear(); bd.fetch(dict(ICP), 10 ** 12, s=bd.http.session())
    assert used == ["serper", "ddg", "news_rss", "osm"]

# ---------- runner ----------
def test_waves_stop_when_target_is_reached(db, monkeypatch):
    calls = []
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        calls.append((rnd, tuple(icp.get("_providers") or ()), budget))
        for _ in range(2): sink.put(_sig(name, _uniq()))
        sink.done = True; return [], None
    monkeypatch.setattr(ls, "run_connector", fake)
    tid, cid, tok = queued(db, {**ICP, "target_lead_count": 5}, reserve=5, connectors=("b2b_business_discovery",), allow=False, industry="other")
    r = FakeRedis()
    assert _run(db, tid, cid, tok, r) == "SUCCEEDED"
    assert [c[0] for c in calls] == [0, 1, 2] and all(c[1] == ("serper", "ddg") for c in calls) and all(45 <= c[2] <= 60 for c in calls)
    cp = _cp(db, tid, cid)
    assert cp["stop_reason"] == "target_reached" and cp["current_wave"] == 1 and cp["accepted_count"] == 5
    doc = progress.read(r, tid, cid)
    assert doc["wave"]["current"] == 1 and doc["wave"]["total"] == 4 and doc["stop_reason"] == "target_reached"
    assert json.loads(r.get(waves._mkey(tid, cid)))["accepted_count"] == 5          # Redis mirror: counters only
    assert "example.in" not in r.get(waves._mkey(tid, cid))

def test_waves_expand_when_short_and_dedup_across_waves(db, monkeypatch):
    host, seen_rounds, provs = _uniq(), [], []
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        seen_rounds.append(rnd); provs.append(tuple(icp.get("_providers") or ()))
        if rnd < waves.BURSTS: sink.put(_sig(name, host))      # wave 1 finds one lead, then repeats it (duplicate)
        elif rnd == waves.BURSTS: sink.put(_sig(name, _uniq()))  # wave 2 finds a new one
        if isinstance(skip, set): skip.add(f"r{rnd}.example.in")
        sink.done = True; return [], None
    monkeypatch.setattr(ls, "run_connector", fake)
    tid, cid, tok = queued(db, {**ICP, "target_lead_count": 3}, reserve=3, connectors=("b2b_business_discovery",), allow=False, industry="other")
    r = FakeRedis()
    assert _run(db, tid, cid, tok, r) == "PARTIAL_SUCCESS"
    assert K.count(db, tid, "SELECT count(*) AS n FROM source_items WHERE status = 'ACCEPTED'") == 2
    cp = _cp(db, tid, cid)
    assert cp["stop_reason"] == "supply_exhausted" and cp["current_wave"] == 4
    assert waves.BURSTS in seen_rounds and ("news_rss", "osm") in provs                 # wave 2 and the secondary-provider wave ran
    assert progress.read(r, tid, cid)["drop_reasons"]["duplicate"] >= 1
    assert "r0.example.in" in cp["cursor_state"]["seen"]["b2b_business_discovery"]       # cursor kept for resume
    assert set(cp["provider_state"]) and all("accepted" in v for v in cp["provider_state"].values())

def test_requeued_run_resumes_from_its_wave(db, monkeypatch):
    rounds = []
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        rounds.append(rnd); sink.put(_sig(name, _uniq())); sink.done = True; return [], None
    monkeypatch.setattr(ls, "run_connector", fake)
    tid, cid, tok = queued(db, {**ICP, "target_lead_count": 2}, reserve=2, connectors=("b2b_business_discovery",), allow=False, industry="other")
    cp = waves.fresh(4); cp.update(current_wave=3, accepted_count=0); cp["cursor_state"].update(connector=0, burst=1)
    with db.app() as c, session.tenant_tx(c, tid, "SYSTEM") as t: waves.save(t, tid, cid, cp)
    assert _run(db, tid, cid, tok) == "SUCCEEDED"
    assert rounds[0] == waves.rnd(2, 1)                                                 # wave 3, burst 2: not from the start
    got = _cp(db, tid, cid)
    assert got["current_wave"] == 3 and got["stop_reason"] == "target_reached"

def test_budget_cap_is_the_stop_reason_when_time_runs_out(db, monkeypatch):
    monkeypatch.setattr(ls, "run_connector", lambda *a, **k: ([], None))
    monkeypatch.setattr(runner, "MAX_SEC", -1)
    tid, cid, tok = queued(db, {**ICP, "target_lead_count": 2}, reserve=2, connectors=("b2b_business_discovery",), allow=False, industry="other")
    _run(db, tid, cid, tok)
    assert _cp(db, tid, cid)["stop_reason"] == "budget_cap"

def test_migration_010_applies_twice_cleanly(db):
    applied, skipped = migrate.apply(db.migrator_dsn)
    assert applied == [] and "010" in skipped
    sql = pathlib.Path(next(p for v, _n, p in migrate.files() if v == "010")).read_text(encoding="utf-8")
    with psycopg.connect(db.migrator_dsn, autocommit=True) as c:
        c.execute(sql); c.execute(sql)

def test_checkpoints_are_tenant_scoped(db, monkeypatch):
    monkeypatch.setattr(ls, "run_connector", lambda name, budget=0, icp=None, sink=None, rnd=0, skip=(): (sink.put(_sig(name, _uniq())), setattr(sink, "done", True), ([], None))[2])
    tid, cid, tok = queued(db, {**ICP, "target_lead_count": 1}, reserve=1, connectors=("b2b_business_discovery",), allow=False, industry="other")
    _run(db, tid, cid, tok)
    other, _ = db.new_tenant("other")
    with db.app() as c, session.tenant_tx(c, other) as t:
        assert waves.load(t, cid) is None and t.execute("SELECT count(*) AS n FROM campaign_wave_checkpoints").fetchone()["n"] == 0

# ---------- API ----------
def test_create_hybrid_campaign_and_plan_preview(world):
    c, h = world["client"], world["A_admin"]
    p = c.post("/v1/campaigns/plan", json={"campaign_mode": "HYBRID", "target_lead_count": 100, "target_locations": ["Nagpur, India"],
                                            "target_keywords": ["plots"]}, headers=world["A_member"])
    assert p.status_code == 200 and p.json()["mode"] == "hybrid" and len(p.json()["waves"]) == 4 and p.json()["target"] == 100
    assert c.post("/v1/campaigns/plan", json={"target_lead_count": 30}, headers=h).status_code == 422     # only 25/50/100/200
    r = c.post("/v1/campaigns", json={"name": "Hybrid", "connectors": ["hiring"], "credits": 5, "campaign_mode": "HYBRID", "max_waves": 3}, headers=h)
    assert r.status_code == 201
    got = c.get(f"/v1/campaigns/{r.json()['id']}", headers=h).json()
    assert got["campaign_mode"] == "B2B" and got["icp"]["mode"] == "hybrid" and got["icp"]["max_waves"] == 3
    assert c.post("/v1/campaigns", json={"name": "x", "connectors": ["hiring"], "credits": 5, "max_waves": 5}, headers=h).status_code == 422
    c.post(f"/v1/campaigns/{r.json()['id']}/cancel", headers=h)

RUNNER_SECRET = "r" * 8 + uuid.uuid4().hex                       # test-only, generated per run

@pytest.fixture
def runner_env(world, db, monkeypatch):
    login = f"runner-{uuid.uuid4().hex[:6]}"
    user(db, world["A"], "TENANT_ADMIN", login=login)
    monkeypatch.setenv("SIGNAL_RUNNER_TOKEN", RUNNER_SECRET); monkeypatch.setenv("SIGNAL_RUNNER_TENANT_ID", world["A"])
    monkeypatch.setenv("SIGNAL_RUNNER_LOGIN", login)
    return world

def test_runner_token_exchange(runner_env):
    w, c = runner_env, runner_env["client"]
    assert c.post("/v1/auth/runner").status_code == 401
    assert c.post("/v1/auth/runner", headers={"X-Signal-Runner-Token": RUNNER_SECRET + "x"}).status_code == 401
    assert c.post("/v1/auth/runner", headers={"X-Signal-Runner-Token": RUNNER_SECRET[:-1]}).status_code == 401
    r = c.post("/v1/auth/runner", headers={"X-Signal-Runner-Token": RUNNER_SECRET})
    assert r.status_code == 200 and r.json()["tenant_id"] == w["A"] and r.json()["expires_in"] == 3600
    assert RUNNER_SECRET not in r.text
    hb = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert c.get("/v1/me", headers=hb).json()["tenant_id"] == w["A"]
    assert c.post("/v1/auth/refresh", headers=hb).status_code == 401                    # runner JWT is never stretched
    b_camp = c.post("/v1/campaigns", json={"name": "B only", "connectors": ["hiring"], "credits": 1}, headers=w["B_admin"]).json()["id"]
    assert c.get(f"/v1/campaigns/{b_camp}", headers=hb).status_code == 404               # tenant-scoped: other workspace invisible
    assert c.get("/v1/campaigns", headers={**hb, "X-Tenant-Id": w["B"]}).status_code == 200
    assert all(x["id"] != b_camp for x in c.get("/v1/campaigns", headers={**hb, "X-Tenant-Id": w["B"]}).json())
    c.post(f"/v1/campaigns/{b_camp}/cancel", headers=w["B_admin"])

def test_runner_token_fails_closed_when_not_configured(world, monkeypatch):
    c = world["client"]
    for k in ("SIGNAL_RUNNER_TOKEN", "SIGNAL_RUNNER_TENANT_ID", "SIGNAL_RUNNER_LOGIN"): monkeypatch.delenv(k, raising=False)
    assert c.post("/v1/auth/runner", headers={"X-Signal-Runner-Token": RUNNER_SECRET}).status_code == 401
    monkeypatch.setenv("SIGNAL_RUNNER_TOKEN", "short"); monkeypatch.setenv("SIGNAL_RUNNER_TENANT_ID", world["A"]); monkeypatch.setenv("SIGNAL_RUNNER_LOGIN", "x")
    assert c.post("/v1/auth/runner", headers={"X-Signal-Runner-Token": "short"}).status_code == 401

# ---------- CLI ----------
def test_cli_refuses_loose_env_file_and_repo_exports(tmp_path):
    env = tmp_path / "runner.env"
    env.write_text(f"SIGNAL_API_URL=https://api.example.in\nSIGNAL_RUNNER_TOKEN={RUNNER_SECRET}\n")
    os.chmod(env, 0o644)
    with pytest.raises(cli.RunnerError): cli.load_env(str(env))
    os.chmod(env, 0o600)
    assert cli.load_env(str(env))["SIGNAL_API_URL"] == "https://api.example.in"
    repo = tmp_path / "repo"; repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    assert cli.inside_git(str(repo / "leads.csv")) and not cli.inside_git(str(tmp_path / "out" / "leads.csv"))
    with pytest.raises(cli.RunnerError): cli.export({"SIGNAL_API_URL": "https://api.example.in"}, "x", str(repo / "leads.csv"), token="t")
    with pytest.raises(cli.RunnerError): cli.brief_body({"target_lead_count": 30})
    body = cli.brief_body({"mode": "hybrid", "target_lead_count": 100, "target_locations": ["Nagpur, India"]})
    assert body["campaign_mode"] == "HYBRID" and body["credits"] == 100 and len(body["connectors"]) == 2

def test_cli_run_polls_only_while_live_and_writes_private_csv(tmp_path, monkeypatch):
    states, calls = ["QUEUED", "RUNNING", "SUCCEEDED"], []
    def fake_call(base, method, path, token=None, body=None, headers=None, raw=False):
        calls.append((method, path.split("?")[0]))
        if path == "/v1/auth/runner": return {"access_token": "jwt"}
        if path == "/v1/campaigns": return {"id": "cid-1"}
        if path.startswith("/v1/runs/"):
            return {"state": states.pop(0), "wave": {"current": 2, "total": 4}, "funnel": {"leads_accepted": 3}, "stop_reason": "target_reached"}
        if path.startswith("/v1/exports/"): return b"h\nrow1\nrow2\n"
        raise AssertionError(path)
    monkeypatch.setattr(cli, "_call", fake_call)
    out = tmp_path / "leads.csv"
    d = cli.run({"SIGNAL_API_URL": "https://api.example.in", "SIGNAL_RUNNER_TOKEN": RUNNER_SECRET}, {"target_lead_count": 25}, str(out), sleep=lambda s: None)
    assert d["state"] == "SUCCEEDED" and sum(p.startswith("/v1/runs/") for _m, p in calls) == 3
    assert stat.S_IMODE(os.stat(out).st_mode) == 0o600 and out.read_text().count("row") == 2
