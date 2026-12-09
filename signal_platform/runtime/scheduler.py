"""Staggered scheduler (SIG-06): each campaign gets a stable 3-5 minute offset so runs never stampede at :00,
and refills the fair queue from the DB only when due (no busy polling)."""
import hashlib

MIN_SEC, MAX_SEC = 180, 300

def stagger_seconds(campaign_id):
    h = int(hashlib.sha256(str(campaign_id).encode()).hexdigest()[:8], 16)
    return MIN_SEC + h % (MAX_SEC - MIN_SEC + 1)

def next_run_at(last_run_epoch, campaign_id):
    return last_run_epoch + stagger_seconds(campaign_id)

def refill(conn, queue, weights=None, limit=200):
    """Platform transaction: load QUEUED campaigns into the fair queue. Returns how many were pushed."""
    from signal_platform.db import session
    with session.platform_tx(conn) as c:
        rows = c.execute("SELECT tenant_id, campaign_id, fencing_token FROM list_queued_campaigns(%s)", (limit,)).fetchall()
    for r in rows:
        t = str(r["tenant_id"])
        queue.push(t, {"campaign_id": str(r["campaign_id"]), "fencing_token": r["fencing_token"]}, (weights or {}).get(t, 1))
    return len(rows)
