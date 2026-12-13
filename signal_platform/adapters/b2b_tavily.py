"""Tavily as the B2B keyed-search fallback when Serper gives nothing (quota spent / no key). Free tier only: at most QUERIES
basic searches (1 credit each) per burst, search-kind intent queries from the campaign's own brief. TAVILY_API_KEY(S) is read from
the environment through the key pool and never logged; without a key this returns [] and discovery keeps its free feeds."""
import json, logging
from signal_platform.adapters import b2b_http as http, b2b_queries as queries, b2b_serper as serper, b2b_web as web, provider_pool as kp

URL = "https://api.tavily.com/search"
QUERIES = 10
COUNTRY = {"IN": "india", "US": "united states", "GB": "united kingdom", "AE": "united arab emirates", "AU": "australia", "CA": "canada"}
log = logging.getLogger("signal.b2b")

def key(): return kp.pool("tavily").get()

def parse(txt):
    try: res = json.loads(txt or "{}").get("results") or []
    except (ValueError, AttributeError): return []
    return [r for r in res if isinstance(r, dict) and str(r.get("url", "")).startswith("http")]

def search(s, q, cc):
    body = lambda k: json.dumps({"api_key": k, "query": q, "max_results": 10, "search_depth": "basic", "topic": "general",
                                 **({"country": COUNTRY[cc]} if cc in COUNTRY else {})})
    code, txt = kp.call("tavily", lambda k: http.post_status(s, URL, headers={"Content-Type": "application/json"}, data=body(k), timeout=10))
    return code, parse(txt) if code == 200 else []

def candidates(icp, s, cc, ok, rnd=0, limit=QUERIES):
    """Deduplicated [{root, city, seg, snippet, link}] like serper.candidates; [] without a key."""
    if not key(): return []
    pool = [(q, city, seg) for kind, q, city, seg in queries.build(icp, cap=10_000) if kind in ("search", "places")]
    items = [pool[(rnd * limit + j) % len(pool)] for j in range(min(limit, len(pool)))]     # each burst: the next `limit` unused queries
    out, seen = [], set()
    for q, city, seg in items:
        if not ok(): break
        code, res = search(s, q, cc)
        if code != 200 and not kp.pool("tavily").available(): break      # every key spent: stop, one wasted call at most
        for r in res:
            root = serper._root(r["url"], cc)
            if root and web.domain(root) not in seen:
                seen.add(web.domain(root)); out.append({"root": root, "city": city, "seg": seg, "snippet": str(r.get("content") or "")[:300], "link": r["url"]})
    log.warning("b2b tavily: queries=%d candidates=%d", len(items), len(out))
    return out
