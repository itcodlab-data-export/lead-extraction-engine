"""Google News India RSS (Rs 0, no key) for the campaign's own asset + places. News articles are publisher pages, so they almost never pass the
buyer-intent check; they are kept as a cheap market-context feed when paid search is paused. Only title, link, publisher snippet and the article's
publish date are read; nothing is fetched from the article itself, and every link must pass the SSRF guard."""
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus
from signal_platform.adapters import b2b_http as http
from signal_platform.connectors.b2c_public_intent import dates, guard, outreach as ou

URL = "https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
UA = "SignalPublicIntent/1.0 (public feeds only; read-only search)"

def parse(txt):
    head = (txt or "")[:4000]
    if "<rss" not in head or "<!DOCTYPE" in head.upper() or "<!ENTITY" in (txt or "").upper(): return []
    try:
        root = ET.fromstring(txt)
    except ET.ParseError:
        return []
    out = []
    for it in root.iter("item"):
        url = (it.findtext("link") or "").strip()
        if not url.startswith("http") or not guard.listing_url(url): continue
        out.append({"url": url, "title": ou.clean(it.findtext("title")), "snippet": ou.clean(it.findtext("description"))[:600],
                    "date": dates.parse(_rfc822(it.findtext("pubDate"))), "cap_days": None, "handle": None})
    return out

def _rfc822(s):
    import email.utils
    try:
        d = email.utils.parsedate_to_datetime(s or "")
        return d.isoformat() if d else None
    except (TypeError, ValueError):
        return None

def collect_status(s, prof, ok, limit=4):
    """(status, posts): a few queries (asset + city / corridor) for India campaigns only; (None, []) elsewhere. Status 200 when any answered."""
    if prof["country"] != "IN": return None, []
    asset, places = (prof["assets"] or [""])[0], (prof["cities"][:1] + prof["corridors"])[:limit]
    out, last, answered = [], None, False
    for place in places:
        if not ok(): break
        last, txt = http.request_status(s, "GET", URL.format(q=quote_plus(f"{asset} {place}".strip())), headers={"User-Agent": UA, "Accept": "application/rss+xml"}, timeout=6)
        if last == 200: out += parse(txt); answered = True
    return (200 if answered else last), out

def collect(s, prof, ok, limit=4):
    return collect_status(s, prof, ok, limit)[1]
