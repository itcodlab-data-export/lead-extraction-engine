"""M2 gate: fair queue, stagger, killed-worker lease takeover, outbox + Redis outage, XAUTOCLAIM/DLQ, idle-zero-poll, pools."""
import json, time, uuid
import pytest, redis
from signal_platform.db import session, settle, journal, state_machine as sm
from signal_platform.runtime import fair_queue, scheduler, leases, watchdog, outbox, idle_poll, workers
from apikit import REDIS_URL
import sigkit as K

@pytest.fixture
def r():
    c = redis.Redis.from_url(REDIS_URL, decode_responses=True); c.flushdb(); yield c; c.flushdb()

def test_fair_queue_no_starvation_and_weights():
    q = fair_queue.FairQueue()
    for i in range(100): q.push("big", i)
    for i in range(3): q.push("small", i)
    first = [q.pop()[0] for _ in range(6)]
    assert first.count("small") == 3
    q2 = fair_queue.FairQueue()
    for i in range(60): q2.push("gold", i, weight=2); q2.push("free", i, weight=1)
    got = [q2.pop()[0] for _ in range(30)]
    assert got.count("gold") == 20 and got.count("free") == 10

def test_stagger_window():
    vals = {scheduler.stagger_seconds(uuid.uuid4()) for _ in range(200)}
    assert min(vals) >= 180 and max(vals) <= 300 and len(vals) > 20

def test_killed_worker_lease_takeover(db):
    tid, ind = db.new_tenant(credits_amount=20)
    cid, tok, hold = K.campaign(db, tid, ind, reserve=5)
    with db.app() as c:
        assert leases.acquire(c, tid, cid, "w1", "FAST", tok) is True
        assert leases.acquire(c, tid, cid, "w2", "FAST", tok) is False                  # live lease held by w1
    with db.admin() as a: a.execute("UPDATE worker_leases SET lease_expires_at = now() - interval '1 second'")   # w1 "killed"
    with db.app() as c:
        swept = watchdog.sweep(c)
        assert [(x[1], x[2]) for x in swept] == [(str(cid), tok + 1)]
        assert leases.heartbeat(c, tid, cid, "w1", tok) is False
        with pytest.raises(sm.StaleFencing):                                            # zombie write refused
            settle.settle_accepted_item_atomic(c, tid, cid, tok, hold, "hiring", "z1", "c", K.cand())
        assert leases.acquire(c, tid, cid, "w2", "FAST", tok + 1) is True
        with session.tenant_tx(c, tid) as t: sm.transition(t, cid, tok + 1, "QUEUED", "RUNNING")
        assert settle.settle_accepted_item_atomic(c, tid, cid, tok + 1, hold, "hiring", "z2", "c", K.cand())["status"] == "ACCEPTED"
    assert K.count(db, tid, "SELECT count(*) AS n FROM campaign_events WHERE event_type = 'campaign.requeued'") == 1

def _outbox_rows(db, tid, n):
    with db.app() as c, session.tenant_tx(c, tid) as t:
        return [journal.enqueue(t, tid, "lead.delivered", {"contact_id": str(uuid.uuid4()), "i": i}) for i in range(n)]

def test_redis_outage_then_recovery_loses_nothing(db, r):
    tid, _ = db.new_tenant()
    ids = _outbox_rows(db, tid, 3)
    dead = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2)
    with db.app() as c:
        t0 = time.monotonic()
        assert outbox.Publisher(c, dead).publish_once() == 0
        assert time.monotonic() - t0 < 10                   # one failed attempt, not one per pending row
        assert K.admin_count(db, "SELECT count(*) FROM event_outbox WHERE id = ANY(%s) AND status = 'PENDING' AND attempts = 1", ids) == 3
        assert outbox.Publisher(c, r).publish_once() >= 3
    assert K.admin_count(db, "SELECT count(*) FROM event_outbox WHERE id = ANY(%s) AND status = 'PUBLISHED'", ids) == 3
    got = [json.loads(f["payload"])["i"] for _, f in r.xrange(outbox.STREAM) if f["tenant_id"] == tid]
    assert sorted(got) == [0, 1, 2]

def test_consumer_xautoclaim_retry_then_dlq(r):
    r.xadd(outbox.STREAM, {"outbox_id": 1, "topic": "x", "payload": "{}", "tenant_id": "t"})
    calls = []
    def bad(fields): calls.append(1); raise RuntimeError("handler down")
    cons = outbox.Consumer(r, "g1", "c1", bad, max_deliveries=3, min_idle_ms=0)
    assert cons.poll(block_ms=100) == 0
    assert cons.reclaim() == (0, 0)                         # 2nd delivery, still failing
    assert cons.reclaim() == (0, 1)                         # 3rd delivery count reached -> DLQ
    assert r.xlen(outbox.DLQ_STREAM) == 1 and r.xpending(outbox.STREAM, "g1")["pending"] == 0
    ok = outbox.Consumer(r, "g2", "c2", lambda f: None)
    assert ok.poll(block_ms=100) == 1

class CountingConn:
    """Wraps a psycopg connection and counts every SQL statement sent to Postgres."""
    def __init__(self, c): self.c, self.n = c, 0
    def execute(self, *a, **k): self.n += 1; return self.c.execute(*a, **k)
    def transaction(self): return self.c.transaction()

def test_idle_zero_poll_then_wake_then_reconcile(db, r):
    tid, _ = db.new_tenant()
    with db.app() as raw:
        cc = CountingConn(raw)
        now = [0.0]
        poller = idle_poll.IdlePoller(outbox.Publisher(cc, r), r, reconcile_sec=3600, clock=lambda: now[0])
        for _ in range(3): assert poller.step(max_block_sec=1) == "idle"
        assert cc.n == 0                                    # zero database queries while idle
        _outbox_rows(db, tid, 2); outbox.wake(r)
        assert poller.step(max_block_sec=1) == "woken" and cc.n > 0
        before = cc.n
        assert poller.step(max_block_sec=1) == "idle" and cc.n == before
        now[0] = 3601
        assert poller.step(max_block_sec=1) == "reconcile" and cc.n > before

def test_heavy_pool_recycles_browser_every_25_pages():
    made = []
    class Browser:
        def __init__(self): made.append(self)
        def close(self): pass
    p = workers.Pool("HEAVY", 2, recycle_every=25, factory=Browser)
    futs = [p.submit(lambda b, i: id(b), i) for i in range(60)]
    [f.result() for f in futs]; p.shutdown()
    assert len(made) == 3 and p.recycled == 2
