"""`b2c_public_intent`: public buyer-intent listening for B2C campaigns (any niche / city). Finds people who PUBLICLY asked a buying question
(forums, Q&A, social posts, public feeds), keeps only fresh, in-geo, real-buyer posts and returns one Signal per thread with outreach intelligence.
Actionable channel = reply on the public thread or message the self-published public handle. It never logs in, never reads private groups or broker
databases, and never extracts or guesses a consumer's private email or phone. Pure orchestration: wording in lexicon, scoring in score, I/O in serper / engines / reddit."""
import collections, datetime as dt, logging, time
from concurrent.futures import ThreadPoolExecutor
from signal_platform.adapters import b2b_http as http
from signal_platform.adapters import provider_waterfall as pw, search_quota as quota
from signal_platform.connectors.b2c_public_intent import classify, containers, dates, engines, extra_search, news, platforms, profile, queries, reddit, serper, signal, youtube
from signal_platform.connectors.b2c_public_intent.profile import NAME
from signal_platform.connectors.b2c_buyer import miners

log = logging.getLogger("signal.b2c")
HARD = ("portal", "video", "uploader", "seller", "offgeo", "stale")   # rejected before the buyer-intent / score check
ENGINE_QUERIES = 24                                     # polite cap on keyless public-search queries per round
DROP_MAP = {"portal": "broker_spam", "video": "broker_spam", "uploader": "broker_spam", "seller": "broker_spam", "offgeo": "off_geo",
            "stale": "low_score", "generic": "low_score", "no_intent": "low_score", "low_score": "low_score"}                    # classify rejection -> runtime/progress.DROPS key

def _age(p, now):
    return dates.age_days(p["date"], now) if p.get("date") else (p["cap_days"] * 0.6 if p.get("cap_days") else 400.0)

FREE_MIN = 30                                            # below this many Serper posts the free / keyed search tier also runs

def _search_tier(s, cc, use):
    """Free / free-tier search providers, keyed ones first (SearXNG self-hosted, Tavily, Brave via key pools), then DuckDuckGo HTML. All get the
    same site:reddit.com / quora / forum scoped queries, so Reddit threads are still found when Reddit blocks this server's IP."""
    if not use("ddg"): return []
    return [("searxng", extra_search.searxng(s)), ("tavily", extra_search.tavily(s)), ("brave", extra_search.brave(s)),
            ("ddg", lambda q: engines.search_status(s, q, cc))]

def _collect(s, prof, cc, rnd, ok, workers, sink, allow=()):
    """Waterfall with REAL statuses: Serper (freshest tier first, key pool) -> SearXNG / Tavily / Brave / DuckDuckGo -> Google News RSS; then the
    community miners (Reddit threads + comments, YouTube comments via the official API key pool). 402 / 403 / 429 / timeout marks a provider down
    for the burst and the next one answers; a blocked provider is recorded with its real code, never as '200, 0 posts'."""
    items, posts, use = queries.build(prof, rnd, 36), [], (lambda p: not allow or p in allow)   # allow: wave plan providers
    stats = sink.stats.setdefault("waterfall", {}) if sink else {}
    wf = pw.Waterfall([("serper", None)], stats)
    for tbs in (serper.TIERS if use("serper") and serper.key() else ()):            # freshest first: past 30 days, then past 12 months
        if not ok() or not items or "serper" in wf.down: break
        code, res = serper.search_status(s, items[0][0], cc, tbs)      # one probe first: a spent key costs one request, not one per query
        if wf.record("serper", code, len(res)): break
        posts += _via(res, "serper")
        with ThreadPoolExecutor(workers) as ex:
            for code, res in ex.map(lambda it: serper.search_status(s, it[0], cc, tbs) if ok() and "serper" not in wf.down else (200, []), items[1:]):
                wf.record("serper", code, len(res)); posts += _via(res, "serper")
        if sink: sink.stats["candidates"] = len(posts)
    if len(posts) < FREE_MIN and ok():                                              # Serper thin or down: the Rs 0 search tier runs too
        if not posts: log.warning("b2c serper empty (%s): free / keyed search tier", "SERPER_QUOTA_EXHAUSTED" if quota.exhausted() else "no results")
        fall = pw.Waterfall(_search_tier(s, cc, use), stats)
        with ThreadPoolExecutor(min(workers, 4)) as ex:
            for _n, res in ex.map(lambda it: fall.search(it[0]) if ok() and fall.live() else (None, []), items[:ENGINE_QUERIES]): posts += _via(res, _n)
        if sink: sink.stats["candidates"] = len(posts)
        if ok() and use("news_rss"):
            code, got = news.collect_status(s, prof, ok)
            if code is not None: wf.record("news_rss", code, len(got)); posts += _via(got, "news_rss")
    if ok() and use("reddit"):
        code, got = reddit.collect_status(s, prof, rnd, ok)
        if code is not None: wf.record("reddit", code, len(got)); posts += _via(got, "reddit")
    if ok() and use("reddit"):
        code, got = reddit.comments_status(s, posts, ok)
        if code is not None: wf.record("reddit_comments", code, len(got)); posts += _via(got, "reddit_comments")
    for name, (code, got) in (miners.collect(s, prof, rnd, posts, ok, use).items() if ok() else ()):    # deeper Reddit pages + forum replies
        if code is not None: wf.record(name, code, len(got)); posts += _via(got, name)
    if ok() and (use("reddit") or use("youtube")) and youtube.key():                # community wave; official API only
        code, got = youtube.collect(s, prof, rnd, ok); wf.record("youtube", code or 0, len(got)); posts += _via(got, "youtube")
    if sink:
        used = [n for n, st in stats.items() if st["posts"]]
        sink.stats["provider"] = "+".join(used) if used else ("direct_free_feeds" if use("ddg") or use("news_rss") else "reddit")
    best = {}
    for p in posts:                                      # one entry per thread / comment: keep the one with a real date
        k = platforms.canon(p["url"])
        if k not in best or (p.get("date") and not best[k].get("date")): best[k] = p
    return list(best.values())

def _via(posts, name):
    """Tag each post with the provider that found it (for the per-provider funnel; counts only, never logged per post)."""
    for p in posts or (): p.setdefault("via", name or "other")
    return posts or []

def funnel_line(by):
    """'youtube:ok=2,offgeo=5 | tavily:no_intent=40': per-provider rejection counts. Provider and reason names are fixed codes, never post text."""
    return " | ".join(f"{v}:" + ",".join(f"{k}={n}" for k, n in sorted(c.items())) for v, c in sorted(by.items())) or "none"

def fetch(icp, deadline, s=None, workers=10, sink=None, rnd=0, skip=()):
    """Signals for real public buyers, freshest first. Never raises; stops at `deadline`; with `sink` (a Feed) each kept lead is pushed at once."""
    icp, s = icp or {}, s or http.session()
    s.deadline = deadline
    ok = lambda: time.time() < deadline and not (sink and sink.cancel)
    prof, seen, sigs, n = profile.build(icp), (skip if isinstance(skip, set) else set(skip)), [], collections.Counter()
    by = collections.defaultdict(collections.Counter)
    cap, now = max(60, 3 * int(icp.get("target_lead_count") or 20)), dt.datetime.now(dates.UTC)
    try:
        if not serper.key(): log.warning("SERPER_API_KEY_MISSING: b2c_public_intent uses public feeds only")
        if sink: sink.stats["stage"] = "Filtering Geo & Directories"
        boxed = []
        if rnd == 0 and (icp.get("container_urls") or icp.get("container_rows")):     # owner-given containers: first burst of the run only
            cst, boxed = containers.collect(s, prof, icp, ok); _via(boxed, "container")
            if sink:
                wf = sink.stats.setdefault("waterfall", {})
                for k, v in cst.items(): wf[f"container_{k}"] = {"calls": v["calls"], "posts": v["posts"], "fails": int(v["last"] not in (200, None)), "last": v["last"]}
        posts = boxed + sorted(_collect(s, prof, prof["country"], rnd, ok, workers, sink, set(icp.get("_providers") or ())), key=lambda p: _age(p, now))
        if sink: sink.stats.update(candidates=len(posts), stage="Scoring Intent & Saving")
        for p in posts:
            if not ok() or len(sigs) >= cap: break
            c = platforms.canon(p["url"])
            if c in seen: continue
            seen.add(c)
            if sink: sink.stats["fresh"] = sink.stats.get("fresh", 0) + 1          # a post no earlier burst read: the runner keeps the wave going
            why, lead = classify.judge(prof, p, now)
            n[why] += 1; by[str(p.get("via") or "other")[:24]][why] += 1
            if sink:
                sink.stats["crawled"] += 1; sink.stats["contacts"] += why not in HARD; sink.stats["filtered_out"] += why != "ok"
                if why in DROP_MAP and "drops" in sink.stats: sink.stats["drops"][DROP_MAP[why]] += 1
            if lead:
                lead["discovery"], lead["sub_niche"] = p.get("discovery") or "DIRECT", prof.get("sub_niche")
                sigs.append(signal.build(prof, lead, icp))
                if sink: sink.put(sigs[-1])
    except Exception as e:
        log.warning("b2c discovery stopped: %s", type(e).__name__)
    finally:
        if sink: sink.done = True
    log.warning("b2c funnel: candidates=%d portal=%d seller=%d offgeo=%d stale=%d no_intent=%d low_score=%d accepted=%d", sum(n.values()), n["portal"], n["seller"],
                n["offgeo"], n["stale"], n["no_intent"], n["low_score"], n["ok"])
    log.warning("b2c funnel by provider: %s", funnel_line(by))
    if sink: sink.stats["funnel_by_provider"] = {k: dict(v) for k, v in by.items()}
    return sigs[:cap]
