"""Campaign runner (SIG-06/10/22): turns a QUEUED campaign into real settled leads. One campaign = lease -> RUNNING ->
per connector: run legacy source (SSRF-pinned) -> ICP filter -> enrich (public signals only, NO SMTP probing) -> atomic settle
(7 gates, locks, 1 credit per accepted lead) -> FINALIZING -> terminal state + unused credits released. Zero fake data:
an item with no real contact is rejected at 0 credits."""
import os, queue, threading, time
from signal_platform.db import session, state_machine as sm, credits, journal, settle
from signal_platform.runtime import leases, icp, reaper, progress, search_status
from signal_platform.security import source_registry as reg
from signal_platform.adapters import legacy_sources as ls, b2b_discovery, search_quota as quota

MAX_SEC = int(os.environ.get("SIGNAL_RUN_MAX_SEC", "1500"))
CONNECTOR_SEC = int(os.environ.get("SIGNAL_CONNECTOR_SEC", "120"))
MAX_ROUNDS = int(os.environ.get("SIGNAL_MAX_ROUNDS", "8"))
B2B_SEC = int(os.environ.get("SIGNAL_B2B_SEC", "180"))      # hard discovery budget: every HTTP request stops at it

def _fetch(name, i):
    if name in ls.ICP_CONNECTORS: return ls.run_connector(name, B2B_SEC, icp=i)
    return ls.run_connector(name, CONNECTOR_SEC)

def _stream(name, i, trk, res, rnd=0, skip=()):
    """Yield signals as the connector finds them. An ICP-driven connector runs in a thread and hands each accepted lead over at once, so
    leads are saved batch-by-batch (incremental) and survive a mid-run crash/budget stop. res['err'] gets the connector error."""
    if name not in ls.ICP_CONNECTORS:
        sigs, res["err"] = _fetch(name, i); yield from sigs; return
    feed, box = b2b_discovery.Feed(), {}
    def work():
        try: box["r"] = ls.run_connector(name, B2B_SEC, icp=i, sink=feed, rnd=rnd, skip=skip)
        except BaseException as e: box["e"] = e
        finally: feed.done = True
    th = threading.Thread(target=work, daemon=True, name="b2b-fetch"); th.start()
    trk.feed_drops = feed.stats["drops"]
    try:
        while True:
            st, c0 = feed.stats, trk.carry
            trk.update(st["stage"], f"{st['crawled']} of {st['candidates']} sites read", candidates_found=c0["candidates"] + st["candidates"],
                       sites_crawled=c0["crawled"] + st["crawled"], contacts_found=c0["contacts"] + st["contacts"], filtered_out=c0["filtered_out"] + st["filtered_out"])
            try: yield feed.q.get(timeout=1.0)
            except queue.Empty:
                if feed.done and feed.q.empty(): break
    finally:
        for k in trk.carry: trk.carry[k] += feed.stats[k]    # next round adds on top of this round's funnel
        for k, v in dict(feed.stats["drops"]).items(): trk.drop(k, v)
        trk.feed_drops = {}
        feed.cancel = True                           # target reached / paused / crashed: stop crawling immediately
    th.join(timeout=5)
    if "e" in box: raise box["e"]
    if feed.stats.get("provider"): res["provider"] = feed.stats["provider"]
    sigs, res["err"] = box.get("r", ([], "NO_RESULT"))
    if not feed.stats["accepted"]: yield from sigs   # connector that ignored the sink (older/mocked): save what it returned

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

def _finish(conn, tid, cid, tok, hold, accepted, target, any_ok, drops=None):
    end = "SUCCEEDED" if accepted >= target else ("PARTIAL_SUCCESS" if any_ok else "FAILED")
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        tok = sm.transition(c, cid, tok, "RUNNING", "FINALIZING")
        sm.transition(c, cid, tok, "FINALIZING", end)
        back = credits.release_unused_hold(c, tid, hold, settled=True)
        journal.emit_event(c, tid, "campaign.finished", {"state": end, "accepted": accepted, "credits_returned": back,
                                                             "drop_reasons": drops or {}}, cid)
    return end

def run_campaign(conn, tid, cid, token, worker_id="w1", redis=None):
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
        any_ok, trk = False, progress.Tracker(redis, tid, cid, ctx["target"])
        trk.update("Discovering Queries", "Building intent queries", force=True)
        with session.tenant_tx(conn, tid, "SYSTEM") as c:   # M18: tenant-marked junk domains are never crawled again
            junk = {r["domain"] for r in c.execute("SELECT domain FROM suppressed_domains").fetchall()}
        for name in (row["recipe"] or {}).get("connectors", []):
            if ctx["accepted"] >= ctx["target"] or time.time() > ctx["deadline"]: break
            try:
                with session.tenant_tx(conn, tid, "SYSTEM") as c: reg.check(c, tid, name)
            except reg.SourceNotAllowed:
                _run_row(conn, tid, cid, name, "BLOCKED_SOURCE", "NOT_ALLOWED", _run_row(conn, tid, cid, name, None)); continue
            rid = _run_row(conn, tid, cid, name, None)
            res_, rej, rnd, dry, skip = {"err": None}, 0, 0, 0, set(junk)
            while True:                              # keep discovering (fresh queries each round) until the target is met: no stoppage
                before = ctx["accepted"]
                if rnd: trk.update("Discovering Queries", f"Round {rnd + 1}: {ctx['target'] - ctx['accepted']} leads still needed", force=True)
                for res in _items(conn, ctx, name, _stream(name, i, trk, res_, rnd, skip), match, need):
                    ctx["accepted"] += res.get("status") == "ACCEPTED"; rej += res.get("status") == "REJECTED"
                    if res.get("status") in ("REJECTED", "DUPLICATE_ITEM"): trk.drop(progress.REASON.get(res.get("reason") or res["status"]))
                    trk.update("Scoring Intent & Saving", f"{ctx['accepted']} of {ctx['target']} leads saved", leads_accepted=ctx["accepted"], leads_rejected=rej)
                    if not leases.heartbeat(conn, tid, cid, worker_id, token): return None
                    if _pause_requested(conn, tid, cid, token): return "PAUSED"
                dry = 0 if ctx["accepted"] > before else dry + 1
                rnd += 1
                if name not in ls.ICP_CONNECTORS or ctx["accepted"] >= ctx["target"] or time.time() > ctx["deadline"] or dry >= 3 or rnd >= MAX_ROUNDS: break
            if name in ls.ICP_CONNECTORS:            # paid-search state for the UI badge; the run itself already switched to free feeds
                search_status.mark(redis, quota.state() if os.environ.get("SERPER_API_KEY", "").strip() else "NO_KEY")
                if quota.exhausted(): trk.event("Paid search quota spent: using free public feeds"); trk.drop("serper_quota")
                used = res_.get("provider") or quota.provider()
                trk.s["discovery_provider_used"] = used; trk.update(force=True)
                with session.tenant_tx(conn, tid, "SYSTEM") as c:
                    journal.emit_event(c, tid, "connector.discovery", {"connector": name, "discovery_provider_used": used}, cid)
            err = res_["err"]
            _run_row(conn, tid, cid, name, "FAILED" if err else "DONE", err, rid); any_ok = any_ok or not err
        end = _finish(conn, tid, cid, token, ctx["hold"], ctx["accepted"], ctx["target"], any_ok, trk.drops())
        trk.finish(end != "FAILED")
        return end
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
