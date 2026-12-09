"""Worker leases (SIG-10): one live worker per campaign. A lease is taken only if free or expired, and only with the
campaign's current fencing token, so a worker that lost its lease can never write again."""
from signal_platform.db import session

def acquire(conn, tid, cid, worker_id, pool, fencing_token, ttl_sec=60):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        ok = c.execute("SELECT 1 FROM campaigns WHERE id = %s AND fencing_token = %s AND state IN ('QUEUED','RUNNING')",
                       (cid, fencing_token)).fetchone()
        if not ok: return False
        row = c.execute("""INSERT INTO worker_leases (tenant_id, campaign_id, worker_id, pool, fencing_token, lease_expires_at)
                           VALUES (%s, %s, %s, %s, %s, now() + make_interval(secs => %s))
                           ON CONFLICT (tenant_id, campaign_id) DO UPDATE SET worker_id = EXCLUDED.worker_id, pool = EXCLUDED.pool,
                             fencing_token = EXCLUDED.fencing_token, lease_expires_at = EXCLUDED.lease_expires_at, heartbeat_at = now()
                           WHERE worker_leases.lease_expires_at < now() OR worker_leases.worker_id = EXCLUDED.worker_id
                           RETURNING worker_id""", (tid, cid, worker_id, pool, fencing_token, ttl_sec)).fetchone()
        return row is not None and row["worker_id"] == worker_id

def heartbeat(conn, tid, cid, worker_id, fencing_token, ttl_sec=60):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        return c.execute("""UPDATE worker_leases SET lease_expires_at = now() + make_interval(secs => %s), heartbeat_at = now()
                            WHERE campaign_id = %s AND worker_id = %s AND fencing_token = %s""",
                         (ttl_sec, cid, worker_id, fencing_token)).rowcount == 1

def release(conn, tid, cid, worker_id):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        c.execute("DELETE FROM worker_leases WHERE campaign_id = %s AND worker_id = %s", (cid, worker_id))
