"""Campaign runner (SIG-06/10/22): turns a QUEUED campaign into real settled leads. One campaign = lease -> RUNNING ->
waves (precision, expansion, secondary providers, sweep; see runtime/waves + campaign_planner) -> per connector bounded bursts:
run source (SSRF-pinned) -> ICP filter -> enrich (public signals only, NO SMTP probing) -> atomic settle (7 gates, locks, 1 credit per
accepted lead) -> checkpoint -> FINALIZING -> terminal state + unused credits released. Zero fake data: an item with no real contact
is rejected at 0 credits. A requeued campaign resumes from its checkpoint (same wave, same cursor)."""
import os, queue, re, threading, time
from signal_platform.db import session, state_machine as sm, credits, journal, settle
from signal_platform.runtime import leases, icp, reaper, progress, search_status, waves, campaign_planner, qa_learning as ql, qa_auditor_worker, goal_loop
from signal_platform.security import source_registry as reg
from signal_platform.packs import registry as packs, regions
from signal_platform.adapters import legacy_sources as ls, b2b_discovery, provider_pool as kp, search_quota as quota

MAX_SEC = int(os.environ.get("SIGNAL_RUN_MAX_SEC", "1500"))
CONNECTOR_SEC = int(os.environ.get("SIGNAL_CONNECTOR_SEC", "120"))
B2B_SEC = int(os.environ.get("SIGNAL_B2B_SEC", "180"))      # hard discovery budget: every HTTP request stops at it
B2C_NAME = "b2c_public_intent"

def _fetch(name, i):
    if name in ls.ICP_CONNECTORS: return ls.run_connector(name, B2B_SEC, icp=i)
    return ls.run_connector(name, CONNECTOR_SEC)

def _stream(name, i, trk, res, rnd=0, skip=(), budget=None):
    """Yield signals as the connector finds them. An ICP-driven connector runs in a thread and hands each accepted lead over at once, so
    leads are saved batch-by-batch (incremental) and survive a mid-run crash/budget stop. res['err'] gets the connector error."""
    if name not in ls.ICP_CONNECTORS:
        sigs, res["err"] = _fetch(name, i); yield from sigs; return
    feed, box = b2b_discovery.Feed(), {}
    def work():
        try: box["r"] = ls.run_connector(name, budget or B2B_SEC, icp=i, sink=feed, rnd=rnd, skip=skip)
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
    if feed.stats.get("waterfall"): res["waterfall"] = {k: dict(v) for k, v in feed.stats["waterfall"].items()}
    if feed.stats.get("funnel_by_provider"): res["funnel_by_provider"] = {k: dict(v) for k, v in feed.stats["funnel_by_provider"].items()}
    if "pending" in feed.stats: res["pending"] = list(feed.stats["pending"])
    res["fresh"] = int(feed.stats.get("fresh") or 0)          # NEW sites / posts this burst found (not seen in earlier bursts)
    sigs, res["err"] = box.get("r", ([], "NO_RESULT"))
    if not feed.stats["accepted"]: yield from sigs   # connector that ignored the sink (older/mocked): save what it returned

def _run_row(conn, tid, cid, name, status, err=None, rid=None):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        if rid is None:
            return c.execute("INSERT INTO connector_runs (tenant_id, campaign_id, connector_name, status, started_at) "
                             "VALUES (%s, %s, %s, 'RUNNING', now()) RETURNING id", (tid, cid, name)).fetchone()["id"]
        c.execute("UPDATE connector_runs SET status = %s, error_code = %s, finished_at = now() WHERE id = %s", (status, err, rid))

def _missing(cand, need, b2c=False):
    """The first required contact field the candidate lacks. For B2B a verified business phone / WhatsApp stands in for a required email: the
    lead is kept and ranked lower (lead_quality tier phone_only) instead of being hard-dropped."""
    if "email" in need and not cand.get("email") and (b2c or not cand.get("phone")): return "MISSING_EMAIL"
    if "phone" in need and not cand.get("phone"): return "MISSING_PHONE"
    if "website" in need and not cand.get("company_domain"): return "MISSING_WEBSITE"
    return None

def _words(v): return " ".join(re.sub(r"[^a-z]+", " ", str(v or "").lower()).split())

def b2b_geo(sig, geo, locs=()):
    """Campaign state / city slugs a B2B lead PROVES on its own site or listing (sig['place_text']): the state name, a target city that the
    brief places in that state, or one of the state's main cities (packs/regions); the city name for city_slug. Unproven slugs stay unset, so settlement still rejects the lead as GEO."""
    text, out = f" {_words(sig.get('place_text'))} ", {}
    st, city = _words(geo.get("state_slug")), _words(geo.get("city_slug"))
    if st:
        towns = [_words(l.split(",")[0]) for l in (locs or []) if st in _words(l) and _words(l.split(",")[0]) != st]
        towns += list(regions.cities_of_state("IN", st))           # a site that says "Pune" proves Maharashtra (main cities of the state)
        if f" {st} " in text or any(t and f" {t} " in text for t in towns): out["state_slug"] = geo["state_slug"]
    if city and f" {city} " in text: out["city_slug"] = geo["city_slug"]
    return out

def _items(conn, ctx, name, signals, match, need):
    """Yield settle results for each real candidate; stops early when ctx['accepted'] reaches the target."""
    tid, cid, tok, hold = ctx["tid"], ctx["cid"], ctx["tok"], ctx["hold"]
    for n, sig in enumerate(signals):
        if ctx["accepted"] >= ctx["target"] or time.time() > ctx["deadline"]: return
        item = ls.to_item(sig); sid = item["source_item_id"]
        b2c = name == B2C_NAME                                   # B2C public intent was already judged on topic, budget and geo by its own classifier:
        if not b2c and not match(icp.item_text(item)):           # a short buyer comment never repeats a whole keyword phrase, so the phrase filter is B2B only
            yield settle.settle_rejected_item_atomic(conn, tid, cid, tok, name, sid, n, "ICP_MISMATCH"); continue
        if ql.blocked(ctx.get("qa"), *ql.signal_parts(sig)):                    # S3: a learned junk domain / handle / phrase
            yield settle.settle_rejected_item_atomic(conn, tid, cid, tok, name, sid, n, "LEARNED_SCRAP"); continue
        try:
            cands = ls.enrich(item)
        except Exception as e:
            yield settle.settle_dlq_item_atomic(conn, tid, cid, tok, name, sid, n, type(e).__name__, {"stage": "enrich"}); continue
        if not cands:
            yield settle.settle_rejected_item_atomic(conn, tid, cid, tok, name, sid, n, "NO_CONTACT"); continue
        for i, cand in enumerate(cands):
            why, iid = _missing(cand, need, b2c), f"{sid}:{i}"
            if why: yield settle.settle_rejected_item_atomic(conn, tid, cid, tok, name, iid, n, why); continue
            if ctx["accepted"] >= ctx["target"]: return
            if b2c: cand.update(lead_mode="B2C", **{k: v for k, v in ctx.get("geo", {}).items() if v})   # classifier kept only in-geo buyers
            else: cand.update(b2b_geo(sig, ctx.get("geo") or {}, ctx.get("locs") or ()))           # B2B: only the state / city its own pages show
            yield settle.settle_accepted_item_atomic(conn, tid, cid, tok, hold, name, iid, n, cand)

def _pause_requested(conn, tid, cid, token):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        r = c.execute("SELECT state FROM campaigns WHERE id = %s AND fencing_token = %s", (cid, token)).fetchone()
        if r and r["state"] == "PAUSE_REQUESTED":
            sm.transition(c, cid, token, "PAUSE_REQUESTED", "PAUSED"); return True
    return False

def _finish(conn, tid, cid, tok, hold, accepted, target, any_ok, drops=None, cp=None):
    end = "SUCCEEDED" if accepted >= target else ("PARTIAL_SUCCESS" if any_ok else "FAILED")
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        tok = sm.transition(c, cid, tok, "RUNNING", "FINALIZING")
        sm.transition(c, cid, tok, "FINALIZING", end)
        c.execute("UPDATE campaigns SET lifecycle_state = %s, next_resume_at = NULL, waves_completed = waves_completed + 1 WHERE id = %s",
                  ("COMPLETED_GOAL_MET" if end == "SUCCEEDED" else "EXHAUSTED_NEEDS_BROADER_SCOPE", cid))
        back = credits.release_unused_hold(c, tid, hold, settled=True)
        w = {"waves_used": cp["current_wave"], "total_waves": cp["total_waves"], "stop_reason": cp["stop_reason"],
             "providers": {k: v.get("accepted", 0) for k, v in cp["provider_state"].items()}} if cp else {}
        journal.emit_event(c, tid, "campaign.finished", {"state": end, "accepted": accepted, "credits_returned": back,
                                                             "drop_reasons": drops or {}, **w}, cid)
    return end

def _accepted_so_far(conn, tid, cid):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        return c.execute("SELECT count(*) AS n FROM source_items WHERE campaign_id = %s AND status = 'ACCEPTED'", (cid,)).fetchone()["n"]

def _checkpoint(conn, tid, cid, cp, redis):
    try:
        with session.tenant_tx(conn, tid, "SYSTEM") as c: waves.save(c, tid, cid, cp)
    except Exception:
        pass                                     # a checkpoint write never stops a run (next burst writes again)
    waves.mirror(redis, tid, cid, cp)

def pool_ok(icp_row):
    """F17: campaigns created with worker_pool=github run only on the GitHub Actions bulk worker (env SIGNAL_WORKER_POOL=github), so their
    discovery calls leave from GitHub's addresses (Overpass / Reddit / free engines refuse the Render server). Every other campaign runs anywhere."""
    return (icp_row or {}).get("worker_pool") != "github" or os.environ.get("SIGNAL_WORKER_POOL", "") == "github"

def run_campaign(conn, tid, cid, token, worker_id="w1", redis=None):
    """Run one QUEUED campaign to a terminal (or PAUSED) state. Returns the final state, or None if it was not ours."""
    if not leases.acquire(conn, tid, cid, worker_id, "FAST", token): return None
    try:
        with session.tenant_tx(conn, tid, "SYSTEM") as c:
            row = c.execute("""SELECT recipe, icp, state_slug, city_slug, campaign_mode, goal_loop, target_leads, waves_completed, idle_waves
                               FROM campaigns WHERE id = %s AND fencing_token = %s AND state = 'QUEUED'""", (cid, token)).fetchone()
            hold = c.execute("SELECT id, reserved_amount FROM credit_holds WHERE campaign_id = %s AND status = 'ACTIVE' ORDER BY hold_version DESC LIMIT 1", (cid,)).fetchone()
            if row is None: return None
            if not pool_ok(row["icp"]): return None                     # F17: a GitHub-pool campaign waits for a bulk worker shard
            cp = waves.load(c, cid)
            sm.transition(c, cid, token, "QUEUED", "RUNNING")
            journal.emit_event(c, tid, "campaign.running", {"resumed_wave": cp["current_wave"]} if cp else {}, cid)
        if hold is None:
            with session.tenant_tx(conn, tid, "SYSTEM") as c: sm.transition(c, cid, token, "RUNNING", "FAILED")
            return "FAILED"
        i = packs.apply(row["icp"] or {})                       # industry pack defaults (keywords / segments / country) before matching
        names = (row["recipe"] or {}).get("connectors", [])
        need, match = set(i.get("required_contact_fields") or []), icp.build(i)
        loop = bool(row.get("goal_loop"))                       # Slice 2: keep cycling until net-new leads reach target_leads
        tgt = min(int((row.get("target_leads") if loop else None) or i.get("target_lead_count") or hold["reserved_amount"]), hold["reserved_amount"])
        ctx = {"tid": tid, "cid": cid, "tok": token, "hold": hold["id"], "accepted": 0, "deadline": time.time() + waves.run_seconds(tgt, MAX_SEC), "target": tgt,
               "geo": {"state_slug": row["state_slug"], "city_slug": row["city_slug"]}, "locs": list(i.get("target_locations") or [])}
        plan = campaign_planner.plan(i, i.get("mode"), [n for n in names if n in ls.ICP_CONNECTORS], i.get("max_waves"), ctx["target"])
        if not cp or cp.get("stop_reason"): cp = waves.fresh(plan["total_waves"], cid, int(row.get("waves_completed") or 0) if loop else 0, cp)
        ctx["accepted"] = max(int(cp["accepted_count"]), _accepted_so_far(conn, tid, cid))   # resume: earlier waves' leads count
        start = ctx["accepted"]                                  # this cycle's net-new = ctx["accepted"] - start
        any_ok, trk = False, progress.Tracker(redis, tid, cid, ctx["target"])
        for k, v in (cp.get("drop_reasons") or {}).items(): trk.drop(k, v)
        trk.s["wave"] = {"current": cp["current_wave"], "total": cp["total_waves"], "name": waves.NAMES[cp["current_wave"] - 1]}
        trk.s["target"], trk.s["providers"] = ctx["target"], waves.provider_badges(cp)
        trk.update("Discovering Queries", "Building intent queries", force=True)
        with session.tenant_tx(conn, tid, "SYSTEM") as c:   # M18: tenant-marked junk domains are never crawled again
            junk = {r["domain"] for r in c.execute("SELECT domain FROM suppressed_domains").fetchall()}
            pats, ctx["qa"] = ql.load(c, tid, redis)                            # S3: learned patterns (DB truth, Redis mirror refreshed)
        junk |= set(pats["domain"])
        junk |= set(plan["blocklists"]["competitors"])
        rids, errs, blocked, ran, last, rej = {}, {}, set(), set(), {}, 0
        done = lambda: ctx["accepted"] >= ctx["target"] or time.time() > ctx["deadline"]
        w0, c0, b0 = cp["current_wave"] - 1, cp["cursor_state"].get("connector", 0), cp["cursor_state"].get("burst", 0)   # resume point
        for w in range(w0, cp["total_waves"]):
            if done(): break
            wave = plan["waves"][w]
            cp["current_wave"], trk.s["wave"] = w + 1, {"current": w + 1, "total": cp["total_waves"], "name": wave["name"]}
            trk.event(f"Wave {w + 1}/{cp['total_waves']}: {wave['name']}")
            for ci, name in enumerate(names):
                if (w == w0 and ci < c0) or done(): continue
                if name in blocked or (name not in ls.ICP_CONNECTORS and name in ran): continue   # plain sources run once (wave 1)
                if name not in rids:
                    try:
                        with session.tenant_tx(conn, tid, "SYSTEM") as c: reg.check(c, tid, name)
                    except reg.SourceNotAllowed:
                        _run_row(conn, tid, cid, name, "BLOCKED_SOURCE", "NOT_ALLOWED", _run_row(conn, tid, cid, name, None)); blocked.add(name); continue
                    rids[name] = _run_row(conn, tid, cid, name, None)
                ran.add(name)
                wi = {**i, **wave["icp"], "_providers": wave["providers"].get(name)} if name in ls.ICP_CONNECTORS else i
                skip = set(junk) | waves.seen_for(cp, name)
                for b in range(b0 if (w == w0 and ci == c0) else 0, waves.bursts(ctx["target"]) if name in ls.ICP_CONNECTORS else 1):
                    if done(): break
                    before, t0, res_ = ctx["accepted"], time.time(), {"err": None}
                    wb = {**wi, "_pending": waves.pending_for(cp, name)} if name in ls.ICP_CONNECTORS else wi
                    trk.update("Discovering Queries", f"Wave {w + 1}/{cp['total_waves']}: {ctx['target'] - ctx['accepted']} leads still needed", force=True)
                    budget = max(1, min(waves.BURST_SEC, int(ctx["deadline"] - time.time())))
                    for res in _items(conn, ctx, name, _stream(name, wb, trk, res_, waves.rnd(w, b, cp["cursor_state"].get("offset")), skip, budget), match, need):
                        ctx["accepted"] += res.get("status") == "ACCEPTED"; rej += res.get("status") == "REJECTED"
                        if res.get("status") in ("REJECTED", "DUPLICATE_ITEM"): trk.drop(progress.REASON.get(res.get("reason") or res["status"]))
                        trk.update("Scoring Intent & Saving", f"Wave {w + 1}/{cp['total_waves']}: {ctx['accepted']} of {ctx['target']} leads saved",
                                   leads_accepted=ctx["accepted"], leads_rejected=rej)
                        if not leases.heartbeat(conn, tid, cid, worker_id, token): return None
                        if _pause_requested(conn, tid, cid, token): return "PAUSED"
                    errs[name] = res_["err"]; any_ok = any_ok or not res_["err"]
                    provider = res_.get("provider") or (quota.provider() if name in ls.ICP_CONNECTORS else name)
                    waves.note_provider(cp, name, provider, ctx["accepted"] - before, time.time() - t0); last[name] = res_.get("provider")
                    waves.note_waterfall(cp, res_.pop("waterfall", None)); waves.note_funnel(cp, res_.pop("funnel_by_provider", None)); trk.s["providers"] = waves.provider_badges(cp)
                    if name in ls.ICP_CONNECTORS:
                        trk.s["discovery_provider_used"] = res_.get("provider") or quota.provider(); trk.update(force=True)
                    cp["cursor_state"].update(connector=ci, burst=b + 1); waves.remember(cp, name, skip - junk)
                    if "pending" in res_: waves.set_pending(cp, name, res_["pending"])
                    cp["accepted_count"], cp["drop_reasons"] = ctx["accepted"], trk.drops()
                    _checkpoint(conn, tid, cid, cp, redis)
                    if ctx["accepted"] == before and not res_.get("pending") and not res_.get("fresh"): break   # nothing saved, nothing left to read
                    # and no NEW site / post found: no more supply this wave. A burst that found new sites but saved none still moves on to the next
                    # query window (regression: one unlucky burst ended the whole wave, so A stopped at 8 and B at 4 with waves unused)
            cp["cursor_state"].update(connector=0, burst=0)
        for name in [n for n in rids if n in ls.ICP_CONNECTORS]:   # paid-search state for the UI badge; the run already used free feeds
            search_status.mark(redis, quota.state() if kp.pool("serper").configured() else "NO_KEY")
            if quota.exhausted(): trk.event("Paid search quota spent: using free public feeds"); trk.drop("serper_quota")
            used = last.get(name) or quota.provider()
            trk.s["discovery_provider_used"] = used; trk.update(force=True)
            with session.tenant_tx(conn, tid, "SYSTEM") as c:
                journal.emit_event(c, tid, "connector.discovery", {"connector": name, "discovery_provider_used": used,
                                                                    "waves": cp["current_wave"]}, cid)
        for name, rid in rids.items():
            err = errs.get(name)
            _run_row(conn, tid, cid, name, "FAILED" if err else "DONE", err, rid)
        cp["accepted_count"], cp["drop_reasons"] = ctx["accepted"], trk.drops()
        cp["stop_reason"] = waves.stop_reason(ctx["accepted"], ctx["target"], time.time() > ctx["deadline"])
        trk.s["stop_reason"] = cp["stop_reason"]
        _checkpoint(conn, tid, cid, cp, redis)
        if loop and ctx["accepted"] < ctx["target"]:             # goal not met: park for the next cycle instead of ending short
            life, at, idle = goal_loop.decide(ctx["accepted"] - start, cp["stop_reason"], row.get("idle_waves") or 0,
                                              goal_loop.quota_blocked(row.get("campaign_mode")), cid)
            end = goal_loop.park(conn, tid, cid, token, life, at, idle, ctx["accepted"] - start, ctx["accepted"], ctx["target"])
            trk.s["lifecycle"] = life; trk.update("Waiting for next wave", f"{ctx['accepted']} of {ctx['target']} leads saved", "PAUSED", force=True)
        else:
            end = _finish(conn, tid, cid, token, ctx["hold"], ctx["accepted"], ctx["target"], any_ok, trk.drops(), cp)
        try:
            qa_auditor_worker.audit(conn, tid, limit=max(200, ctx["accepted"]), redis=redis, campaign=cid)   # S3: audit this run's leads
        except Exception:
            pass                                                                   # QA never changes the run's outcome
        if end != "PAUSED": trk.finish(end != "FAILED")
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
