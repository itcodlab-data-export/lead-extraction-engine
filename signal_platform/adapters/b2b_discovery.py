"""Universal ₹0 B2B Business Discovery connector (`b2b_business_discovery`). Works for ANY client ICP (offering, buyer segments,
keywords, locations) with no paid key: Candidates come from Serper intent queries (key) or public search engines / OSM (fallback); every one is
enriched on its own website and kept only if b2b_intent.judge passes (buyer segment + buying trigger + country proof + contact). Output = legacy-style signal dicts carrying a real `contact` (email / phone / website) read from public
sources; nothing is invented. Pure orchestration: HTTP lives in b2b_http, parsing in b2b_osm / b2b_web."""
import collections, logging, re, time
from concurrent.futures import ThreadPoolExecutor
from signal_platform.adapters import b2b_outreach as outreach, b2b_geo as geo, b2b_http as http, b2b_intent as intent, b2b_news as news, b2b_osm as osm, b2b_queries as bq, b2b_search as search, b2b_serper as serper, b2b_tavily as tavily, b2b_web as web, lead_quality as lq

NAME = "b2b_business_discovery"
log = logging.getLogger("signal.b2b")

SUFFIX = ("contact", "email", "enquiry")

def _queries(icp):
    cities = osm.cities(icp)[:4] or [(icp.get("target_locations") or [""])[0]]
    parts = [p.strip() for seg in (icp.get("target_buyer_segments") or []) for p in re.split(r"[/&,;]", seg) if len(p.strip()) > 3]
    terms = parts[:8] or list(icp.get("target_keywords") or [])[:4]
    return [(f"{t} {c} {SUFFIX[(i + j) % 3]}".strip(), c) for i, t in enumerate(terms) for j, c in enumerate(cities)][:32]

ENGINE_QUERIES = 32

def _engine_queries(icp, rnd=0, limit=ENGINE_QUERIES):
    """Each burst: the next `limit` unused search queries of the full F11 query space (every place, segment and template).
    Regression (F12): the free path asked the same 32 queries (4 places x 3 suffixes) in every burst and only met sites already read."""
    pool = [(q, city) for kind, q, city, _seg in bq.build(icp, cap=10_000) if kind in ("search", "places")]
    return [pool[(rnd * limit + j) % len(pool)] for j in range(min(limit, len(pool)))] if pool else _queries(icp)

def _engines(icp, s, cc, ok, workers, rnd=0):
    """Fallback without SERPER_API_KEY: geo-locked public search engines (results still pass the full intent gate)."""
    qs, out, seen = _engine_queries(icp, rnd), [], set()
    with ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(qs), workers):
            if not ok(): break
            for (q, city), urls in zip(qs[i:i + workers], ex.map(lambda qc: search.search(s, qc[0], cc) if ok() else [], qs[i:i + workers])):
                for r in urls:
                    if web.domain(r) not in seen: seen.add(web.domain(r)); out.append({"root": r, "city": city, "seg": "", "snippet": "", "link": r})
    return out

def _osm(icp, s, ok):
    out = []
    for b in osm.search(icp, s, ok):
        if b["website"].startswith("http"): out.append({"root": b["website"].rstrip("/"), "city": b["city"], "seg": "", "snippet": "", "link": b["website"], "phone": b["phone"]})
    return out

def _signal(name, c, got, r):
    seg = r["segment"]
    return {"source_platform": NAME, "source_url": got["website"], "company": name, "country": "INDIA", "people": [],
            "signal": f"{name} - {seg} in {c['city']} | intent: {r['type']} - {r['snippet']}", "evidence": c.get("link") or got["website"],
            "domain_hint": web.domain(got["website"]), "contact": {"email": r["email"], "phone": r["phone"], "website": got["website"]},
            "intent_signal_type": r["type"], "evidence_snippet": r["snippet"], "intent_score": r["score"], "segment": seg,
            "place_text": f"{c.get('addr') or ''} {r.get('text') or ''}"[:30000].lower(),   # first-party words only: runner proves state / city from them
            "outreach": {**outreach.build(r["icp"], name, seg, r["type"], r["snippet"], r["text"], got["website"], c.get("city", "")),
                         "niche_terms": list(r.get("niche") or [])}}

class Feed:
    """Thread-safe hand-off of accepted signals + live funnel counters from the discovery thread to the runner (incremental save)."""
    def __init__(self):
        import queue; self.q, self.done, self.cancel = queue.Queue(), False, False
        self.stats = {"candidates": 0, "fresh": 0, "crawled": 0, "contacts": 0, "filtered_out": 0, "accepted": 0, "stage": "Discovering Queries", "provider": "",
                      "drops": collections.Counter()}   # drop reason -> count (runtime/progress.DROPS keys only)
    def put(self, sig): self.q.put(sig); self.stats["accepted"] += 1

def _one(s, c, cc, icp, ok, seen, feed, left=None):
    """Crawl + judge ONE candidate; returns its signal or None. Counters (and the drop reason) update as it goes. A site is remembered in `seen`
    only once it was really read; one the burst budget cut off goes to `left` (crawled first next burst) instead of being lost."""
    def drop(reason):
        if feed: feed.stats["filtered_out"] += 1; feed.stats["drops"][reason] += 1
    got = web.contacts(s, c["root"]) if ok() else None
    if not got or (not got.get("pages", 1) and not ok()):         # budget reached / cancelled before or during the read: not a drop, not seen
        if left is not None: left.append(c)
        return None
    seen.add(web.domain(c["root"]))
    if feed: feed.stats["crawled"] += 1
    if not got.get("pages", 1): return drop("crawl_timeout")       # no page of the site answered (timeout, error, breaker open)
    if not (got["email"] or got["phone"] or c.get("phone")): return drop("invalid_mx" if got.get("mx_dropped") else "no_contact")
    if feed: feed.stats["contacts"] += 1
    name = (got["name"] or re.split(r"\s[|\-–:]\s", got["title"])[0]).strip()
    if not name or web.LISTY.search(got["title"]): return drop("directory_domain")
    why = []
    r = intent.judge(icp, cc, c, got, why)
    q = lq.b2b(r.get("seg_pts", 0), r.get("tr_pts", 0), r["email"], r["phone"], got.get("website")) if r else None
    if not q: return drop(why[0] if why else "low_score")
    return {**_signal(name, c, got, r), "quality": q}

def _judge(icp, cc, cands, s, ok, seen, cap, workers, feed=None, left=None):
    """Crawl candidates in parallel batches. Domains are deduped against `seen` BEFORE crawling but added to `seen` only AFTER a real read
    (regression: marking all of them seen up front lost every site the burst deadline cut off). Uncrawled ones go to `left`."""
    out, st = [], {"roots": len(cands), "contact": 0}
    if feed: feed.stats["stage"] = "Crawling Sites & Contacts"
    uniq, once = [], set(seen)
    for c in cands:
        if web.domain(c["root"]) not in once: once.add(web.domain(c["root"])); uniq.append(c)
    cands = uniq
    with ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(cands), workers * 2):
            if not ok() or len(out) >= cap:
                if left is not None and len(out) < cap: left.extend(cands[i:])
                break
            batch = cands[i:i + workers * 2]
            for c, sig in zip(batch, ex.map(lambda c: _one(s, c, cc, icp, ok, seen, feed, left), batch)):
                if sig and len(out) < cap:
                    out.append(sig)
                    if feed: feed.put(sig)                        # saved by the runner right now, not at the end
    if feed: st["contact"] = feed.stats["contacts"]
    log.warning("b2b web: sites_found=%d with_contact=%d kept=%d", st["roots"], st["contact"], len(out))
    return out

def fetch(icp, deadline, s=None, workers=14, sink=None, rnd=0, skip=()):
    """Returns intent-verified signal dicts for real buyers (each with a public contact). Never raises; stops at `deadline` (epoch secs).
    With `sink` (a Feed) every accepted signal is also pushed immediately so the runner can save it batch-by-batch."""
    from signal_platform.packs import registry
    s, icp = s or http.session(), registry.apply(icp or {})                # industry pack: default segments / keywords when the brief has none
    ok = lambda: time.time() < deadline and not (sink and sink.cancel)
    s.deadline, cc = deadline, geo.country(icp)
    cap, sigs, seen = max(60, 3 * int(icp.get("target_lead_count") or 20)), [], (skip if isinstance(skip, set) else set(skip))
    allow = set(icp.get("_providers") or ())                     # wave plan: only these providers this burst (empty = all)
    use = lambda p: not allow or p in allow
    left = []                                                    # sites this burst could not reach in time: the next burst reads them first
    if sink: sink.stats["pending"] = left
    try:
        carry = [c for c in (icp.get("_pending") or []) if isinstance(c, dict) and str(c.get("root", "")).startswith("http")]
        known = set(seen) | {web.domain(c["root"]) for c in carry}       # carried sites were counted in the burst that found them
        def count(cs):                                                    # funnel counts each NEW site once (no carried / duplicate recount)
            if not sink: return
            fresh = {web.domain(c["root"]) for c in cs if c.get("root")} - known
            known.update(fresh); sink.stats["candidates"] += len(fresh); sink.stats["fresh"] = sink.stats.get("fresh", 0) + len(fresh)
        if carry:
            sigs += _judge(icp, cc, carry, s, ok, seen, cap, workers, sink, left)
        if not ok() or len(sigs) >= cap: return sigs[:cap]
        paid = serper.candidates(icp, s, cc, ok, 12, rnd) if use("serper") else []
        via = "serper" if paid else ""
        if not paid and use("serper") and ok():                       # Serper spent / absent: Tavily free tier, capped per burst
            paid = tavily.candidates(icp, s, cc, ok, rnd); via = "tavily" if paid else ""
        if sink: sink.stats["provider"] = via or ("direct_free_feeds" if use("ddg") else "+".join(sorted(allow)))
        cands = paid or (_engines(icp, s, cc, ok, workers, rnd) if use("ddg") else [])
        count(cands)
        log.warning("b2b candidates=%d provider=%s", len(cands), via or "direct_free_feeds")
        sigs += _judge(icp, cc, cands, s, ok, seen, cap - len(sigs), workers, sink, left)
        if len(sigs) < cap and ok() and not paid and use("news_rss"):   # Rs 0: companies named in fresh trigger news (new branch, launch, ...)
            extra = news.candidates(icp, s, cc, ok)
            count(extra)
            sigs += _judge(icp, cc, extra, s, ok, seen, cap - len(sigs), workers, sink, left)
        if len(sigs) < cap and ok() and use("osm"):
            extra = _osm(icp, s, ok)
            count(extra)
            sigs += _judge(icp, cc, extra, s, ok, seen, cap - len(sigs), workers, sink, left)
    except Exception:
        pass
    finally:
        if sink: sink.done = True
    log.warning("b2b discovery: %d signals", len(sigs))
    return sigs[:cap]
