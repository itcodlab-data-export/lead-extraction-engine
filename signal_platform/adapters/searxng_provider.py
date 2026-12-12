"""Self-hosted SearXNG metasearch (Rs 0, no per-query bill) as a search provider for the waterfall. Used ONLY when SEARXNG_BASE_URL is set
(e.g. the itcod-worker VM, see signal_platform/deploy_searxng/). Requests go ONLY to that one configured host: the URL is built here from the validated base, never
from a result or a query, and b2b_http still SSRF-pins every request (private / loopback / metadata addresses are refused). Timeout <= 6 s.
An optional shared token (SEARXNG_TOKEN) is sent as X-Signal-Token so the instance can refuse anyone else; it is never logged.
Only result URL, title and snippet are kept; nothing is fetched from result URLs here."""
import json, os
from urllib.parse import urlencode, urlsplit
from signal_platform.adapters import b2b_http as http

TIMEOUT = 6

def base():
    """The validated base URL ('https://host[:port]') or '' when unset / unsafe (userinfo, query, fragment, odd scheme)."""
    raw = os.environ.get("SEARXNG_BASE_URL", "").strip().rstrip("/")
    if not raw: return ""
    try:
        u = urlsplit(raw)
        port = u.port
    except ValueError:
        return ""
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query or u.fragment: return ""
    if port is not None and not (0 < port < 65536): return ""
    return f"{u.scheme}://{u.netloc}{u.path.rstrip('/')}"

def host():
    b = base()
    return urlsplit(b).hostname if b else ""

def url_for(q, lang="en", time_range="year"):
    return f"{base()}/search?" + urlencode({"q": q, "format": "json", "language": lang, "time_range": time_range, "safesearch": 1})

def allowed(url):
    """True only for a request to the configured SearXNG host (scheme, host and port all match)."""
    b = base()
    if not b: return False
    try:
        a, t = urlsplit(url), urlsplit(b)
        return (a.scheme, a.hostname, a.port) == (t.scheme, t.hostname, t.port) and a.path == t.path + "/search"
    except ValueError:
        return False

def parse(txt):
    """SearXNG JSON -> [{url, title, snippet, date}] (http(s) results only); [] for anything malformed."""
    try:
        res = json.loads(txt or "{}").get("results") or []
    except (ValueError, AttributeError):
        return []
    out = []
    for r in res if isinstance(res, list) else []:
        if not isinstance(r, dict) or not str(r.get("url", "")).startswith(("http://", "https://")): continue
        out.append({"url": r["url"], "title": str(r.get("title") or "")[:300], "snippet": str(r.get("content") or "")[:600],
                    "date": r.get("publishedDate") or None})
    return out

def search_status(s, q, lang="en"):
    """(status, results) for one query. (None, []) when not configured; a refused or failed request returns its status (0 = network)."""
    if not base(): return None, []
    u = url_for(q, lang)
    if not allowed(u): return 0, []
    tok = os.environ.get("SEARXNG_TOKEN", "").strip()
    code, txt = http.request_status(s, "GET", u, headers={"Accept": "application/json", **({"X-Signal-Token": tok} if tok else {})}, timeout=TIMEOUT)
    return code, parse(txt) if code == 200 else []
