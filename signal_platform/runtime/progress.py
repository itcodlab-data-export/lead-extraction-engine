"""Live run progress (Upstash Redis, tiny JSON per run). Written by the worker at milestones, read by GET /v1/runs/{id}/progress.
Zero PII: only stage names, counters, elapsed seconds and short event lines. Redis down / absent => silently no progress (never
breaks a run). Keys expire after 6h so idle usage is zero."""
import json, time

TTL = 6 * 3600
STAGES = ("Queued", "Discovering Queries", "Filtering Geo & Directories", "Crawling Sites & Contacts", "Scoring Intent & Saving", "Completed", "Failed")
FUNNEL = ("candidates_found", "filtered_out", "sites_crawled", "contacts_found", "leads_accepted", "leads_rejected")
DROPS = ("serper_quota", "off_geo", "broker_spam", "directory_domain", "competitor", "suppressed_domain", "invalid_mx", "no_contact",
         "duplicate", "low_score", "crawl_timeout", "off_industry")          # why a candidate was not saved: fixed keys, counts only (zero PII)
REASON = {"SUPPRESSED_DOMAIN": "suppressed_domain", "BLOCKLISTED": "suppressed_domain", "NOT_MY_BUYER": "suppressed_domain",
          "DUPLICATE_SIGNAL": "duplicate", "DUPLICATE_ITEM": "duplicate", "RESIGNAL_DISABLED": "duplicate", "STALE_SIGNAL": "duplicate",
          "RESIGNAL_TOO_SOON": "duplicate", "INDUSTRY_LOCKED": "duplicate", "COMPANY_LOCKED": "duplicate", "NO_CONTACT": "no_contact",
          "MISSING_EMAIL": "no_contact", "MISSING_PHONE": "no_contact", "MISSING_WEBSITE": "no_contact", "NO_IDENTIFIER": "no_contact",
          "ICP_MISMATCH": "low_score", "LEARNED_SCRAP": "suppressed_domain",
          "GEO": "off_geo", "ORIGIN": "no_contact"}            # settlement rejection code -> drop reason (runner + GET /v1/runs fallback)
HB_TTL = 90                                                  # worker heartbeat: missing while the campaign is live = stalled run

def _k(tid, cid): return f"sig:run:{tid}:{cid}"
def _active(tid): return f"sig:active:{tid}"
def _hb(tid, cid): return f"sig:hb:{tid}:{cid}"

class Tracker:
    """One per run. `update()` is rate-limited to one Redis write per `min_gap` seconds unless `force`."""
    def __init__(self, redis, tid, cid, target, min_gap=2.0):
        self.r, self.tid, self.cid, self.target, self.gap = redis, str(tid), str(cid), max(1, int(target or 1)), min_gap
        self.t0, self.last, self.events, self.feed_drops = time.time(), 0.0, [], {}   # feed_drops: live counts of the running round
        self.carry = {"candidates": 0, "crawled": 0, "contacts": 0, "filtered_out": 0}   # funnel totals of finished discovery rounds
        self.s = {"status": "RUNNING", "progress_pct": 0, "current_stage": "Queued", "current_step_detail": "", "funnel": dict.fromkeys(FUNNEL, 0),
                  "drop_reasons": dict.fromkeys(DROPS, 0)}

    def drop(self, key, n=1):
        if key in DROPS and n: self.s["drop_reasons"][key] += int(n)

    def drops(self):
        return {k: v + int(self.feed_drops.get(k, 0)) for k, v in self.s["drop_reasons"].items()}

    def event(self, text):
        self.events = (self.events + [{"at": time.strftime("%H:%M:%S", time.gmtime()), "text": text[:140]}])[-10:]

    def update(self, stage=None, detail=None, status=None, pct=None, force=False, **funnel):
        if stage and stage != self.s["current_stage"]: self.event(stage + (": " + detail if detail else ""))
        if stage: self.s["current_stage"] = stage
        if detail is not None: self.s["current_step_detail"] = detail[:160]
        if status: self.s["status"] = status
        self.s["funnel"].update({k: int(v) for k, v in funnel.items() if k in FUNNEL})
        if pct is None:
            f = self.s["funnel"]; pct = max(self.s["progress_pct"], min(95, int(60 * f["leads_accepted"] / self.target + 30 * min(1, f["sites_crawled"] / max(1, f["candidates_found"])) + 5)))
        self.s["progress_pct"] = min(100, int(pct))
        now = time.time()
        if force or now - self.last >= self.gap: self._write(now)

    def _write(self, now):
        if self.r is None: return
        self.last = now
        doc = {**self.s, "drop_reasons": self.drops(), "run_id": self.cid, "elapsed_seconds": int(now - self.t0), "events": self.events}
        try:
            p = self.r.pipeline(); p.set(_k(self.tid, self.cid), json.dumps(doc), ex=TTL)
            p.set(_hb(self.tid, self.cid), "1", ex=HB_TTL) if self.s["status"] in ("QUEUED", "RUNNING") else p.delete(_hb(self.tid, self.cid))
            p.set(_active(self.tid), self.cid, ex=TTL) if self.s["status"] in ("QUEUED", "RUNNING") else p.delete(_active(self.tid))
            p.execute()
        except Exception:
            pass

    def finish(self, ok):
        self.update("Completed" if ok else "Failed", "Run finished" if ok else "Run failed", "SUCCEEDED" if ok else "FAILED", pct=100 if ok else None, force=True)

def read(redis, tid, cid):
    """Stored progress doc or None."""
    try: raw = redis.get(_k(tid, cid)) if redis is not None else None
    except Exception: return None
    return json.loads(raw) if raw else None

def alive(redis, tid, cid):
    """True / False from the heartbeat key; None when Redis is absent or down (unknown, never reported as stalled)."""
    try: return bool(redis.get(_hb(tid, cid))) if redis is not None else None
    except Exception: return None

def active(redis, tid):
    try: cid = redis.get(_active(tid)) if redis is not None else None
    except Exception: return None
    return cid or None
