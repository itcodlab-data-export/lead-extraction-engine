"""Stale-run reaper: a RUNNING/PAUSE_REQUESTED/FINALIZING campaign that nobody is working on (no live lease, untouched for
STALE_MIN minutes) is marked FAILED and its unused reserved credits go back to the tenant. The watchdog only recovers EXPIRED
leases; a run whose worker crashed and released its lease (or a restart that dropped it) would otherwise hold credits forever.
No migration needed: tenants are listed as SUPER_ADMIN (RLS allows it), then each tenant is swept in its own SYSTEM transaction."""
import os
from signal_platform.db import session, state_machine as sm, credits, journal

STALE_MIN = int(os.environ.get("SIGNAL_STALE_MIN", "15"))
REASON = "Stale run reaped after worker restart"

def fail_campaign(c, tid, cid, reason=REASON):
    """Inside a tenant transaction. FAILED + release the active hold. Returns credits returned, or None if not failable."""
    row = c.execute("SELECT state, fencing_token FROM campaigns WHERE id = %s FOR UPDATE", (cid,)).fetchone()
    if not row or not sm.can(row["state"], "FAILED"): return None
    sm.transition(c, cid, row["fencing_token"], row["state"], "FAILED")
    back = 0
    for h in c.execute("SELECT id FROM credit_holds WHERE campaign_id = %s AND status = 'ACTIVE'", (cid,)).fetchall():
        back += credits.release_unused_hold(c, tid, h["id"], settled=False)
    journal.emit_event(c, tid, "campaign.finished", {"state": "FAILED", "reason": reason, "credits_returned": back}, cid)
    return back

def sweep(conn, stale_min=None):
    """Returns [(tenant_id, campaign_id, credits_returned)] for every stale run reaped. Never raises."""
    mins, out = STALE_MIN if stale_min is None else stale_min, []
    with session.platform_tx(conn) as c:
        c.execute("SET LOCAL app.actor_role = 'SUPER_ADMIN'")
        tids = [str(r["id"]) for r in c.execute("SELECT id FROM tenants").fetchall()]
    for tid in tids:
        try:
            with session.tenant_tx(conn, tid, "SYSTEM") as c:
                rows = c.execute("""SELECT c.id FROM campaigns c WHERE c.state IN ('RUNNING','PAUSE_REQUESTED','FINALIZING')
                                    AND c.updated_at < now() - make_interval(mins => %s)
                                    AND NOT EXISTS (SELECT 1 FROM worker_leases l WHERE l.campaign_id = c.id AND l.lease_expires_at > now())""",
                                 (mins,)).fetchall()
                for r in rows:
                    back = fail_campaign(c, tid, str(r["id"]))
                    if back is not None: out.append((tid, str(r["id"]), back))
        except Exception:
            continue                                   # one tenant failing never stops the sweep
    return out
