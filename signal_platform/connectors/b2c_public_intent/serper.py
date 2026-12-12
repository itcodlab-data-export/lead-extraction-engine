"""Serper.dev /search client for public buyer posts: gl/hl locked to the campaign country, freshness tiers via `tbs` (past 30 days, then past 12 months).
Keys come from the provider pool (SERPER_API_KEYS comma list + SERPER_API_KEY), read from the environment only and never logged; a spent
key rests while the next one answers, and only when every key is spent does the global quota pause start. Result URLs must pass the SSRF guard; nothing is fetched from them here."""
import json, logging
from signal_platform.adapters import b2b_geo as geo, b2b_http as http, provider_pool as kp, search_quota as quota
from signal_platform.connectors.b2c_public_intent import dates, guard, platforms

URL = "https://google.serper.dev/search"
TIERS = {"qdr:m": 30, "qdr:y": 365}
log = logging.getLogger("signal.b2c")

def key():
    """A usable key right now ("" when none is configured or every key rests). Callers use it as "is Serper available"."""
    return kp.pool("serper").get()

def search(s, q, cc, tbs, page=1):
    """Posts [{url, title, snippet, date, cap_days, handle}] for one query; [] on any failure, without a key, or while the quota is spent."""
    return search_status(s, q, cc, tbs, page)[1]

def search_status(s, q, cc, tbs, page=1):
    """(http status, posts) so the provider waterfall can tell a spent key (402/429) or a timeout (0) from an empty answer."""
    if not key() or quota.exhausted(): return 402, []
    body = {"q": q, "hl": "en", "num": 10, "tbs": tbs, **({"gl": geo.gl(cc)} if geo.gl(cc) else {}), **({"page": page} if page > 1 else {})}
    code, txt = kp.call("serper", lambda k: http.post_status(s, URL, headers={"X-API-KEY": k, "Content-Type": "application/json"}, data=json.dumps(body)))
    if code == 200 or not kp.pool("serper").available(): quota.note(code, txt or "")   # global pause only when every key is spent
    if code != 200: return code, []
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
