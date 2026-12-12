"""Optional keyed search providers for the waterfall: Brave Search API and Tavily. Each is used ONLY when its key exists in the environment
(BRAVE_API_KEYS / BRAVE_API_KEY, TAVILY_API_KEYS / TAVILY_API_KEY, via the key pool); without a key the provider is absent, not an error. A spent key
rests and the next key answers. Keys are read from the environment only and never logged.
Every result URL must pass the SSRF guard; nothing is fetched from result URLs here. Free tiers only: no plan is ever bought."""
import json
from urllib.parse import quote_plus
from signal_platform.adapters import b2b_http as http, provider_pool as kp, searxng_provider as sx
from signal_platform.connectors.b2c_public_intent import guard, outreach as ou, platforms

BRAVE = "https://api.search.brave.com/res/v1/web/search?q={q}&count=10&freshness=py"
TAVILY = "https://api.tavily.com/search"

def _post(url, title, snippet):
    return {"url": url, "title": ou.clean(title), "snippet": ou.clean(snippet)[:600], "date": None, "cap_days": 365, "handle": platforms.handle(url)}

def brave_key(): return kp.pool("brave").get()
def tavily_key(): return kp.pool("tavily").get()

def parse_brave(txt):
    try:
        res = (json.loads(txt or "{}").get("web") or {}).get("results") or []
    except (ValueError, AttributeError):
        return []
    return [_post(r.get("url", ""), r.get("title"), r.get("description")) for r in res
            if isinstance(r, dict) and str(r.get("url", "")).startswith("http") and guard.listing_url(r["url"])]

def parse_tavily(txt):
    try:
        res = json.loads(txt or "{}").get("results") or []
    except (ValueError, AttributeError):
        return []
    return [_post(r.get("url", ""), r.get("title"), r.get("content")) for r in res
            if isinstance(r, dict) and str(r.get("url", "")).startswith("http") and guard.listing_url(r["url"])]

def split_site(q):
    """'site:reddit.com/r/nagpur plot budget' -> ('reddit.com', 'nagpur plot budget'): Tavily scopes by include_domains, not the site: operator."""
    head, _, rest = (q or "").partition(" ")
    if not head.startswith("site:"): return None, q
    host, _, path = head[5:].partition("/")
    extra = path.rsplit("/", 1)[-1] if path else ""
    return host.lower() or None, " ".join(x for x in (extra, rest) if x)

def brave(s):
    if not brave_key(): return None
    def run(q):
        code, txt = kp.call("brave", lambda k: http.request_status(s, "GET", BRAVE.format(q=quote_plus(q)), headers={"X-Subscription-Token": k, "Accept": "application/json"}, timeout=8))
        return code, parse_brave(txt) if code == 200 else []
    return run

def tavily(s):
    if not tavily_key(): return None
    def run(q):
        dom, text = split_site(q)
        body = lambda k: json.dumps({"api_key": k, "query": text, "max_results": 10, "search_depth": "basic", "time_range": "year",
                                     **({"include_domains": [dom]} if dom else {})})
        code, txt = kp.call("tavily", lambda k: http.post_status(s, TAVILY, headers={"Content-Type": "application/json"}, data=body(k), timeout=8))
        return code, parse_tavily(txt) if code == 200 else []
    return run

def searxng(s):
    """Self-hosted SearXNG (SEARXNG_BASE_URL) as a search provider: run(q) -> (status, posts); None when not configured."""
    if not sx.base(): return None
    def run(q):
        code, res = sx.search_status(s, q)
        return code or 0, [_post(r["url"], r["title"], r["snippet"]) for r in res if guard.listing_url(r["url"])]
    return run
