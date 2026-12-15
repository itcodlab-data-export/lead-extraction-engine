"""Multi-wave campaign runs (Slice W1, scale S1). A campaign asks for a target (25 / 50 / 100 / 200 / 500 / 1000 leads) and runs up to 4 waves:
1 precision (exact brief), 2 expansion (wider query window + nearby localities), 3 secondary Rs 0 providers (news / OSM / public
forums), 4 sweep (every provider, widest window). Each wave is a series of bounded bursts (45-60 s each); after every burst the
run writes a checkpoint (Neon row + tiny Redis mirror with counters only, zero PII) so a restarted worker resumes the same wave.
The run stops with exactly one reason: target_reached, supply_exhausted or budget_cap."""
import json, os, time

NAMES = ("precision", "expansion", "secondary", "sweep")
STOP = ("target_reached", "supply_exhausted", "budget_cap")
TARGETS = (25, 50, 100, 200, 500, 1000)
SEEN_CAP = 3000                                   # per-connector cursor kept for resume (oldest dropped first)
PENDING_CAP = 400                                 # found-but-not-yet-read sites carried to the next burst (root / city / link only)
MIRROR_TTL = 6 * 3600

def _clamp(v, lo, hi, default):
    try: return max(lo, min(hi, int(v)))
    except (TypeError, ValueError): return default

BURST_SEC = _clamp(os.environ.get("SIGNAL_WAVE_BURST_SEC"), 45, 60, 55)
BURSTS = _clamp(os.environ.get("SIGNAL_WAVE_BURSTS"), 1, 6, 3)

def bursts(target):
    """Bursts per wave: big targets (500 / 1000) get twice the bursts so the run keeps seeking until the target or supply runs out."""
    return min(6, BURSTS * 2) if int(target or 0) > 200 else BURSTS

def run_seconds(target, base):
    """Run budget: `base` (SIGNAL_RUN_MAX_SEC) up to 200 leads; 500 -> 2x, 1000 -> 3x, capped at 1 hour."""
    t = int(target or 0)
    return min(3600, base * (3 if t > 500 else 2 if t > 200 else 1))

def total(max_waves):
    """Waves this campaign may use: 1..4, default 4."""
    return _clamp(max_waves, 1, len(NAMES), len(NAMES)) if max_waves not in (None, "") else len(NAMES)

OFFSET_SPAN = 997

def offset(campaign_id):
    """F17: where this campaign starts in the query space. Every run started at round 0, so each new campaign with the same brief asked the
    same first queries, met the same videos / sites and saved mostly duplicates (B7: 17 buyers judged ok, 12 already saved). A stable
    per-campaign start spreads runs over the whole space; a resumed run keeps its own start (cursor_state.offset in the checkpoint)."""
    import hashlib, os
    if os.environ.get("SIGNAL_QUERY_OFFSET") == "0": return 0       # tests that pin absolute rounds
    return int(hashlib.sha256(str(campaign_id or "").encode()).hexdigest()[:8], 16) % OFFSET_SPAN if campaign_id else 0

def rnd(wave_idx, burst, start=0):
    """Discovery window for a burst: every (wave, burst) pair asks fresh queries; later waves start further out; `start` = campaign offset."""
    return int(start or 0) + wave_idx * BURSTS + burst

def stop_reason(accepted, target, deadline_hit):
    if accepted >= target: return "target_reached"
    return "budget_cap" if deadline_hit else "supply_exhausted"

CYCLE_SPAN = len(NAMES) * 6                       # query rounds one full cycle can use (4 waves x up to 6 bursts)

def fresh(total_waves, campaign_id=None, cycle=0, prev=None):
    """New checkpoint. Slice 2 goal loop: cycle N of the same campaign starts N x CYCLE_SPAN rounds further into the query space, and keeps
    the earlier cycles' seen / pending cursors (`prev`), so a new cycle asks new queries and never re-reads sites it already judged."""
    cs = {"connector": 0, "burst": 0, "seen": {}, "offset": (offset(campaign_id) + int(cycle or 0) * CYCLE_SPAN) % (OFFSET_SPAN * 8)}
    old = (prev or {}).get("cursor_state") or {}
    if int(cycle or 0) > 0:
        cs["seen"] = dict(old.get("seen") or {})
        if old.get("pending"): cs["pending"] = dict(old["pending"])
    return {"current_wave": 1, "total_waves": total_waves, "cursor_state": cs,
            "provider_state": {}, "accepted_count": 0, "drop_reasons": {}, "stop_reason": None}

def remember(cp, name, seen):
    cp["cursor_state"].setdefault("seen", {})[name] = sorted(seen)[-SEEN_CAP:] if not isinstance(seen, list) else seen[-SEEN_CAP:]

def set_pending(cp, name, cands):
    keep = [{k: str(c.get(k) or "")[:300] for k in ("root", "city", "link", "src", "phone") if k in ("root", "city", "link") or c.get(k)}
            for c in (cands or []) if isinstance(c, dict) and c.get("root")]           # F15: source + OSM phone survive the carry
    cp["cursor_state"].setdefault("pending", {})[name] = keep[:PENDING_CAP]

def pending_for(cp, name):
    return list((cp.get("cursor_state") or {}).get("pending", {}).get(name) or [])

def seen_for(cp, name):
    return set((cp.get("cursor_state") or {}).get("seen", {}).get(name) or ())

def _mkey(tid, cid): return f"sig:wave:{tid}:{cid}"

def mirror(redis, tid, cid, cp):
    """Counters only (no cursor, no hosts): wave x of y, accepted, stop reason."""
    if redis is None: return
    doc = {k: cp.get(k) for k in ("current_wave", "total_waves", "accepted_count", "stop_reason")}
    try: redis.set(_mkey(tid, cid), json.dumps(doc), ex=MIRROR_TTL)
    except Exception: pass

def load(c, cid):
    """Checkpoint row for this campaign (inside a tenant transaction) or None."""
    r = c.execute("""SELECT current_wave, total_waves, cursor_state, provider_state, accepted_count, drop_reasons, stop_reason
                     FROM campaign_wave_checkpoints WHERE campaign_id = %s""", (cid,)).fetchone()
    return dict(r) if r else None

def save(c, tid, cid, cp):
    """Upsert the checkpoint (inside a tenant transaction). Idempotent."""
    c.execute("""INSERT INTO campaign_wave_checkpoints (tenant_id, campaign_id, current_wave, total_waves, cursor_state, provider_state,
                                                       accepted_count, drop_reasons, stop_reason, updated_at)
                 VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s::jsonb, %s, now())
                 ON CONFLICT (tenant_id, campaign_id) DO UPDATE SET current_wave = EXCLUDED.current_wave, total_waves = EXCLUDED.total_waves,
                   cursor_state = EXCLUDED.cursor_state, provider_state = EXCLUDED.provider_state, accepted_count = EXCLUDED.accepted_count,
                   drop_reasons = EXCLUDED.drop_reasons, stop_reason = EXCLUDED.stop_reason, updated_at = now()""",
              (tid, cid, cp["current_wave"], cp["total_waves"], json.dumps(cp["cursor_state"]), json.dumps(cp["provider_state"]),
               int(cp["accepted_count"]), json.dumps(cp["drop_reasons"]), cp.get("stop_reason")))

def note_provider(cp, name, provider, accepted_delta, seconds):
    """Per-provider counters for the UI badge and the final report."""
    if not provider: return
    st = cp["provider_state"].setdefault(provider, {"bursts": 0, "accepted": 0, "seconds": 0})
    st["bursts"] += 1; st["accepted"] += int(accepted_delta); st["seconds"] += int(seconds)
    st["last_connector"] = name; st["at"] = int(time.time())

def note_waterfall(cp, stats):
    """Add one burst's per-provider waterfall counters (calls / posts / fails / last status) to the checkpoint. Counts only."""
    for prov, st in (stats or {}).items():
        agg = cp["provider_state"].setdefault("waterfall", {}).setdefault(str(prov)[:24], {"calls": 0, "posts": 0, "fails": 0, "last": None})
        for k in ("calls", "posts", "fails"): agg[k] += int(st.get(k) or 0)
        agg["last"] = st.get("last")

def note_funnel(cp, by):
    """Add one burst's per-provider judge outcomes ({provider: {reason: n}}) to the checkpoint, so the progress doc keeps WHY each provider's
    posts were dropped after the run ends. Fixed reason codes and counts only."""
    for prov, reasons in (by or {}).items():
        agg = cp["provider_state"].setdefault("funnel", {}).setdefault(str(prov)[:24], {})
        for why, n in (reasons or {}).items(): agg[str(why)[:24]] = agg.get(str(why)[:24], 0) + int(n or 0)

def provider_badges(cp):
    """{provider: {posts, fails, last[, reasons]}} for the live runner badges: the waterfall counters (counts and status codes only) plus the
    per-provider judge outcomes when the connector reported them."""
    ps = cp.get("provider_state", {}) or {}
    out = {k: {"posts": int(v.get("posts", 0)), "fails": int(v.get("fails", 0)), "last": v.get("last")} for k, v in (ps.get("waterfall") or {}).items()}
    for k, r in (ps.get("funnel") or {}).items(): out.setdefault(k, {"posts": 0, "fails": 0, "last": None})["reasons"] = dict(r)
    return out
