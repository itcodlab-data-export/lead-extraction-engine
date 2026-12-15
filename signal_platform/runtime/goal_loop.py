"""Continuous goal loop (Hardcore Slice 2). A goal-loop campaign (campaigns.goal_loop, set when the brief names target_leads) keeps running
wave cycles until its net-new verified leads reach target_leads; it never ends early as PARTIAL_SUCCESS. After each cycle that falls short
the runner parks it (RUNNING -> PAUSE_REQUESTED -> PAUSED, the credit hold stays reserved) with one lifecycle_state:

- RUNNING: the next cycle is due in a few minutes (the cycle found new leads, or its time budget ran out).
- WAITING_QUOTA_AUTO_RESUME: the free search keys this mode needs are all resting; next_resume_at = the next daily quota reset
  (YouTube resets at midnight Pacific, which is 1:30 PM IST in winter; QUOTA_RESET_UTC adds a few minutes so DST never lands early).
- EXHAUSTED_NEEDS_BROADER_SCOPE: IDLE_LIMIT cycles in a row found nothing new; it rests until someone runs the next wave by hand or
  widens the brief. Waiting on quota never counts as an idle cycle.

COMPLETED_GOAL_MET is set only when the run itself reaches the target (runner._finish). PAUSED is a person's pause and is never
resumed by the worker. resume_due() is called from the worker sweep (once a minute) and requeues every parked campaign whose time has
come: one SECURITY DEFINER read (013 list_due_goal_campaigns, ids only), then each campaign in its own tenant transaction."""
import datetime as dt
from signal_platform.db import session, state_machine as sm, journal
from signal_platform.runtime import scheduler

IDLE_LIMIT = 3
QUOTA_RESET_UTC = (8, 5)                         # 08:05 UTC = 13:35 IST: after midnight Pacific in both PST and PDT
AUTO = ("RUNNING", "WAITING_QUOTA_AUTO_RESUME")  # lifecycles the worker may resume on its own
LIFECYCLES = ("RUNNING", "WAITING_QUOTA_AUTO_RESUME", "COMPLETED_GOAL_MET", "PAUSED", "EXHAUSTED_NEEDS_BROADER_SCOPE")
QUOTA_POOLS = {"B2C": ("youtube",), "B2B": ("tavily",)}


def next_quota_reset(now=None):
    """Next QUOTA_RESET_UTC strictly after `now` (aware UTC datetime)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    h, m = QUOTA_RESET_UTC
    at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return at if at > now else at + dt.timedelta(days=1)


def quota_blocked(mode, pool=None):
    """True when every configured free key this mode leans on is resting (counts only; never reads a key value). A mode with no key
    configured is never 'blocked': its free public feeds have no daily quota to wait for."""
    if pool is None:
        from signal_platform.adapters import provider_pool as kp
        pool = kp.pool
    names = QUOTA_POOLS.get("B2C" if str(mode).upper() == "B2C" else "B2B", ())
    ps = [pool(n) for n in names]
    ps = [p for p in ps if p.configured()]
    return bool(ps) and not any(p.available() for p in ps)


def decide(gained, stop_reason, idle_waves, quota_hit, cid, now=None):
    """(lifecycle_state, next_resume_at, idle_waves) for a cycle that ended below its target."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if quota_hit and not gained:
        return "WAITING_QUOTA_AUTO_RESUME", next_quota_reset(now), int(idle_waves)
    idle = 0 if gained > 0 else int(idle_waves) + 1
    if idle >= IDLE_LIMIT:
        return "EXHAUSTED_NEEDS_BROADER_SCOPE", None, idle
    return "RUNNING", now + dt.timedelta(seconds=scheduler.stagger_seconds(cid)), idle


def park(conn, tid, cid, tok, lifecycle, resume_at, idle, gained, accepted, target):
    """RUNNING -> PAUSE_REQUESTED -> PAUSED with the goal columns; the credit hold stays reserved for the next cycle."""
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        cur = c.execute("SELECT state FROM campaigns WHERE id = %s AND fencing_token = %s FOR UPDATE", (cid, tok)).fetchone()
        if cur and cur["state"] == "PAUSE_REQUESTED":            # a person paused during the last burst: their pause wins
            lifecycle, resume_at = "PAUSED", None
        else:
            tok = sm.transition(c, cid, tok, "RUNNING", "PAUSE_REQUESTED")
        sm.transition(c, cid, tok, "PAUSE_REQUESTED", "PAUSED")
        c.execute("""UPDATE campaigns SET lifecycle_state = %s, next_resume_at = %s, idle_waves = %s, waves_completed = waves_completed + 1,
                     updated_at = now() WHERE id = %s""", (lifecycle, resume_at, idle, cid))
        journal.emit_event(c, tid, "campaign.cycle_parked", {"lifecycle": lifecycle, "gained": int(gained), "accepted": int(accepted),
                                                             "target": int(target), "idle_waves": int(idle)}, cid)
    return "PAUSED"


def requeue(t, cid, lifecycle="RUNNING", reset_idle=False, event="campaign.next_wave"):
    """Inside a tenant transaction: PAUSED -> VALIDATING -> RESERVED -> QUEUED and clear the wait. Returns the new state or None."""
    r = t.execute("SELECT state, fencing_token FROM campaigns WHERE id = %s FOR UPDATE", (cid,)).fetchone()
    if not r or r["state"] != "PAUSED": return None
    tok, src = r["fencing_token"], "PAUSED"
    for dst in ("VALIDATING", "RESERVED", "QUEUED"):
        tok = sm.transition(t, cid, tok, src, dst); src = dst
    t.execute(f"""UPDATE campaigns SET lifecycle_state = %s, next_resume_at = NULL{", idle_waves = 0" if reset_idle else ""}
                 WHERE id = %s""", (lifecycle, cid))
    tid = t.execute("SELECT tenant_id FROM campaigns WHERE id = %s", (cid,)).fetchone()["tenant_id"]
    journal.emit_event(t, tid, event, {"state": "QUEUED"}, cid)
    return "QUEUED"


def resume_due(conn, limit=50):
    """Requeue every parked goal-loop campaign whose next_resume_at has passed. Returns how many were requeued. Never raises."""
    try:
        with session.platform_tx(conn) as c:
            rows = c.execute("SELECT tenant_id, campaign_id FROM list_due_goal_campaigns(%s)", (limit,)).fetchall()
    except Exception:
        return 0
    n = 0
    for r in rows:
        tid, cid = str(r["tenant_id"]), str(r["campaign_id"])
        try:
            with session.tenant_tx(conn, tid, "SYSTEM") as t:
                row = t.execute("""SELECT 1 FROM campaigns WHERE id = %s AND state = 'PAUSED' AND goal_loop AND lifecycle_state = ANY(%s)
                                   AND next_resume_at <= now()""", (cid, list(AUTO))).fetchone()
                if row and requeue(t, cid, event="campaign.auto_resumed"): n += 1
        except Exception:
            continue                                     # one campaign failing never stops the others
    return n
