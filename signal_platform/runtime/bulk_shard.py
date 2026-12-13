"""GitHub Actions bulk worker shard: `python -m signal_platform.runtime.bulk_shard --shard 1 --of 4 [--campaign ID] [--target N]`.
Each shard runs the same worker loop as the API's embedded worker (refill fair queue -> run one campaign -> publish outbox) for a bounded
time, writing only over TLS to Neon (SIGNAL_APP_DSN / DATABASE_URL) and Upstash (SIGNAL_REDIS_URL / REDIS_URL). Campaign leases and fencing
tokens keep shards from running the same campaign twice ("claim, run, close"). With --campaign a shard only runs that campaign; other jobs
stay queued for the API worker. stdout is numeric telemetry only (runtime/log_sanitizer); no artifacts are written."""
import argparse, os, sys, time, uuid
from signal_platform.runtime import log_sanitizer as ls

TLS = ("sslmode=require", "sslmode=verify-full", "sslmode=verify-ca")

def dsn():
    return os.environ.get("SIGNAL_APP_DSN") or os.environ.get("DATABASE_URL") or ""

def redis_url():
    return os.environ.get("SIGNAL_REDIS_URL") or os.environ.get("REDIS_URL") or ""

def check_env(d, r):
    """Fixed status code: ok | no_database | no_tls_database | no_tls_redis. A worker never runs over a plain-text connection."""
    if not d: return "no_database"
    if "localhost" not in d and not any(t in d for t in TLS): return "no_tls_database"
    if r and not r.startswith("rediss://"): return "no_tls_redis"
    return "ok"

HMAC_KEYS = ("CONTACT_LOCK_HMAC_KEY", "ERASURE_HMAC_KEY")

def hmac_ready():
    """Settlement hashes contacts with both HMAC keys (db/hmac_keys, min 32 chars). Without them a shard would claim a campaign and crash at
    the first lead, so it reports `status=no_hmac_keys` and leaves the job queued for the API worker. Only lengths are read, never values."""
    return all(len(os.environ.get(k, "")) >= 32 for k in HMAC_KEYS)

def shard_target(total, shards, shard):
    """Lead target this shard reports against: the total split as evenly as possible (first shards take the remainder)."""
    base, extra = divmod(max(0, int(total)), max(1, int(shards)))
    return base + (1 if shard <= extra else 0)

def run(shard, of, campaign=None, target=0, seconds=1500, conn=None, redis=None, clock=time.monotonic, out=print):
    """Bounded shard loop. Returns a dict of counts (also printed as one telemetry line per tick)."""
    from signal_platform.runtime import fair_queue, outbox, runner, scheduler
    t0, queue, wid = clock(), fair_queue.FairQueue(), f"gh-{shard}-{uuid.uuid4().hex[:6]}"
    stats = {"ticks": 0, "runs": 0, "succeeded": 0, "partial": 0, "failed": 0, "skipped": 0}
    while clock() - t0 < seconds:
        if len(queue) == 0 and scheduler.refill(conn, queue) == 0: break
        job = queue.pop()
        if not job: break
        tid, j = job
        stats["ticks"] += 1
        if campaign and j["campaign_id"] != campaign:
            stats["skipped"] += 1
            if len(queue) == 0: break                  # one full refill scanned and the campaign is not queued (another shard has it)
            continue
        state = runner.run_campaign(conn, tid, j["campaign_id"], j["fencing_token"], wid, redis) or "none"
        stats["runs"] += 1
        stats[{"SUCCEEDED": "succeeded", "PARTIAL_SUCCESS": "partial"}.get(state, "failed")] += 1
        if redis is not None: outbox.Publisher(conn, redis).publish_once()
        out(ls.line(shard=f"{shard}/{of}", run=stats["runs"], target=target, state=state.lower(), elapsed_s=int(clock() - t0)))
        if campaign: break
    out(ls.line(shard=f"{shard}/{of}", event="done", **stats, elapsed_s=int(clock() - t0)))
    return stats

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, required=True); ap.add_argument("--of", type=int, required=True)
    ap.add_argument("--campaign", default=""); ap.add_argument("--target", type=int, default=0); ap.add_argument("--seconds", type=int, default=1500)
    a = ap.parse_args(argv)
    ls.install()
    try:
        a.campaign = str(uuid.UUID(a.campaign)) if a.campaign.strip() else ""
    except ValueError:
        a.campaign = None
    if a.campaign is None or not (1 <= a.of <= 8 and 1 <= a.shard <= a.of):
        print(ls.line(event="bad_input")); return 2
    d, r = dsn(), redis_url()
    st = check_env(d, r)
    tgt = shard_target(a.target, a.of, a.shard)
    if st == "ok" and not hmac_ready(): st = "no_hmac_keys"
    if st != "ok":
        print(ls.line(shard=f"{a.shard}/{a.of}", status=st)); return 0      # missing secret: report the code, do not fail the matrix
    try:
        import redis as _r
        from signal_platform.db import session
        conn, rc = session.connect(d), (_r.Redis.from_url(r) if r else None)
        try:
            run(a.shard, a.of, a.campaign or None, tgt, a.seconds, conn, rc)
        finally:
            conn.close()
    except Exception as e:
        print(ls.exc(e)); return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
