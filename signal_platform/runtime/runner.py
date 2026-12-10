"""Campaign runner (SIG-06/10/22): turns a QUEUED campaign into real settled leads. One campaign = lease -> RUNNING ->
per connector: run legacy source (SSRF-pinned) -> ICP filter -> enrich (public signals only, NO SMTP probing) -> atomic settle
(7 gates, locks, 1 credit per accepted lead) -> FINALIZING -> terminal state + unused credits released. Zero fake data:
an item with no real contact is rejected at 0 credits."""
import os, time
from signal_platform.db import session, state_machine as sm, credits, journal, settle
from signal_platform.runtime import leases, icp, reaper
from signal_platform.security import source_registry as reg
from signal_platform.adapters import legacy_sources as ls, b2b_discovery

MAX_SEC = int(os.environ.get("SIGNAL_RUN_MAX_SEC", "900"))
CONNECTOR_SEC = int(os.environ.get("SIGNAL_CONNECTOR_SEC", "120"))
B2B_SEC = int(os.environ.get("SIGNAL_B2B_SEC", "480"))      # discovery reads many public sites, so it gets a longer budget

def _fetch(name, i):
    if name == b2b_discovery.NAME: return ls.run_connector(name, max(CONNECTOR_SEC, B2B_SEC), icp=i)
    return ls.run_connector(name, CONNECTOR_SEC)

def _run_row(conn, tid, cid, name, status, err=None, rid=None):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        if rid is None:
            return c.execute("INSERT INTO connector_runs (tenant_id, campaign_id, connector_name, status, started_at) "
                             "VALUES (%s, %s, %s, 'RUNNING', now()) RETURNING id", (tid, cid, name)).fetchone()["id"]
        c.execute("UPDATE connector_runs SET status = %s, error_code = %s, finished_at = now() WHERE id = %s", (status, err, rid))

def _missing(cand, need):
    if "email" in need and not cand.get("email"): return "MISSING_EMAIL"
    if "phone" in need and not cand.get("phone"): return "MISSING_PHONE"
    if "website" in need and not cand.get("company_domain"): return "MISSING_WEBSITE"
    return None

def _items(conn, ctx, name, signals, match, need):
    """Yield settle results for each real candidate; stops early when ctx['accepted'] reaches the target."""
    tid, cid, tok, hold = ctx["tid"], ctx["cid"], ctx["tok"], ctx["hold"]
    for n, sig in enumerate(signals):
        if ctx["accepted"] >= ctx["target"] or time.time() > ctx["deadline"]: return
        item = ls.to_item(sig); sid = item["source_item_id"]
        if not match(icp.item_text(item)):
            yield settle.settle_rejected_item_atomic(conn, tid, cid, tok, name, sid, n, "ICP_MISMATCH"); continue
        try:
            cands = ls.enrich(item)
        except Exception as e:
            yield settle.settle_dlq_item_atomic(conn, tid, cid, tok, name, sid, n, type(e).__name__, {"stage": "enrich"}); continue
        if not cands:
            yield settle.settle_rejected_item_atomic(conn, tid, cid, tok, name, sid, n, "NO_CONTACT"); continue
        for i, cand in enumerate(cands):
            why, iid = _missing(cand, need), f"{sid}:{i}"
            if why: yield settle.settle_rejected_item_atomic(conn, tid, cid, tok, name, iid, n, why); continue
            if ctx["accepted"] >= ctx["target"]: return
            yield settle.settle_accepted_item_atomic(conn, tid, cid, tok, hold, name, iid, n, cand)

def _pause_requested(conn, tid, cid, token):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        r = c.execute("SELECT state FROM campaigns WHERE id = %s AND fencing_token = %s", (cid, token)).fetchone()
        if r and r["state"] == "PAUSE_REQUESTED":
            sm.transition(c, cid, token, "PAUSE_REQUESTED", "PAUSED"); return True
    return False

def _finish(conn, tid, cid, tok, hold, accepted, target, any_ok):
    end = "SUCCEEDED" if accepted >= target else ("PARTIAL_SUCCESS" if any_ok else "FAILED")
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        tok = sm.transition(c, cid, tok, "RUNNING", "FINALIZING")
        sm.transition(c, cid, tok, "FINALIZING", end)
        back = credits.release_unused_hold(c, tid, hold, settled=True)
        journal.emit_event(c, tid, "campaign.finished", {"state": end, "accepted": accepted, "credits_returned": back}, cid)
    return end

def run_campaign(conn, tid, cid, token, worker_id="w1"):
    """Run one QUEUED campaign to a terminal (or PAUSED) state. Returns the final state, or None if it was not ours."""
    if not leases.acquire(conn, tid, cid, worker_id, "FAST", token): return None
    try:
        with session.tenant_tx(conn, tid, "SYSTEM") as c:
            row = c.execute("SELECT recipe, icp FROM campaigns WHERE id = %s AND fencing_token = %s AND state = 'QUEUED'", (cid, token)).fetchone()
            hold = c.execute("SELECT id, reserved_amount FROM credit_holds WHERE campaign_id = %s AND status = 'ACTIVE' ORDER BY hold_version DESC LIMIT 1", (cid,)).fetchone()
            if row is None: return None
            sm.transition(c, cid, token, "QUEUED", "RUNNING")
            journal.emit_event(c, tid, "campaign.running", {}, cid)
        if hold is None:
            with session.tenant_tx(conn, tid, "SYSTEM") as c: sm.transition(c, cid, token, "RUNNING", "FAILED")
            return "FAILED"
        i = row["icp"] or {}
        need, match = set(i.get("required_contact_fields") or []), icp.build(i)
        ctx = {"tid": tid, "cid": cid, "tok": token, "hold": hold["id"], "accepted": 0, "deadline": time.time() + MAX_SEC,
               "target": min(int(i.get("target_lead_count") or hold["reserved_amount"]), hold["reserved_amount"])}
        any_ok = False
        for name in (row["recipe"] or {}).get("connectors", []):
            if ctx["accepted"] >= ctx["target"] or time.time() > ctx["deadline"]: break
            try:
                with session.tenant_tx(conn, tid, "SYSTEM") as c: reg.check(c, tid, name)
            except reg.SourceNotAllowed:
                _run_row(conn, tid, cid, name, "BLOCKED_SOURCE", "NOT_ALLOWED", _run_row(conn, tid, cid, name, None)); continue
            rid = _run_row(conn, tid, cid, name, None)
            signals, err = _fetch(name, i)
            _run_row(conn, tid, cid, name, "FAILED" if err else "DONE", err, rid); any_ok = any_ok or not err
            for res in _items(conn, ctx, name, signals, match, need):
                ctx["accepted"] += res.get("status") == "ACCEPTED"
                if not leases.heartbeat(conn, tid, cid, worker_id, token): return None
                if _pause_requested(conn, tid, cid, token): return "PAUSED"
        return _finish(conn, tid, cid, token, ctx["hold"], ctx["accepted"], ctx["target"], any_ok)
    except sm.StaleFencing:
        return None                      # campaign moved on (cancelled / requeued): the new owner continues
    except Exception:
        try:                             # unexpected crash: never leave RUNNING with credits held
            with session.tenant_tx(conn, tid, "SYSTEM") as c: reaper.fail_campaign(c, tid, cid, "Run crashed unexpectedly")
        except Exception:
            pass
        raise
    finally:
        leases.release(conn, tid, cid, worker_id)
