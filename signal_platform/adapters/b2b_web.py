"""Source B: public web search + first-party website contact extractor (₹0, no key). Finds company sites for the client's
segments/keywords/cities, then reads only that site's own homepage / contact / about page for a public business email,
phone and description. Search engines are best-effort: any failure returns [] (one source never stops a run)."""
import base64, html, logging, re
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit
from bs4 import BeautifulSoup
from signal_platform.adapters import b2b_http as http, b2b_mail as mail

SKIP = ("facebook.", "instagram.", "linkedin.", "twitter.", "x.com", "youtube.", "wikipedia.", "justdial.", "indiamart.", "amazon.",
        "flipkart.", "pinterest.", "quora.", "reddit.", "google.", "bing.", "duckduckgo.", "yelp.", "tripadvisor.", "sulekha.")
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})*\.[A-Za-z]{2,10}")
PHONE = re.compile(r"(?:\+?91[\s\-]?)?\(?0?([6-9]\d{4})[\s\-]?(\d{5})\b")
JUNK = ("@example.", "sentry", "wixpress", "domain.com", "email.com", "yourname", "@2x", ".png", ".jpg", ".webp", ".gif", ".svg")
SKIP += ("edustoke.", "kiddenz.", "proeves.", "educonnectin.", "preschooldekho.", "tradeindia.", "exportersindia.", "99acres.", "magicbricks.",
         "housing.com", "nobroker.", "commonfloor.", "makaan.", "squareyards.", "medium.", "blogspot.", "wordpress.com", "glassdoor.",
         "naukri.", "indeed.", "shiksha.", "collegedunia.", "mapsofindia.", "zaubacorp.", "crunchbase.", "clutch.co", "wikihow.", "quora.",
         "dictionary.", "merriam-webster.", "cambridge.org", "thefreedictionary.", "microsoft.", "yahoo.", "brave.com", "mojeek.", "pbskids.",
         "cheaperthandirt.", "bulk.com", "bulkapparel.", "britannica.", "timesofindia.", "hindustantimes.", "indiatimes.", "ndtv.", "moneycontrol.",
         "economictimes.", "livemint.", "thehindu.", "news18.", "mouthshut.", "ambitionbox.", "sulekha.", "yellowpages.", "askme.", "grotal.",
         "kompass.", "alibaba.", "aliexpress.", "ebay.", "etsy.", "walmart.", "target.com", "gov.in", "nic.in", "youtu.be", "tiktok.", "scribd.")
LISTY = re.compile(r"\b(best|top \d+|top ten|list of|directory|compare|reviews?|near me|fees|admissions?|schools? in|companies in|suppliers in|"
                   r"dealers in|manufacturers in|builders in|developers in|wholesalers in)\b", re.I)
log = logging.getLogger("signal.b2b")
PATHS = ("/", "/contact", "/contact-us", "/contactus", "/about", "/about-us")

def domain(url):
    h = (urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h

def target(href):
    """Real destination of a search-result link (DuckDuckGo uddg=, Bing u=a1<base64url>), or the link itself."""
    if "/RU=" in href:  # Yahoo redirect
        return unquote(href.split("/RU=", 1)[1].split("/RK=", 1)[0])
    qs = parse_qs(urlsplit(href).query)
    if "uddg" in qs: return unquote(qs["uddg"][0])
    u = (qs.get("u") or [""])[0]
    if u.startswith("a1"):
        try: return base64.urlsafe_b64decode(u[2:] + "=" * (-len(u[2:]) % 4)).decode()
        except Exception: return ""
    return href

def search(s, q, limit=8):
    """Bing HTML, then Mojeek and DuckDuckGo HTML fallbacks (a bot-challenge page simply yields nothing). Returns public company homepages."""
    urls = []
    for base, pat in (("https://www.bing.com/search?q=", "a[href]"), ("https://www.bing.com/search?first=11&q=", "a[href]"),
                      ("https://search.brave.com/search?q=", "a[href]"), ("https://search.yahoo.com/search?p=", "a[href]"),
                      ("https://www.mojeek.com/search?q=", "a[href]"), ("https://html.duckduckgo.com/html/?q=", "a[href]")):
        page = http.get_text(s, base + quote_plus(q))
        for a in BeautifulSoup(page, "html.parser").select(pat):
            href = target(a.get("href") or "")
            if href.startswith("http") and not any(k in domain(href) for k in SKIP):
                root = f"{urlsplit(href).scheme}://{urlsplit(href).netloc}"
                if root not in urls: urls.append(root)
        if len(urls) >= limit: break
        if urls: continue
        log.warning("b2b search empty: %s (page %d bytes, blocked-page hint: %s)", domain(base), len(page),
                    bool(re.search(r"captcha|unusual traffic|consent|robot", page[:20000], re.I)))
    return urls[:limit]

def e164(raw):
    d = re.sub(r"\D", "", raw)
    return "+91" + d[-10:] if len(d) >= 10 and d[-10] in "6789" else ""

def contacts(s, root, max_pages=4):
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
        emails += mail.cf_emails(soup)
        for a in soup.select("a[href^=mailto], a[href^=tel]"):
            h = unquote(a["href"]).split("?")[0]
            (emails if h.startswith("mailto") else phones).append(h.split(":", 1)[1])
        body = html.unescape(soup.get_text(" "))
        emails += EMAIL.findall(body); phones += ["".join(m) for m in PHONE.findall(body)]
    good = sorted({e.lower() for e in emails if not any(j in e.lower() for j in JUNK)}, key=lambda e: (not e.endswith("@" + dom), e))
    good = [e for e in good if mail.valid(e)]
    ph = next((e164(x) for x in phones if e164(x)), "")
    return {"email": good[0] if good else "", "phone": ph, "website": root, "title": title[:120], "text": text.strip()[:300]}
