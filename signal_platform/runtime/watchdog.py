"""Worker watchdog (SIG-10): expired lease -> RUNNING/PAUSE_REQUESTED -> STALE_WORKER -> QUEUED (fencing_token + 1).
The dead worker's old token is now stale, so its late writes update 0 rows."""
from signal_platform.db import session, state_machine as sm, journal

def sweep(conn, limit=100):
    """Returns [(tenant_id, campaign_id, new_token)] requeued. Each campaign is its own transaction."""
    with session.platform_tx(conn) as c:
        rows = c.execute("SELECT tenant_id, campaign_id, fencing_token, state FROM list_expired_leases(%s)", (limit,)).fetchall()
    out = []
    for r in rows:
        tid, cid = str(r["tenant_id"]), str(r["campaign_id"])
        try:
            with session.tenant_tx(conn, tid, "SYSTEM") as c:
                tok = sm.transition(c, cid, r["fencing_token"], r["state"], "STALE_WORKER")
                tok = sm.transition(c, cid, tok, "STALE_WORKER", "QUEUED")
                c.execute("DELETE FROM worker_leases WHERE campaign_id = %s", (cid,))
                journal.emit_event(c, tid, "campaign.requeued", {"reason": "lease_expired", "fencing_token": tok}, cid)
            out.append((tid, cid, tok))
        except sm.StaleFencing:
            continue                                  # someone else already handled it
    return out
