"""Serper.dev client (search / news / places) geo-locked from the campaign's target country, plus candidate collection.
SERPER_API_KEY is read from the environment only and is never logged. Aggregators / directories / foreign sites are dropped here,
before any crawl. News hits (a company name + a trigger snippet) are resolved to the company's own website with one more search."""
import json, logging, re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from signal_platform.adapters import b2b_geo as geo, b2b_http as http, b2b_queries as queries, b2b_web as web, b2b_filter as filt, provider_pool as kp, search_quota as quota

URL = "https://google.serper.dev/"
log = logging.getLogger("signal.b2b")

def key(): return kp.pool("serper").get()          # pool: SERPER_API_KEYS + SERPER_API_KEY, never logged

def call(s, kind, q, cc, num=10, page=1):
    if not key() or quota.exhausted(): return {}
    body = {"q": q, "hl": "en", "num": num, **({"gl": geo.gl(cc)} if geo.gl(cc) else {}), **({"page": page} if page > 1 else {})}
    code, txt = kp.call("serper", lambda k: http.post_status(s, URL + kind, headers={"X-API-KEY": k, "Content-Type": "application/json"}, data=json.dumps(body)))
    if code == 200 or not kp.pool("serper").available(): quota.note(code, txt or "")
    if code != 200: return {}
    try: return json.loads(txt) if txt else {}
    except ValueError: return {}

def _root(url, cc):
    d = web.domain(url)
    if not url.startswith("http") or not d or any(k in d for k in web.SKIP) or filt.DIR_NAME.search(d) or not geo.domain_ok(d, cc): return ""
    u = urlsplit(url); return f"{u.scheme}://{u.netloc}"

def _news_site(s, cc, title, city):
    name = re.split(r"\s[-–|:]\s| launches| announces| opens| to ", title)[0].strip()
    for r in call(s, "search", f"{name} {city} official website", cc, 5).get("organic", []):
        if root := _root(r.get("link", ""), cc): return root
    return ""

def _one(s, cc, item):
    kind, q, city, seg = item
    data, out = call(s, kind, q, cc), []
    if kind in ("search", "places") and data.get(("organic" if kind == "search" else "places")):
        more = call(s, kind, q, cc, page=2)                       # page 2 of the same intent query: more distinct domains per query
        data = {k: (data.get(k) or []) + (more.get(k) or []) for k in ("organic", "places", "news")}
    for r in data.get("organic", []):
        if root := _root(r.get("link", ""), cc): out.append({"root": root, "city": city, "seg": seg, "snippet": r.get("snippet", ""), "link": r.get("link")})
    for p in data.get("places", []):
        if root := _root(p.get("website", ""), cc):
            out.append({"root": root, "city": city, "seg": seg, "snippet": "", "link": p["website"], "phone": p.get("phoneNumber", ""), "addr": p.get("address", "")})
    for n in data.get("news", [])[:3]:
        if root := _news_site(s, cc, n.get("title", ""), city): out.append({"root": root, "city": city, "seg": seg, "snippet": n.get("snippet", ""), "link": n.get("link")})
    return out

def candidates(icp, s, cc, ok, workers=12, rnd=0):
    """Deduplicated candidate list [{root, city, seg, snippet, link, phone?, addr?}] from Serper (empty without a key)."""
    if not key():
        log.warning("SERPER_API_KEY_MISSING: intent discovery falls back to public search engines")
        return []
    items, out, seen = queries.build(icp, cap=60, start=rnd * 60), [], set()
    if items and ok():                                            # one probe first: a spent key costs one request, not one per query
        for c in _one(s, cc, items[0]):
            if web.domain(c["root"]) not in seen: seen.add(web.domain(c["root"])); out.append(c)
        items = [] if quota.exhausted() else items[1:]
    with ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(items), workers):
            if not ok(): break
            for res in ex.map(lambda it: _one(s, cc, it) if ok() else [], items[i:i + workers]):
                for c in res:
                    if web.domain(c["root"]) not in seen: seen.add(web.domain(c["root"])); out.append(c)
    log.warning("b2b serper: candidates=%d", len(out))
    return out
