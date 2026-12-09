"""M1 gate: all 15x15 transitions (allowed vs forbidden) in code AND DB trigger; stale fencing = 0 rows (SIG-22)."""
import itertools
import psycopg, pytest
from signal_platform.db import session, state_machine as sm
import sigkit as K

PAIRS = list(itertools.product(sm.STATES, sm.STATES))

def test_matrix_shape():
    assert len(sm.STATES) == 15 and set(sm.ALLOWED) == set(sm.STATES)
    assert not sm.can("FINALIZING", "CANCELLED")
    assert all(not sm.ALLOWED[t] for t in sm.TERMINAL)

def test_code_matrix_equals_db_table(db):
    with db.admin() as a:
        dbset = set(a.execute("SELECT from_state, to_state FROM campaign_state_transitions").fetchall())
    assert dbset == {(s, d) for s in sm.STATES for d in sm.ALLOWED[s]}

def test_db_trigger_enforces_every_pair(db):
    """For each of the 225 (src, dst) pairs, force src via superuser, then try dst as signal_app."""
    tid, ind = db.new_tenant()
    cid, _, _ = K.campaign(db, tid, ind, reserve=0, running=False)
    ok = bad = 0
    with db.admin() as a, db.app() as c:
        a.execute("ALTER TABLE campaigns DISABLE TRIGGER campaigns_transition")
        try:
            for src, dst in PAIRS:
                if src == dst: continue
                a.execute("UPDATE campaigns SET state = %s WHERE id = %s", (src, cid))
                try:
                    with session.tenant_tx(c, tid) as t:
                        a.execute("ALTER TABLE campaigns ENABLE TRIGGER campaigns_transition")
                        t.execute("UPDATE campaigns SET state = %s WHERE id = %s", (dst, cid)); ok += 1
                        assert sm.can(src, dst), (src, dst)
                except psycopg.errors.CheckViolation:
                    bad += 1; assert not sm.can(src, dst), (src, dst)
                finally:
                    a.execute("ALTER TABLE campaigns DISABLE TRIGGER campaigns_transition")
        finally:
            a.execute("ALTER TABLE campaigns ENABLE TRIGGER campaigns_transition")
    assert ok == sum(len(v) for v in sm.ALLOWED.values()) and ok + bad == 210

def test_finalizing_to_cancelled_forbidden_everywhere(db):
    tid, ind = db.new_tenant(credits_amount=5)
    cid, tok, _ = K.campaign(db, tid, ind, reserve=1)
    with db.app() as c, session.tenant_tx(c, tid) as t:
        tok = sm.transition(t, cid, tok, "RUNNING", "FINALIZING")
        with pytest.raises(sm.IllegalTransition): sm.transition(t, cid, tok, "FINALIZING", "CANCELLED")
    with db.app() as c, pytest.raises(psycopg.errors.CheckViolation):
        with session.tenant_tx(c, tid) as t: t.execute("UPDATE campaigns SET state = 'CANCELLED' WHERE id = %s", (cid,))

def test_stale_worker_requeue_bumps_fencing_and_old_token_writes_nothing(db):
    tid, ind = db.new_tenant(credits_amount=5)
    cid, tok, _ = K.campaign(db, tid, ind, reserve=1)
    with db.app() as c, session.tenant_tx(c, tid) as t:
        tok2 = sm.transition(t, cid, tok, "RUNNING", "STALE_WORKER")
        tok3 = sm.transition(t, cid, tok2, "STALE_WORKER", "QUEUED")
    assert tok3 == tok + 1
    with db.app() as c:
        for fn in (lambda t: sm.transition(t, cid, tok, "QUEUED", "RUNNING"), lambda t: sm.touch(t, cid, tok, ("QUEUED",))):
            with pytest.raises(sm.StaleFencing):
                with session.tenant_tx(c, tid) as t: fn(t)
        with session.tenant_tx(c, tid) as t:
            n = t.execute("UPDATE campaigns SET name = 'x' WHERE id = %s AND fencing_token = %s", (cid, tok)).rowcount
            assert n == 0
            assert sm.transition(t, cid, tok3, "QUEUED", "RUNNING") == tok3
