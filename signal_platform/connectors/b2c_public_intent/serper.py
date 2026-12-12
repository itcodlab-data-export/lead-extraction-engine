"""Serper.dev /search client for public buyer posts: gl/hl locked to the campaign country, freshness tiers via `tbs` (past 30 days, then past 12 months).
SERPER_API_KEY is read from the environment only and is never logged. Result URLs must pass the SSRF guard; nothing is fetched from them here."""
import json, logging, os
from signal_platform.adapters import b2b_geo as geo, b2b_http as http, search_quota as quota
from signal_platform.connectors.b2c_public_intent import dates, guard, platforms

URL = "https://google.serper.dev/search"
TIERS = {"qdr:m": 30, "qdr:y": 365}
log = logging.getLogger("signal.b2c")

def key():
    return os.environ.get("SERPER_API_KEY", "").strip()

def search(s, q, cc, tbs, page=1):
    """Posts [{url, title, snippet, date, cap_days, handle}] for one query; [] on any failure, without a key, or while the quota is spent."""
    return search_status(s, q, cc, tbs, page)[1]

def search_status(s, q, cc, tbs, page=1):
    """(http status, posts) so the provider waterfall can tell a spent key (402/429) or a timeout (0) from an empty answer."""
    if not key() or quota.exhausted(): return 402, []
    body = {"q": q, "hl": "en", "num": 10, "tbs": tbs, **({"gl": geo.gl(cc)} if geo.gl(cc) else {}), **({"page": page} if page > 1 else {})}
    code, txt = http.post_status(s, URL, headers={"X-API-KEY": key(), "Content-Type": "application/json"}, data=json.dumps(body))
    if quota.note(code, txt) or code != 200: return code, []
    try:
        data = json.loads(txt) if txt else {}
    except ValueError:
        return code, []
    out = []
    for r in data.get("organic") or []:
        url = r.get("link") or ""
        if url.startswith("http") and guard.listing_url(url):
            out.append({"url": url, "title": r.get("title") or "", "snippet": r.get("snippet") or "", "date": dates.parse(r.get("date")),
                        "cap_days": TIERS.get(tbs), "handle": platforms.handle(url)})
    return code, out
