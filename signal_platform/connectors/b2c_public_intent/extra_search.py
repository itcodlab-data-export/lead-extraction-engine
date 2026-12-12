"""Optional keyed search providers for the waterfall: Brave Search API and Tavily. Each is used ONLY when its key exists in the environment
(BRAVE_API_KEY / TAVILY_API_KEY); without a key the provider is absent, not an error. Keys are read from the environment only and never logged.
Every result URL must pass the SSRF guard; nothing is fetched from result URLs here. Free tiers only: no plan is ever bought."""
import json, os
from urllib.parse import quote_plus
from signal_platform.adapters import b2b_http as http
from signal_platform.connectors.b2c_public_intent import guard, outreach as ou, platforms

BRAVE = "https://api.search.brave.com/res/v1/web/search?q={q}&count=10&freshness=py"
TAVILY = "https://api.tavily.com/search"

def _post(url, title, snippet):
    return {"url": url, "title": ou.clean(title), "snippet": ou.clean(snippet)[:600], "date": None, "cap_days": 365, "handle": platforms.handle(url)}

def brave_key(): return os.environ.get("BRAVE_API_KEY", "").strip()
def tavily_key(): return os.environ.get("TAVILY_API_KEY", "").strip()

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

def brave(s):
    if not brave_key(): return None
    def run(q):
        code, txt = http.request_status(s, "GET", BRAVE.format(q=quote_plus(q)), headers={"X-Subscription-Token": brave_key(), "Accept": "application/json"}, timeout=8)
        return code, parse_brave(txt) if code == 200 else []
    return run

def tavily(s):
    if not tavily_key(): return None
    def run(q):
        body = json.dumps({"api_key": tavily_key(), "query": q, "max_results": 10, "search_depth": "basic"})
        code, txt = http.post_status(s, TAVILY, headers={"Content-Type": "application/json"}, data=body, timeout=8)
        return code, parse_tavily(txt) if code == 200 else []
    return run
