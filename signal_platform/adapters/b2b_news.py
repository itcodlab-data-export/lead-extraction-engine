"""Source C: Google News India RSS (Rs 0, no key) for B2B buying triggers. Queries are built from the campaign's own buyer segments + city +
a trigger word (new branch, franchise, expansion, launch, funding, hiring, new project, school opening); each headline that NAMES a company
doing one of those things gives a company name, which is resolved to its own first-party website by public search. A company whose website
cannot be matched by name is dropped (never guessed). Publishers, portals, directories and private hosts are never kept as candidates; every
candidate still goes through the normal crawl + intent gate in b2b_discovery."""
import logging, re
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus, urlsplit
from signal_platform.adapters import b2b_geo as geo, b2b_http as http, b2b_osm as osm, b2b_search as search, b2b_web as web
from signal_platform.security import ssrf

log = logging.getLogger("signal.b2b")
URL = "https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
UA = "SignalB2BNews/1.0 (public news feed only; read-only)"
MAX_QUERIES, MAX_COMPANIES = 6, 12
TRIGGERS = ("new branch", "franchise", "school opening", "new project", "expansion", "launch", "funding", "hiring")
SEARCH_TRIGGERS = ("new branch", "expansion", "launch", "franchise", "hiring", "funding", "new project", "school opening", "residential project")
_TRIG = {"new branch": r"new (?:branch|centre|center|store|outlet|campus)|opens? (?:a |its )?(?:new |second |third |\d+(?:st|nd|rd|th) )?(?:branch|centre|center|store|outlet)",
         "franchise": r"franchis\w*", "school opening": r"opens? (?:a |its )?(?:new )?(?:pre-?)?school|school opening",
         "new project": r"(?:new|residential|housing|township) project", "expansion": r"expan\w+", "launch": r"launch\w*|unveil\w*|inaugurat\w*",
         "funding": r"rais\w+ (?:rs|inr|₹|\$|\d)|funding|secures? .{0,20}(?:investment|capital)", "hiring": r"\bhir(?:es|ing)\b|to hire|recruit\w*"}
TRIG_RE = {k: re.compile(v, re.I) for k, v in _TRIG.items()}
VERB = re.compile(r"^((?:[A-Z][\w&'.\-]*\s+){1,5}?)(?:opens|launches|announces|raises|expands|plans|bags|unveils|secures|inaugurates|starts|"
                  r"to open|to launch|to expand|is hiring|hires|enters|adds|forays)\b")
NOT_NAMES = frozenset({"india", "nagpur", "mumbai", "pune", "delhi", "maharashtra", "new", "the", "govt", "government", "city", "state", "centre", "this", "why",
                       "how", "what", "after", "now", "breaking", "exclusive", "watch", "report"})
GENERIC = frozenset({"preschool", "school", "schools", "play", "zone", "zones", "toys", "toy", "india", "private", "limited", "ltd", "pvt", "group",
                     "the", "and", "kids", "international", "global", "services", "solutions", "developers", "infra", "realty", "estate", "academy"})

def _safe(url):
    try: ssrf.pin(url, lambda h, p, *a: [(2, 1, 6, "", ("93.184.216.34", p))]); return True
    except (ssrf.SSRFBlocked, ValueError): return False

def _company(title):
    m = VERB.match(title.strip() + " ")
    if not m: return ""
    name = m.group(1).strip(" -:,")
    words = name.split()
    if not 1 <= len(words) <= 5 or words[0].lower() in NOT_NAMES or all(w.lower() in NOT_NAMES for w in words): return ""
    return name

def parse(txt):
    """[{company, trigger, headline, link}] for headlines that name a company doing a buying trigger."""
    head = (txt or "")[:4000]
    if "<rss" not in head or "<!DOCTYPE" in head.upper() or "<!ENTITY" in (txt or "").upper(): return []
    try: root = ET.fromstring(txt)
    except ET.ParseError: return []
    out = []
    for it in root.iter("item"):
        link, raw = (it.findtext("link") or "").strip(), " ".join((it.findtext("title") or "").split())
        title = raw.rsplit(" - ", 1)[0] if " - " in raw else raw          # Google News appends " - Publisher"
        trig = next((k for k in TRIGGERS if TRIG_RE[k].search(title)), None)
        name = _company(title) if trig else ""
        if name and link.startswith("http") and _safe(link): out.append({"company": name, "trigger": trig, "headline": title[:200], "link": link})
    return out

def queries(icp):
    city = (osm.cities(icp) or [""])[0]
    segs = [p.strip() for seg in (icp.get("target_buyer_segments") or []) for p in re.split(r"[/&,;]", seg) if len(p.strip()) > 3]
    segs = segs or [str(k) for k in (icp.get("target_keywords") or [])][:3] or ["business"]
    return list(dict.fromkeys(" ".join(f"{segs[i % len(segs)]} {city} {SEARCH_TRIGGERS[i % len(SEARCH_TRIGGERS)]}".split()) for i in range(MAX_QUERIES)))

def _tokens(name):
    return [w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) >= 4 and w not in GENERIC]

def resolve(s, name, city, cc, skip_hosts):
    """The company's own website root, matched by a distinctive word of its name in the domain; '' if none."""
    toks = _tokens(name)
    if not toks: return ""
    for root in search.search(s, f'"{name}" {city} official website'.strip(), cc):
        d = web.domain(root)
        label = d.split(".")[0] if d else ""
        if not d or d in skip_hosts or any(k in d for k in web.SKIP) or not geo.domain_ok(d, cc): continue
        if any(t in label for t in toks): return root.rstrip("/")
    return ""

def candidates(icp, s, cc, ok):
    """Candidate dicts for b2b_discovery._judge: {root, city, seg, snippet, link}."""
    city, seen, items = (osm.cities(icp) or [""])[0], set(), []
    for q in queries(icp):
        if not ok(): break
        for it in parse(http.get_text(s, URL.format(q=quote_plus(q)), headers={"User-Agent": UA, "Accept": "application/rss+xml"}, timeout=6)):
            if it["company"].lower() not in seen: seen.add(it["company"].lower()); items.append(it)
    out, roots = [], set()
    for it in items[:MAX_COMPANIES]:
        if not ok(): break
        root = resolve(s, it["company"], city, cc, {web.domain(it["link"]), urlsplit(it["link"]).hostname or ""})
        if root and root not in roots:
            roots.add(root)
            out.append({"root": root, "city": city, "seg": "", "snippet": f"{it['trigger']}: {it['headline']}", "link": it["link"]})
    log.warning("b2b news: companies=%d resolved=%d", len(items), len(out))
    return out
