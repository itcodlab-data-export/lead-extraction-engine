"""`b2c_public_intent`: public buyer-intent listening for B2C campaigns (any niche / city). Finds people who PUBLICLY asked a buying question
(forums, Q&A, social posts, public feeds), keeps only fresh, in-geo, real-buyer posts and returns one Signal per thread with outreach intelligence.
Actionable channel = reply on the public thread or message the self-published public handle. It never logs in, never reads private groups or broker
databases, and never extracts or guesses a consumer's private email or phone. Pure orchestration: wording in lexicon, scoring in score, I/O in serper / engines / reddit."""
import collections, datetime as dt, logging, time
from concurrent.futures import ThreadPoolExecutor
from signal_platform.adapters import b2b_http as http
from signal_platform.adapters import provider_waterfall as pw, search_quota as quota
from signal_platform.connectors.b2c_public_intent import classify, dates, engines, extra_search, news, platforms, profile, queries, reddit, serper, signal, youtube
from signal_platform.connectors.b2c_public_intent.profile import NAME

log = logging.getLogger("signal.b2c")
HARD = ("portal", "video", "uploader", "seller", "offgeo", "stale")   # rejected before the buyer-intent / score check
ENGINE_QUERIES = 24                                     # polite cap on keyless public-search queries per round
DROP_MAP = {"portal": "broker_spam", "video": "broker_spam", "uploader": "broker_spam", "seller": "broker_spam", "offgeo": "off_geo",
            "stale": "low_score", "generic": "low_score", "no_intent": "low_score", "low_score": "low_score"}                    # classify rejection -> runtime/progress.DROPS key

def _age(p, now):
    return dates.age_days(p["date"], now) if p.get("date") else (p["cap_days"] * 0.6 if p.get("cap_days") else 400.0)

def _collect(s, prof, cc, rnd, ok, workers, sink, allow=()):
    """Waterfall: Serper (freshest tier first) -> DuckDuckGo -> Brave / Tavily (only with a key) -> Google News RSS; then the community miners
    (Reddit threads + their comments, YouTube comments via the official API when a key exists). 402 / 429 / timeout moves to the next provider."""
    items, posts, use = queries.build(prof, rnd, 36), [], (lambda p: not allow or p in allow)   # allow: wave plan providers
    stats = sink.stats.setdefault("waterfall", {}) if sink else {}
    wf = pw.Waterfall([("serper", None)], stats)
    for tbs in (serper.TIERS if use("serper") and serper.key() else ()):            # freshest first: past 30 days, then past 12 months
        if not ok() or not items or "serper" in wf.down: break
        code, res = serper.search_status(s, items[0][0], cc, tbs)      # one probe first: a spent key costs one request, not one per query
        if wf.record("serper", code, len(res)): break
        posts += res
        with ThreadPoolExecutor(workers) as ex:
            for code, res in ex.map(lambda it: serper.search_status(s, it[0], cc, tbs) if ok() and "serper" not in wf.down else (200, []), items[1:]):
                wf.record("serper", code, len(res)); posts += res
        if sink: sink.stats["candidates"] = len(posts)
    if not posts and ok():                                                          # Serper gave nothing (no key, quota spent, API error)
        log.warning("b2c serper empty (%s): free / keyed fallbacks", "SERPER_QUOTA_EXHAUSTED" if quota.exhausted() else "no results")
        fall = pw.Waterfall([("ddg", (lambda q: (200, engines.search_posts(s, q, cc))) if use("ddg") else None),
                             ("brave", extra_search.brave(s) if use("ddg") else None), ("tavily", extra_search.tavily(s) if use("ddg") else None)], stats)
        with ThreadPoolExecutor(min(workers, 4)) as ex:
            for _n, res in ex.map(lambda it: fall.search(it[0]) if ok() and fall.live() else (None, []), items[:ENGINE_QUERIES]): posts += res
        if sink: sink.stats["candidates"] = len(posts)
        if ok() and use("news_rss"):
            got = news.collect(s, prof, ok); wf.record("news_rss", 200, len(got)); posts += got
    if ok() and use("reddit"):
        got = reddit.collect(s, prof, rnd, ok); wf.record("reddit", 200, len(got)); posts += got
    if ok() and use("reddit"):
        got = reddit.comments(s, posts, ok); wf.record("reddit_comments", 200, len(got)); posts += got
    if ok() and use("reddit") and youtube.key():                                    # same community wave; official API only
        code, got = youtube.collect(s, prof, rnd, ok); wf.record("youtube", code or 0, len(got)); posts += got
    if sink:
        used = [n for n, st in stats.items() if st["posts"]]
        sink.stats["provider"] = "+".join(used) if used else ("direct_free_feeds" if use("ddg") or use("news_rss") else "reddit")
    best = {}
    for p in posts:                                      # one entry per thread / comment: keep the one with a real date
        k = platforms.canon(p["url"])
        if k not in best or (p.get("date") and not best[k].get("date")): best[k] = p
    return list(best.values())

def fetch(icp, deadline, s=None, workers=10, sink=None, rnd=0, skip=()):
    """Signals for real public buyers, freshest first. Never raises; stops at `deadline`; with `sink` (a Feed) each kept lead is pushed at once."""
    icp, s = icp or {}, s or http.session()
    s.deadline = deadline
    ok = lambda: time.time() < deadline and not (sink and sink.cancel)
    prof, seen, sigs, n = profile.build(icp), (skip if isinstance(skip, set) else set(skip)), [], collections.Counter()
    cap, now = max(60, 3 * int(icp.get("target_lead_count") or 20)), dt.datetime.now(dates.UTC)
    try:
        if not serper.key(): log.warning("SERPER_API_KEY_MISSING: b2c_public_intent uses public feeds only")
        if sink: sink.stats["stage"] = "Filtering Geo & Directories"
        posts = sorted(_collect(s, prof, prof["country"], rnd, ok, workers, sink, set(icp.get("_providers") or ())), key=lambda p: _age(p, now))
        if sink: sink.stats.update(candidates=len(posts), stage="Scoring Intent & Saving")
        for p in posts:
            if not ok() or len(sigs) >= cap: break
            c = platforms.canon(p["url"])
            if c in seen: continue
            seen.add(c)
            why, lead = classify.judge(prof, p, now)
            n[why] += 1
            if sink:
                sink.stats["crawled"] += 1; sink.stats["contacts"] += why not in HARD; sink.stats["filtered_out"] += why != "ok"
                if why in DROP_MAP and "drops" in sink.stats: sink.stats["drops"][DROP_MAP[why]] += 1
            if lead:
                sigs.append(signal.build(prof, lead, icp))
                if sink: sink.put(sigs[-1])
    except Exception as e:
        log.warning("b2c discovery stopped: %s", type(e).__name__)
    finally:
        if sink: sink.done = True
    log.warning("b2c funnel: candidates=%d portal=%d seller=%d offgeo=%d stale=%d no_intent=%d low_score=%d accepted=%d", sum(n.values()), n["portal"], n["seller"],
                n["offgeo"], n["stale"], n["no_intent"], n["low_score"], n["ok"])
    return sigs[:cap]
