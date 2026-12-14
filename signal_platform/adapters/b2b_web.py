"""Source B: public web search + first-party website contact extractor (₹0, no key). Finds company sites for the client's
segments/keywords/cities, then reads only that site's own homepage / contact / about page for a public business email,
phone and description. Search engines are best-effort: any failure returns [] (one source never stops a run)."""
import html, logging, re
from urllib.parse import unquote, urlsplit
from bs4 import BeautifulSoup
from signal_platform.adapters import b2b_http as http, b2b_jsonld as jsonld, b2b_mail as mail, b2b_filter as filt

SKIP = ("facebook.", "instagram.", "linkedin.", "twitter.", "x.com", "youtube.", "wikipedia.", "justdial.", "indiamart.", "amazon.",
        "flipkart.", "pinterest.", "quora.", "reddit.", "google.", "bing.", "duckduckgo.", "yelp.", "tripadvisor.", "sulekha.")
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})*\.[A-Za-z]{2,10}")
PHONE = re.compile(r"(?:\+?91[\s\-]?)?\(?0?([6-9]\d{4})[\s\-]?(\d{5})\b")
# Indian landline with its STD code: 0 or +91, then a 2-4 digit STD code and the subscriber number (10 digits in all, e.g. 0712-2234567).
LANDLINE = re.compile(r"(?:\+91[\s\-]?|\b0)\(?([1-8]\d{1,3})\)?[\s\-]?(\d{3,4})[\s\-]?(\d{3,4})\b")
WHATSAPP = re.compile(r"(?:wa\.me/|api\.whatsapp\.com/send\?phone=|whatsapp\.com/send\?phone=)\+?(\d{10,13})", re.I)
JUNK = ("@example.", "sentry", "wixpress", "domain.com", "email.com", "yourname", "@2x", ".png", ".jpg", ".webp", ".gif", ".svg")
SKIP += ("edustoke.", "kiddenz.", "proeves.", "educonnectin.", "preschooldekho.", "tradeindia.", "exportersindia.", "99acres.", "magicbricks.",
         "housing.com", "nobroker.", "commonfloor.", "makaan.", "squareyards.", "medium.", "blogspot.", "wordpress.com", "glassdoor.",
         "naukri.", "indeed.", "shiksha.", "collegedunia.", "mapsofindia.", "zaubacorp.", "crunchbase.", "clutch.co", "wikihow.", "quora.",
         "dictionary.", "merriam-webster.", "cambridge.org", "thefreedictionary.", "microsoft.", "yahoo.", "brave.com", "mojeek.", "pbskids.",
         "realtor.com", "zillow.", "niche.com", "winnie.com", "tofler.", "cheaperthandirt.", "bulk.com", "bulkapparel.", "britannica.", "timesofindia.", "hindustantimes.", "indiatimes.", "ndtv.", "moneycontrol.",
         "economictimes.", "livemint.", "thehindu.", "news18.", "mouthshut.", "ambitionbox.", "sulekha.", "yellowpages.", "askme.", "grotal.",
         "kompass.", "homesnacks.", "alibaba.", "aliexpress.", "ebay.", "etsy.", "walmart.", "target.com", "gov.in", "nic.in", "youtu.be", "tiktok.", "scribd.")
LISTY = re.compile(r"\b(best|top \d+|top ten|list of|directory|compare|reviews?|near me|fees|admissions?|schools? in|companies in|suppliers in|"
                   r"dealers in|manufacturers in|builders in|developers in|wholesalers in)\b", re.I)
log = logging.getLogger("signal.b2b")
PATHS = ("/", "/contact", "/contact-us", "/contactus", "/enquiry", "/about", "/about-us")
LINKED = re.compile(r"contact|about|reach|enquir|inquir|get in touch|connect", re.I)
MAX_LINKED = 2

def own_links(soup, root):
    """F13: the homepage's own contact / about links (contact.html, /pages/reach-us ...): same site only, at most MAX_LINKED, as paths."""
    out, dom = [], domain(root)
    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        if href.startswith(("mailto:", "tel:", "#", "javascript:")) or not LINKED.search(href + " " + a.get_text(" ")): continue
        if href.startswith(("http://", "https://", "//")):
            if domain(href) != dom: continue                      # never leaves the site
            path = urlsplit(href).path or "/"
        else:
            path = "/" + urlsplit(href).path.lstrip("./")
        if path not in PATHS and path not in out and len(path) < 120: out.append(path)
        if len(out) >= MAX_LINKED: break
    return out

def domain(url):
    h = (urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h

def e164(raw):
    """+91 and ten digits for an Indian mobile (6-9...) or for a landline written with its 0 / +91 STD prefix (0712-2234567); else ''."""
    raw = str(raw or ""); d = re.sub(r"\D", "", raw)
    if len(d) >= 10 and d[-10] in "6789": return "+91" + d[-10:]
    land = d[1:] if len(d) == 11 and d[0] == "0" else d[2:] if len(d) == 12 and d.startswith("91") and raw.lstrip().startswith("+") else ""
    return "+91" + land if len(land) == 10 and land[0] in "12345678" else ""

def contacts(s, root, max_pages=4):
    """First-party read of one site -> {email, phone, website, text}. Empty strings when nothing public is found."""
    emails, phones, text, title, dom, got, name, body = [], [], "", "", domain(root), 0, "", ""
    todo = list(PATHS)
    while todo:
        p = todo.pop(0)
        if got >= max_pages: break
        page = http.get_text(s, root + p)
        if not page: continue
        got += 1
        soup = BeautifulSoup(page, "html.parser")
        if p == "/": todo[0:0] = own_links(soup, root)              # the site's own contact page first, then the guessed paths
        desc = soup.find("meta", attrs={"name": "description"})
        t = soup.title.string.strip() if soup.title and soup.title.string else ""
        title = title or t
        text += " " + t + " " + (desc.get("content", "") if desc else "")
        emails += mail.cf_emails(soup)
        ld = jsonld.parse(soup); name = name or ld["name"]
        emails += [ld["email"]] if ld["email"] else []; phones += [ld["phone"]] if ld["phone"] else []
        phones += [m for a in soup.select("a[href]") for m in WHATSAPP.findall(unquote(a.get("href") or ""))]   # wa.me / WhatsApp click-to-chat
        for a in soup.select("a[href^=mailto], a[href^=tel]"):
            h = unquote(a["href"]).split("?")[0]
            (emails if h.startswith("mailto") else phones).append(h.split(":", 1)[1])
        btxt = html.unescape(soup.get_text(" ")); body += " " + " ".join(btxt.split())[:1800]
        emails += EMAIL.findall(btxt); phones += ["".join(m) for m in PHONE.findall(btxt)] + ["0" + "".join(m) for m in LANDLINE.findall(btxt)]
    good = sorted({e.lower() for e in emails if not any(j in e.lower() for j in JUNK)}, key=lambda e: (not e.endswith("@" + dom), e))
    found = len(good)
    good = [e for e in good if mail.valid(e)]
    good.sort(key=lambda e: (bool(filt.ROLE_BAD.match(e)), not e.endswith("@" + dom)))
    ph = next((e164(x) for x in phones if e164(x)), "")
    return {"email": good[0] if good else "", "phone": ph, "website": root, "title": title[:120], "name": name, "text": text.strip()[:300], "body": body.strip()[:4000],
            "pages": got, "mx_dropped": found - len(good)}
