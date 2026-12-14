"""Public web search for company websites, geo-locked from the campaign's own locations (Bing HTML + Bing RSS, DuckDuckGo, Mojeek).
An engine that fails or returns a challenge page yields nothing and the next one is tried. Returns company homepage roots only."""
import base64, logging, re
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit
from bs4 import BeautifulSoup
from signal_platform.adapters import b2b_geo as geo, b2b_http as http, b2b_web as web

log = logging.getLogger("signal.b2b")

def target(href):
    """Real destination of a search-result link (DuckDuckGo uddg=, Bing u=a1<base64url>), or the link itself."""
    qs = parse_qs(urlsplit(href).query)
    if "uddg" in qs: return unquote(qs["uddg"][0])
    u = (qs.get("u") or [""])[0]
    if u.startswith("a1"):
        try: return base64.urlsafe_b64decode(u[2:] + "=" * (-len(u[2:]) % 4)).decode()
        except Exception: return ""
    return href

def engines(q, cc):
    e, b, k = quote_plus(q), geo.bing_params(cc), geo.ddg_kl(cc)
    return (("bing", f"https://www.bing.com/search?q={e}&{b}", "html"), ("bing-rss", f"https://www.bing.com/search?q={e}&format=rss&{b}", "rss"),
            ("duckduckgo", f"https://html.duckduckgo.com/html/?q={e}" + (f"&kl={k}" if k else ""), "html"),
            ("mojeek", f"https://www.mojeek.com/search?q={e}", "html"))

RESULT = "li.b_algo, div.result, ul.results-standard > li"      # Bing / DuckDuckGo / Mojeek result entries (never header, footer, trending)
TITLE = "h2 a[href], a.result__a[href], a.title[href]"

def _links(page, kind):
    """(destination, result text) of the page's real search results only. A consent / home / challenge page has no result entries and gives
    nothing (F15: taking every link on the page turned such pages into ~150 junk candidates per burst)."""
    if kind == "rss":
        return [(l, " ".join(re.sub(r"<[^>]+>", " ", i).split())) for i in re.findall(r"<item>(.*?)</item>", page or "", re.S)
                for l in re.findall(r"<link>\s*(https?://[^<\s]+)\s*</link>", i)[:1]]
    out = []
    for box in BeautifulSoup(page or "", "html.parser").select(RESULT):
        a = box.select_one(TITLE) or box.select_one("a[href]")
        if a: out.append((target(a.get("href") or ""), " ".join(box.get_text(" ").split())[:600]))
    return out

def search(s, q, cc=None, limit=8, fits=None):
    """Company homepage roots from the engines' result entries. `fits(text)`: keep a result only when its own title / snippet / link passes."""
    urls = []
    for name, url, kind in engines(q, cc):
        page = http.get_text(s, url)
        for href, text in _links(page, kind):
            d = web.domain(href) if href.startswith("http") else ""
            if fits and not fits(f"{text} {href}"): continue
            if d and not any(k in d for k in web.SKIP) and geo.domain_ok(d, cc):
                root = f"{urlsplit(href).scheme}://{urlsplit(href).netloc}"
                if root not in urls: urls.append(root)
        if len(urls) >= limit: break
        if not urls: log.warning("b2b search empty: %s (page %d bytes)", name, len(page))
    return urls[:limit]
