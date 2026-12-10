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

def _links(page, kind):
    if kind == "rss": return re.findall(r"<link>\s*(https?://[^<\s]+)\s*</link>", page)[1:]   # first <link> is the feed itself
    return [target(a.get("href") or "") for a in BeautifulSoup(page, "html.parser").select("a[href]")]

def search(s, q, cc=None, limit=8):
    urls = []
    for name, url, kind in engines(q, cc):
        page = http.get_text(s, url)
        for href in _links(page, kind):
            d = web.domain(href) if href.startswith("http") else ""
            if d and not any(k in d for k in web.SKIP) and geo.domain_ok(d, cc):
                root = f"{urlsplit(href).scheme}://{urlsplit(href).netloc}"
                if root not in urls: urls.append(root)
        if len(urls) >= limit: break
        if not urls: log.warning("b2b search empty: %s (page %d bytes)", name, len(page))
    return urls[:limit]
