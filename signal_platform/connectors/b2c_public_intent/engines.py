"""Keyless fallback for public buyer posts when Serper returns nothing (no key, quota spent, or an API error): the same first-person
queries go to DuckDuckGo's public HTML result page (Bing RSS was dropped: it ignores the query and the site: scope). Only the result's own title, snippet and URL are kept; nothing is
fetched from the result URL itself, no login is used, and every URL must pass the SSRF guard. A post date is kept only when the result snippet shows one;
the RSS pubDate is the index time, so it is ignored."""
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus
from bs4 import BeautifulSoup
from signal_platform.adapters import b2b_geo as geo, b2b_http as http, b2b_search as search
from signal_platform.connectors.b2c_public_intent import dates, guard, outreach as ou, platforms

LEAD_DATE = re.compile(r"^\s*((?:\d+\s+\w+\s+ago)|(?:[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}))\s*[—·\-]\s*")

def urls(q, cc):
    k = geo.ddg_kl(cc)
    return (("html", f"https://html.duckduckgo.com/html/?q={quote_plus(q)}" + (f"&kl={k}" if k else "")),)

def _post(url, title, snippet, date=None):
    return {"url": url, "title": ou.clean(title), "snippet": ou.clean(snippet)[:600], "date": date, "cap_days": None, "handle": platforms.handle(url)}

def parse_rss(txt):
    """Generic RSS result feed -> posts (kept for feeds that honour the query; pubDate is ignored as it is the index time)."""
    head = (txt or "")[:4000]
    if "<rss" not in head or "<!DOCTYPE" in head.upper() or "<!ENTITY" in (txt or "").upper(): return []
    try:
        root = ET.fromstring(txt)
    except ET.ParseError:
        return []
    out = []
    for it in root.iter("item"):
        url = (it.findtext("link") or "").strip()
        if guard.listing_url(url): out.append(_post(url, it.findtext("title"), it.findtext("description")))   # pubDate is the index time, not the post date
    return out

def parse_html(page):
    out = []
    for r in BeautifulSoup(page or "", "html.parser").select("div.result"):
        a = r.select_one("a.result__a")
        url = search.target(a.get("href") or "") if a else ""
        if not guard.listing_url(url): continue
        snip = r.select_one(".result__snippet")
        text = snip.get_text(" ", strip=True) if snip else ""
        m = LEAD_DATE.match(text)
        out.append(_post(url, a.get_text(" ", strip=True), text[m.end():] if m else text, dates.parse(m.group(1)) if m else None))
    return out

def search_status(s, q, cc):
    """(status, posts) for one query: the REAL http status (0 = timeout / refused / breaker open), so the waterfall can mark a blocked engine down
    instead of counting it as a 200 with no posts."""
    code = 0
    for kind, url in urls(q, cc):
        code, txt = http.request_status(s, "GET", url)
        posts = (parse_rss if kind == "rss" else parse_html)(txt) if code == 200 else []
        if posts: return code, posts
    return code, []

def search_posts(s, q, cc):
    """Posts for one query from the first engine that answers; [] when every engine fails or shows a challenge page."""
    return search_status(s, q, cc)[1]
