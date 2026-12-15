"""Embedded worker loop (SIG-06/10/12): runs inside the API process so no extra Render service is needed.
Each tick: watchdog sweep + due goal-loop requeue (every 60s) -> refill fair queue -> run one campaign -> publish outbox to Redis. Errors never kill
the loop and are logged by type only (no DSN, no PII). Off when SIGNAL_WORKER=0 or under SIGNAL_TESTS=1."""
import logging, os, threading, time, uuid
from signal_platform.db import session
from signal_platform.runtime import fair_queue, scheduler, runner, watchdog, outbox, reaper, goal_loop

log = logging.getLogger("signal.worker")
TICK_SEC = int(os.environ.get("SIGNAL_WORKER_TICK_SEC", "10"))

def enabled():
    return os.environ.get("SIGNAL_WORKER", "1") != "0" and os.environ.get("SIGNAL_TESTS") != "1"

def tick(conn, redis, queue, worker_id, sweep=False):
    """One loop iteration. Returns the final state of the campaign it ran, or None."""
    if sweep: watchdog.sweep(conn); reaper.sweep(conn); goal_loop.resume_due(conn)   # Slice 2: requeue parked goal campaigns that are due
    if len(queue) == 0: scheduler.refill(conn, queue)
    job, state = queue.pop(), None
    if job:
        tid, j = job
        state = runner.run_campaign(conn, tid, j["campaign_id"], j["fencing_token"], worker_id, redis)
    if redis is not None: outbox.Publisher(conn, redis).publish_once()
    return state

def loop(settings, redis, stop):
    worker_id, queue, last_sweep, conn = f"w-{uuid.uuid4().hex[:8]}", fair_queue.FairQueue(), float('-inf'), None
    while not stop.is_set():
        try:
            conn = conn or session.connect(settings.app_dsn)
            due = time.monotonic() - last_sweep > 60
            tick(conn, redis, queue, worker_id, sweep=due)
            if due: last_sweep = time.monotonic()
        except Exception as e:
            log.error("worker tick failed: %s", type(e).__name__)
            try: conn and conn.close()
            except Exception: pass
            conn = None
        stop.wait(TICK_SEC)

def start(app):
    """Start the daemon thread once per process; returns the stop Event (or None when disabled)."""
    if not enabled() or getattr(app.state, "worker_stop", None): return None
    stop = threading.Event()
    threading.Thread(target=loop, args=(app.state.settings, app.state.redis, stop), daemon=True, name="signal-worker").start()
    app.state.worker_stop = stop
    return stop
