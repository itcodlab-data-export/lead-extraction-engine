"""M6 gate: campaign runner (QUEUED -> RUNNING -> FINALIZING -> terminal) on real PostgreSQL 16. Legacy fetch/enrich are
stubbed with synthetic example.com data inside the throwaway test database only (never production)."""
import json

import sigkit as K

from signal_platform.adapters import legacy_sources as ls
from signal_platform.db import session
from signal_platform.db import state_machine as sm
from signal_platform.runtime import embed, icp, runner
from signal_platform.security import source_registry as reg

ICP = {"target_keywords": ["play-zone equipment"], "target_buyer_segments": ["Preschools/Daycares/Malls/Toy Wholesalers"],
       "target_lead_count": 2, "required_contact_fields": ["email"]}

def sig(n, company):
    return {"source_platform": "t", "source_url": f"https://example.com/{n}", "company": company, "signal": f"{company} hiring",
            "evidence": f"e{n}", "country": "US", "domain_hint": f"acme-{n}.example.com", "people": []}

def queued(db, icp_cfg, reserve=5, connectors=("hiring",), allow=True):
    tid, ind = db.new_tenant("toy_manufacturing", credits_amount=50)
    cid, tok, _hold = K.campaign(db, tid, ind, reserve=reserve, running=False, recipe=json.dumps({"connectors": list(connectors)}),
                                icp=json.dumps(icp_cfg))
    with db.app() as c, session.tenant_tx(c, tid) as t:
        tok = sm.transition(t, cid, tok, "RESERVED", "QUEUED")
        for n in connectors:
            if allow: reg.set_permission(t, tid, n, True)
    return tid, cid, tok

def state(db, tid, cid):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        return t.execute("SELECT state FROM campaigns WHERE id = %s", (cid,)).fetchone()["state"]

def stub(monkeypatch, signals, cands):
    monkeypatch.setattr(ls, "run_connector", lambda name, budget=0: (signals, None))
    monkeypatch.setattr(ls, "enrich", lambda item: [K.cand(item["source_item_id"][:8])] if cands(item) else [])

def test_icp_phrases_and_matcher():
    m = icp.build(ICP)
    assert m("Sunshine Play-Zone Equipment Pvt") and m("Little Stars Preschools") and m("Acme Toy Wholesaler")
    assert not m("Acme software developers") and icp.build({})("anything")

def test_partial_success_filters_and_releases_hold(db, monkeypatch):
    tid, cid, tok = queued(db, {**ICP, "target_lead_count": 5})
    stub(monkeypatch, [sig(1, "Sunshine Play Zone Equipment"), sig(2, "Acme Software"), sig(3, "Kids Play Zone Equipment")],
         lambda item: "Sunshine" in item["company_name"])
    with db.app() as c: assert runner.run_campaign(c, tid, str(cid), tok) == "PARTIAL_SUCCESS"
    assert K.count(db, tid, "SELECT count(*) AS n FROM source_items WHERE status = 'ACCEPTED'") == 1
    assert K.count(db, tid, "SELECT count(*) AS n FROM source_items WHERE reason_code = 'ICP_MISMATCH'") == 1
    assert K.count(db, tid, "SELECT count(*) AS n FROM source_items WHERE reason_code = 'NO_CONTACT'") == 1
    b = K.balance(db, tid); assert (b["balance"], b["reserved_credits"]) == (49, 0)
    assert K.count(db, tid, "SELECT count(*) AS n FROM connector_runs WHERE status = 'DONE'") == 1
    assert state(db, tid, cid) == "PARTIAL_SUCCESS"

def test_target_reached_succeeds_and_stops_early(db, monkeypatch):
    tid, cid, tok = queued(db, ICP)
    stub(monkeypatch, [sig(i, f"Play Zone Equipment {i}") for i in range(1, 6)], lambda item: True)
    with db.app() as c: assert runner.run_campaign(c, tid, str(cid), tok) == "SUCCEEDED"
    assert K.count(db, tid, "SELECT count(*) AS n FROM campaign_deliveries") == 2
    assert K.balance(db, tid)["reserved_credits"] == 0

def test_unpermitted_connector_fails_without_credits_spent(db, monkeypatch):
    tid, cid, tok = queued(db, ICP, allow=False)
    stub(monkeypatch, [sig(1, "Play Zone Equipment")], lambda item: True)
    with db.app() as c: assert runner.run_campaign(c, tid, str(cid), tok) == "FAILED"
    b = K.balance(db, tid); assert (b["balance"], b["reserved_credits"]) == (50, 0)

def test_stale_token_is_not_ours_and_worker_is_off_under_tests(db):
    tid, cid, tok = queued(db, ICP)
    with db.app() as c: assert runner.run_campaign(c, tid, str(cid), tok + 7) is None
    assert state(db, tid, cid) == "QUEUED" and embed.enabled() is False

def test_tick_runs_queued_campaign_and_publishes_outbox_to_redis(db, monkeypatch):
    import redis as redislib

    from signal_platform.runtime import fair_queue, outbox
    r = redislib.Redis.from_url("redis://localhost:6379/0", decode_responses=True)
    r.delete(outbox.STREAM)
    tid, cid, tok = queued(db, ICP)
    stub(monkeypatch, [sig(100 + i, f"Play Zone Equipment tick {i}") for i in range(1, 4)], lambda item: True)
    with db.app() as c:
        monkeypatch.setattr("signal_platform.runtime.scheduler.refill", lambda conn, q, **k: q.push(tid, {"campaign_id": str(cid), "fencing_token": tok}))
        assert embed.tick(c, r, fair_queue.FairQueue(), "w-test") == "SUCCEEDED"
    mine = [f for _, f in r.xrange(outbox.STREAM) if f["tenant_id"] == str(tid) and f["topic"] == "lead.delivered"]
    assert len(mine) == 2                                  # one per accepted lead, published through Redis
