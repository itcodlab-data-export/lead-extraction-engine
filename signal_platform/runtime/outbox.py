"""Transactional outbox -> Redis Streams (SIG-12). At-least-once: rows stay PENDING until XADD succeeded, so a Redis
outage loses nothing. Consumers use a group; stuck messages are reclaimed with XAUTOCLAIM, poison messages go to a DLQ stream."""
import json
import redis as redislib
from signal_platform.db import session

STREAM, DLQ_STREAM, WAKE_KEY = "signal:events", "signal:events:dlq", "signal:wake"

class Publisher:
    def __init__(self, conn, r, batch=200):
        self.conn, self.r, self.batch, self.db_queries = conn, r, batch, 0

    def publish_once(self):
        """One pass. Returns number published. Redis errors -> rows marked RETRY (attempts+1), never lost."""
        self.db_queries += 1
        with session.platform_tx(self.conn) as c:
            rows = c.execute("SELECT id, tenant_id, topic, payload FROM outbox_fetch_pending(%s)", (self.batch,)).fetchall()
        if not rows: return 0
        ok, failed = [], []
        for i, row in enumerate(rows):
            try:
                self.r.xadd(STREAM, {"outbox_id": row["id"], "tenant_id": str(row["tenant_id"]), "topic": row["topic"],
                                     "payload": json.dumps(row["payload"])}, maxlen=100000, approximate=True)
                ok.append(row["id"])
            except redislib.RedisError:            # Redis is down: stop at once, retry the whole rest later
                failed = [x["id"] for x in rows[i:]]; break
        self.db_queries += 1
        with session.platform_tx(self.conn) as c:
            if ok: c.execute("SELECT outbox_mark(%s, 'PUBLISHED')", (ok,))
            if failed: c.execute("SELECT outbox_mark(%s, 'RETRY')", (failed,))
        return len(ok)

class Consumer:
    def __init__(self, r, group, name, handler, max_deliveries=5, min_idle_ms=30000):
        self.r, self.group, self.name, self.handler = r, group, name, handler
        self.max_deliveries, self.min_idle_ms = max_deliveries, min_idle_ms
        try:
            r.xgroup_create(STREAM, group, id="0", mkstream=True)
        except redislib.ResponseError as e:
            if "BUSYGROUP" not in str(e): raise

    def _handle(self, mid, fields):
        try:
            self.handler(fields); self.r.xack(STREAM, self.group, mid); return True
        except Exception:
            return False

    def poll(self, block_ms=1000, count=50):
        """Read new messages for this consumer. Failed ones stay pending for reclaim()."""
        done = 0
        for _, msgs in self.r.xreadgroup(self.group, self.name, {STREAM: ">"}, count=count, block=block_ms) or []:
            done += sum(self._handle(mid, f) for mid, f in msgs)
        return done

    def reclaim(self, count=50):
        """XAUTOCLAIM idle pending messages; retry them, or move to the DLQ after max_deliveries."""
        _, msgs, _ = self.r.xautoclaim(STREAM, self.group, self.name, self.min_idle_ms, "0-0", count=count)
        moved = retried = 0
        for mid, fields in msgs:
            info = self.r.xpending_range(STREAM, self.group, mid, mid, 1)
            if info and info[0]["times_delivered"] >= self.max_deliveries:
                self.r.xadd(DLQ_STREAM, {**fields, "orig_id": mid}); self.r.xack(STREAM, self.group, mid); moved += 1
            else:
                retried += self._handle(mid, fields)
        return retried, moved

def wake(r):
    """Called by the API after committing an outbox row: wakes the idle publisher without any DB polling."""
    try:
        r.lpush(WAKE_KEY, "1"); r.ltrim(WAKE_KEY, 0, 0)
    except redislib.RedisError:
        pass   # the 60-minute reconcile will still publish it
