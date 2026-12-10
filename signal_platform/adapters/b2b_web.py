"""Source B: public web search + first-party website contact extractor (₹0, no key). Finds company sites for the client's
segments/keywords/cities, then reads only that site's own homepage / contact / about page for a public business email,
phone and description. Search engines are best-effort: any failure returns [] (one source never stops a run)."""
import html, re
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit
from bs4 import BeautifulSoup
from signal_platform.adapters import b2b_http as http

SKIP = ("facebook.", "instagram.", "linkedin.", "twitter.", "x.com", "youtube.", "wikipedia.", "justdial.", "indiamart.", "amazon.",
        "flipkart.", "pinterest.", "quora.", "reddit.", "google.", "bing.", "duckduckgo.", "yelp.", "tripadvisor.", "sulekha.")
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})*\.[A-Za-z]{2,10}")
PHONE = re.compile(r"(?:\+?91[\s\-]?)?\(?0?([6-9]\d{4})[\s\-]?(\d{5})\b")
JUNK = ("@example.", "sentry", "wixpress", "domain.com", "email.com", "yourname", "@2x", ".png", ".jpg", ".webp", ".gif", ".svg")
PATHS = ("/", "/contact", "/contact-us", "/about", "/about-us")

def domain(url):
    h = (urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h

def search(s, q, limit=8):
    """DuckDuckGo HTML, Bing HTML fallback. Returns de-duplicated public company homepages."""
    urls = []
    for base, pat in (("https://html.duckduckgo.com/html/?q=", "a.result__a"), ("https://www.bing.com/search?q=", "li.b_algo h2 a")):
        page = http.get_text(s, base + quote_plus(q))
        for a in BeautifulSoup(page, "html.parser").select(pat):
            href = a.get("href") or ""
            if "uddg=" in href: href = unquote(parse_qs(urlsplit(href).query).get("uddg", [""])[0])
            if href.startswith("http") and not any(k in domain(href) for k in SKIP):
                root = f"{urlsplit(href).scheme}://{urlsplit(href).netloc}"
                if root not in urls: urls.append(root)
        if urls: break
    return urls[:limit]

def e164(raw):
    d = re.sub(r"\D", "", raw)
    return "+91" + d[-10:] if len(d) >= 10 and d[-10] in "6789" else ""

def contacts(s, root, max_pages=3):
    """First-party read of one site -> {email, phone, website, text}. Empty strings when nothing public is found."""
    emails, phones, text, title, dom, got = [], [], "", "", domain(root), 0
    for p in PATHS:
        if got >= max_pages: break
        page = http.get_text(s, root + p)
        if not page: continue
        got += 1
        soup = BeautifulSoup(page, "html.parser")
        desc = soup.find("meta", attrs={"name": "description"})
        t = soup.title.string.strip() if soup.title and soup.title.string else ""
        title = title or t
        text += " " + t + " " + (desc.get("content", "") if desc else "")
        for a in soup.select("a[href^=mailto], a[href^=tel]"):
            h = unquote(a["href"]).split("?")[0]
            (emails if h.startswith("mailto") else phones).append(h.split(":", 1)[1])
        body = html.unescape(soup.get_text(" "))
        emails += EMAIL.findall(body); phones += ["".join(m) for m in PHONE.findall(body)]
    good = [e.lower() for e in emails if not any(j in e.lower() for j in JUNK)]
    good.sort(key=lambda e: (not e.endswith("@" + dom), e))
    ph = next((e164(x) for x in phones if e164(x)), "")
    return {"email": good[0] if good else "", "phone": ph, "website": root, "title": title[:120], "text": text.strip()[:300]}
