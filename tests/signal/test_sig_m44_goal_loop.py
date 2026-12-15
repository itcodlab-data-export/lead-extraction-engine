"""M44 gate (Hardcore Slice 2, migration 013): continuous goal loop on real PostgreSQL 16. A goal-loop campaign never ends short: a cycle
below target_leads parks it (PAUSED, credit hold kept) as RUNNING (next wave in 3-5 min), WAITING_QUOTA_AUTO_RESUME (next free quota
reset) or, after three empty cycles in a row, EXHAUSTED_NEEDS_BROADER_SCOPE; the worker sweep requeues only due campaigns; it reaches
COMPLETED_GOAL_MET only when net-new verified leads >= target_leads. Pause / Resume / Run Next Wave Now go through the API. Fetch and
enrich are stubbed with synthetic example.com data inside the throwaway test database only."""
import datetime as dt, json, pathlib, uuid

import psycopg
import pytest
import sigkit as K
from apikit import bearer, enable, make_client, user

from signal_platform.adapters import legacy_sources as ls
from signal_platform.db import migrate, session
from signal_platform.db import state_machine as sm
from signal_platform.runtime import goal_loop, runner, waves
from signal_platform.security import source_registry as reg

ICP = {"target_keywords": ["play-zone equipment"], "target_buyer_segments": ["Preschools"], "required_contact_fields": ["email"]}
UTC = dt.timezone.utc
REAL_QUOTA = goal_loop.quota_blocked


def sig(n, company):
    return {"source_platform": "t", "source_url": f"https://example.com/g{n}", "company": company, "signal": f"{company} hiring",
            "evidence": f"e{n}", "country": "US", "domain_hint": f"goal-{n}.example.com", "people": []}


def good(tag, k):
    return [sig(f"{tag}{i}", f"Play Zone Equipment {tag}{i}") for i in range(k)]


def junk(tag, k):
    return [sig(f"{tag}{i}", f"Acme Software {tag}{i}") for i in range(k)]


@pytest.fixture(autouse=True)
def no_quota(monkeypatch):
    monkeypatch.setattr(goal_loop, "quota_blocked", lambda mode, pool=None: False)


def stub(monkeypatch, signals):
    monkeypatch.setattr(ls, "run_connector", lambda name, budget=0: (signals, None))
    monkeypatch.setattr(ls, "enrich", lambda item: [K.cand(uuid.uuid4().hex[:10])])


def queued(db, reserve=5, loop=True, target=10, mode="B2B"):
    tid, ind = db.new_tenant("toy_manufacturing", credits_amount=50)
    cid, tok, hold = K.campaign(db, tid, ind, reserve=reserve, running=False, recipe=json.dumps({"connectors": ["hiring"]}),
                                icp=json.dumps(ICP), goal_loop=loop, target_leads=target, campaign_mode=mode)
    with db.app() as c, session.tenant_tx(c, tid) as t:
        tok = sm.transition(t, cid, tok, "RESERVED", "QUEUED")
        reg.set_permission(t, tid, "hiring", True)
    return tid, str(cid)


def row(db, tid, cid):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        return t.execute("""SELECT state, fencing_token, lifecycle_state, next_resume_at, waves_completed, idle_waves FROM campaigns
                            WHERE id = %s""", (cid,)).fetchone()


def run(db, tid, cid):
    r = row(db, tid, cid)
    assert r["state"] == "QUEUED"
    with db.app() as c: return runner.run_campaign(c, tid, cid, r["fencing_token"])


def due_now(db, tid, cid):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        t.execute("UPDATE campaigns SET next_resume_at = now() - interval '1 minute' WHERE id = %s", (cid,))


def sweep(db):
    with db.app() as c: return goal_loop.resume_due(c)


def hold_status(db, tid, cid):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        return t.execute("SELECT status FROM credit_holds WHERE campaign_id = %s ORDER BY hold_version DESC LIMIT 1", (cid,)).fetchone()["status"]


def test_migration_013_applies_twice_and_due_list_is_ids_only(db):
    applied, skipped = migrate.apply(db.migrator_dsn)
    assert applied == [] and "013" in skipped
    sql = pathlib.Path(next(p for v, _n, p in migrate.files() if v == "013")).read_text(encoding="utf-8")
    with psycopg.connect(db.migrator_dsn, autocommit=True) as c:
        c.execute(sql); c.execute(sql)
        owner, definer = c.execute("""SELECT pg_get_userbyid(proowner), prosecdef FROM pg_proc WHERE proname = 'list_due_goal_campaigns'""").fetchone()
    assert (owner, definer) == ("signal_lock_mgr", True)
    with db.app() as c, session.platform_tx(c) as t:
        cols = [d.name for d in t.execute("SELECT * FROM list_due_goal_campaigns(5)").description]
    assert cols == ["tenant_id", "campaign_id", "fencing_token"]


def test_cycle_below_goal_parks_keeps_hold_then_auto_resumes_and_completes(db, monkeypatch):
    tid, cid = queued(db, reserve=5)
    stub(monkeypatch, good("a", 2))
    assert run(db, tid, cid) == "PAUSED"
    r = row(db, tid, cid)
    assert (r["state"], r["lifecycle_state"], r["waves_completed"], r["idle_waves"]) == ("PAUSED", "RUNNING", 1, 0)
    wait = (r["next_resume_at"] - dt.datetime.now(UTC)).total_seconds()
    assert 120 < wait <= 300 and hold_status(db, tid, cid) == "ACTIVE"
    assert K.balance(db, tid)["reserved_credits"] == 3                       # 2 used, 3 still reserved for the next cycle
    assert sweep(db) == 0 and row(db, tid, cid)["state"] == "PAUSED"           # not due yet: the sweep leaves it alone
    due_now(db, tid, cid)
    assert sweep(db) == 1 and row(db, tid, cid)["state"] == "QUEUED"
    stub(monkeypatch, good("b", 6))
    assert run(db, tid, cid) == "SUCCEEDED"
    r = row(db, tid, cid)
    assert (r["lifecycle_state"], r["waves_completed"], r["next_resume_at"]) == ("COMPLETED_GOAL_MET", 2, None)
    assert K.count(db, tid, "SELECT count(*) AS n FROM source_items WHERE status = 'ACCEPTED'") == 5
    assert hold_status(db, tid, cid) != "ACTIVE" and K.balance(db, tid)["reserved_credits"] == 0


def test_three_empty_cycles_mark_exhausted_and_run_next_wave_restarts(db, monkeypatch):
    tid, cid = queued(db, reserve=5)
    stub(monkeypatch, junk("j", 3))
    for n in (1, 2):
        assert run(db, tid, cid) == "PAUSED"
        assert (row(db, tid, cid)["lifecycle_state"], row(db, tid, cid)["idle_waves"]) == ("RUNNING", n)
        due_now(db, tid, cid); assert sweep(db) == 1
    assert run(db, tid, cid) == "PAUSED"
    r = row(db, tid, cid)
    assert (r["lifecycle_state"], r["idle_waves"], r["next_resume_at"]) == ("EXHAUSTED_NEEDS_BROADER_SCOPE", 3, None)
    with db.app() as c, session.tenant_tx(c, tid) as t:
        t.execute("UPDATE campaigns SET next_resume_at = now() - interval '1 hour' WHERE id = %s", (cid,))
    assert sweep(db) == 0                                                     # exhausted is never auto-resumed
    client, _r = make_client(db)
    h = bearer(user(db, tid, "TENANT_ADMIN"), tid, "TENANT_ADMIN")
    got = client.post(f"/v1/campaigns/{cid}/run-next-wave", headers=h)
    assert got.status_code == 200 and got.json() == {"id": cid, "state": "QUEUED", "lifecycle_state": "RUNNING"}
    r = row(db, tid, cid)
    assert (r["state"], r["lifecycle_state"], r["idle_waves"]) == ("QUEUED", "RUNNING", 0)
    assert client.post(f"/v1/campaigns/{cid}/run-next-wave", headers=h).json()["state"] == "QUEUED"   # already queued: no change


def test_quota_wait_resumes_at_next_reset_and_never_counts_as_idle(db, monkeypatch):
    tid, cid = queued(db, reserve=5, mode="B2C")
    monkeypatch.setattr(goal_loop, "quota_blocked", lambda mode, pool=None: mode == "B2C")
    stub(monkeypatch, [])
    before = dt.datetime.now(UTC)
    assert run(db, tid, cid) == "PAUSED"
    r = row(db, tid, cid)
    assert (r["lifecycle_state"], r["idle_waves"]) == ("WAITING_QUOTA_AUTO_RESUME", 0)
    at = r["next_resume_at"].astimezone(UTC)
    assert (at.hour, at.minute) == goal_loop.QUOTA_RESET_UTC and dt.timedelta(0) < at - before <= dt.timedelta(days=1)
    due_now(db, tid, cid)
    assert sweep(db) == 1 and row(db, tid, cid)["lifecycle_state"] == "RUNNING"


def test_person_pause_stops_auto_resume_and_resume_requeues(db, monkeypatch):
    tid, cid = queued(db, reserve=5)
    stub(monkeypatch, good("p", 1))
    assert run(db, tid, cid) == "PAUSED"
    client, _r = make_client(db)
    h = bearer(user(db, tid, "TENANT_ADMIN"), tid, "TENANT_ADMIN")
    assert client.post(f"/v1/campaigns/{cid}/pause", headers=h).json() == {"id": cid, "state": "PAUSED", "lifecycle_state": "PAUSED"}
    with db.app() as c, session.tenant_tx(c, tid) as t:
        t.execute("UPDATE campaigns SET next_resume_at = now() - interval '1 minute' WHERE id = %s", (cid,))
    assert sweep(db) == 0 and row(db, tid, cid)["state"] == "PAUSED"         # a person's pause is never auto-resumed
    got = client.post(f"/v1/campaigns/{cid}/resume", headers=h)
    assert got.json() == {"id": cid, "state": "QUEUED", "lifecycle_state": "RUNNING"}
    r = row(db, tid, cid)
    assert (r["state"], r["lifecycle_state"], r["next_resume_at"]) == ("QUEUED", "RUNNING", None)


def test_pause_requested_during_last_burst_wins_over_the_park(db, monkeypatch):
    tid, cid = queued(db, reserve=5)
    stub(monkeypatch, good("q", 1))
    real = goal_loop.park
    def paused_meanwhile(conn, tid_, cid_, tok, *a):
        with db.app() as c, session.tenant_tx(c, tid_) as t: sm.transition(t, cid_, tok, "RUNNING", "PAUSE_REQUESTED")
        return real(conn, tid_, cid_, tok, *a)
    monkeypatch.setattr(goal_loop, "park", paused_meanwhile)
    assert run(db, tid, cid) == "PAUSED"
    r = row(db, tid, cid)
    assert (r["state"], r["lifecycle_state"], r["next_resume_at"]) == ("PAUSED", "PAUSED", None)


def test_api_goal_flag_goal_view_and_next_wave_guards(db):
    tid, _ind = db.new_tenant("other", credits_amount=200)
    enable(db, tid, "hiring")
    client, _r = make_client(db)
    h = bearer(user(db, tid, "TENANT_ADMIN"), tid, "TENANT_ADMIN")
    m = bearer(user(db, tid, "MEMBER"), tid, "MEMBER")
    base = {"name": "g", "connectors": ["hiring"], "credits": 5}
    looped = client.post("/v1/campaigns", json={**base, "target_leads": 100}, headers=h).json()["id"]
    plain = client.post("/v1/campaigns", json=base, headers=h).json()["id"]
    off = client.post("/v1/campaigns", json={**base, "target_leads": 100, "goal_loop": False}, headers=h).json()["id"]
    g = client.get(f"/v1/campaigns/{looped}", headers=m).json()
    assert g["goal_loop"] is True and g["goal"]["target_leads"] == 100 and g["goal"]["net_new_verified_leads"] == 0
    assert g["goal"]["remaining"] == 100 and g["goal"]["lifecycle_state"] == "RUNNING"
    assert client.get(f"/v1/campaigns/{plain}", headers=m).json()["goal_loop"] is False
    assert client.get(f"/v1/campaigns/{off}", headers=m).json()["goal_loop"] is False
    assert all("goal" in k for k in client.get("/v1/campaigns", headers=m).json())
    assert client.post(f"/v1/campaigns/{looped}/run-next-wave", headers=m).status_code == 403
    with db.app() as c, session.tenant_tx(c, tid) as t:
        tok = t.execute("SELECT fencing_token FROM campaigns WHERE id = %s", (looped,)).fetchone()["fencing_token"]
        sm.transition(t, looped, tok, "QUEUED", "RUNNING")
    assert client.post(f"/v1/campaigns/{looped}/run-next-wave", headers=h).status_code == 409


def test_plain_campaign_lifecycle_follows_its_end(db, monkeypatch):
    tid, cid = queued(db, reserve=5, loop=False)
    stub(monkeypatch, good("c", 2))
    assert run(db, tid, cid) == "PARTIAL_SUCCESS"
    assert row(db, tid, cid)["lifecycle_state"] == "EXHAUSTED_NEEDS_BROADER_SCOPE"
    tid, cid = queued(db, reserve=2, loop=False)
    stub(monkeypatch, good("d", 3))
    assert run(db, tid, cid) == "SUCCEEDED" and row(db, tid, cid)["lifecycle_state"] == "COMPLETED_GOAL_MET"


def test_decide_rules_and_quota_reset_clock():
    now = dt.datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
    assert goal_loop.next_quota_reset(now) == dt.datetime(2026, 12, 16, 8, 5, tzinfo=UTC)
    assert goal_loop.next_quota_reset(now.replace(hour=7)) == dt.datetime(2026, 12, 15, 8, 5, tzinfo=UTC)
    life, at, idle = goal_loop.decide(4, "supply_exhausted", 2, False, "c1", now)
    assert (life, idle) == ("RUNNING", 0) and 180 <= (at - now).total_seconds() <= 300
    assert goal_loop.decide(0, "supply_exhausted", 2, False, "c1", now)[::2] == ("EXHAUSTED_NEEDS_BROADER_SCOPE", 3)
    assert goal_loop.decide(0, "budget_cap", 0, True, "c1", now) == ("WAITING_QUOTA_AUTO_RESUME", goal_loop.next_quota_reset(now), 0)
    assert goal_loop.decide(3, "budget_cap", 1, True, "c1", now)[0] == "RUNNING"      # found leads: quota is not the blocker


def test_quota_blocked_reads_key_counts_only():
    class P:
        def __init__(self, conf, avail): self.c, self.a = conf, avail
        def configured(self): return self.c
        def available(self): return self.a
    pools = {"youtube": P(True, False), "tavily": P(False, False)}
    assert REAL_QUOTA("B2C", pools.get) is True
    assert REAL_QUOTA("B2B", pools.get) is False                 # no key configured: free feeds have no quota to wait for
    pools["youtube"] = P(True, True)
    assert REAL_QUOTA("B2C", pools.get) is False


def test_next_cycle_moves_query_window_and_keeps_seen_sites():
    first = waves.fresh(4, "camp-1")
    waves.remember(first, "b2b_business_discovery", {"a.example.com"})
    waves.set_pending(first, "b2b_business_discovery", [{"root": "b.example.com", "city": "Pune", "link": "https://b.example.com"}])
    nxt = waves.fresh(4, "camp-1", 1, first)
    assert nxt["cursor_state"]["offset"] == first["cursor_state"]["offset"] + waves.CYCLE_SPAN
    assert waves.seen_for(nxt, "b2b_business_discovery") == {"a.example.com"}
    assert waves.pending_for(nxt, "b2b_business_discovery")[0]["root"] == "b.example.com"
    assert waves.fresh(4, "camp-1", 0, first)["cursor_state"]["seen"] == {}       # a brand-new run (cycle 0) starts clean


def test_osm_handoff_runs_a_goal_loop_campaign_for_a_company_and_logs_numbers_only():
    import io, re
    from contextlib import redirect_stdout
    from tools.signal import osm_seed
    calls, co = [], "22222222-2222-2222-2222-222222222222"
    def fake(method, path, token=None, body=None, headers=None):
        calls.append((method, path, body))
        if path == "/v1/auth/runner": return 200, {"access_token": "jwt"}
        if path == "/v1/campaigns": return 201, {"id": "11111111-1111-1111-1111-111111111111", "state": "QUEUED"}
        if path.endswith("/progress"): return 200, {"state": "PAUSED", "progress_pct": 40, "funnel": {"leads_accepted": 7}}
        return 200, {"goal": {"net_new_verified_leads": 7, "target_leads": 100, "lifecycle_state": "RUNNING"}}
    rows = [{"url": "https://ace-arch.example.com", "city": "Pune", "phone": "", "category": "architect"}]
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert osm_seed.handoff(rows, "r" * 40, call=fake, sleep=lambda s: None, company=co.upper()) == 0
    body = calls[1][2]
    assert body["target_leads"] == 100 and body["client_company_id"] == co
    assert sum(1 for c in calls if c[1].endswith("/progress")) == 1        # a parked cycle ends the wait; the worker resumes it
    out = buf.getvalue()
    assert "net_new=7" in out and "target=100" in out and "lifecycle=1" in out and "company_set=1" in out
    assert "example.com" not in out and "2222" not in out and "1111" not in out
    assert all(re.fullmatch(r"(?:[a-z_]+=\d+ ?)+", l) for l in out.strip().splitlines())
    calls.clear()
    with redirect_stdout(io.StringIO()):
        osm_seed.handoff(rows, "r" * 40, call=fake, sleep=lambda s: None, company="not-a-uuid'; drop")
    assert "client_company_id" not in calls[1][2]
