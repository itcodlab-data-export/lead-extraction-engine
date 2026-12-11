"""Public Reddit search (JSON listing, then the Atom/RSS feed): newest first, no login, polite descriptive User-Agent, SSRF-pinned requests, short timeout. Reddit may refuse cloud
IPs; any failure just yields no posts. The public author handle shown on the feed is the only identity kept."""
import datetime as dt, json
import xml.etree.ElementTree as ET
from urllib.parse import quote
from signal_platform.adapters import b2b_http as http
from signal_platform.connectors.b2c_public_intent import dates, guard, outreach as ou

RSS = "https://www.reddit.com/r/{sub}/search.rss?q={q}&restrict_sr=on&sort=new&t=year"
JSON = "https://www.reddit.com/r/{sub}/search.json?q={q}&restrict_sr=on&sort=new&t=year&limit=25&raw_json=1"
UA = "SignalPublicIntent/1.0 (public posts only; read-only search)"
NS = "{http://www.w3.org/2005/Atom}"
NATIONAL = ("IndianRealEstate", "IndiaInvestments", "personalfinanceindia", "india")

def parse(txt):
    """Atom feed text -> [{url, title, snippet, date, cap_days, handle}]; [] for anything that is not a safe, well-formed feed."""
    head = (txt or "")[:4000]
    if "<feed" not in head or "<!DOCTYPE" in head.upper() or "<!ENTITY" in (txt or "").upper(): return []
    try:
        root = ET.fromstring(txt)
    except ET.ParseError:
        return []
    out = []
    for e in root.findall(NS + "entry"):
        link = e.find(NS + "link")
        url = link.get("href", "") if link is not None else ""
        if not guard.listing_url(url): continue
        author = (e.findtext(f"{NS}author/{NS}name") or "").strip().lstrip("/")
        out.append({"url": url, "title": ou.clean(e.findtext(NS + "title")), "snippet": ou.clean(e.findtext(NS + "content"))[:600],
                    "date": dates.parse(e.findtext(NS + "updated") or e.findtext(NS + "published")), "cap_days": None, "handle": author or None})
    return out

def parse_json(txt):
    """Reddit search JSON listing -> posts; [] for anything that is not a well-formed listing. Adult (over_18) posts are dropped."""
    try:
        kids = json.loads(txt or "")["data"]["children"]
    except (ValueError, KeyError, TypeError):
        return []
    out = []
    for k in kids if isinstance(kids, list) else []:
        d = k.get("data") if isinstance(k, dict) else None
        if not isinstance(d, dict) or d.get("over_18"): continue
        link = str(d.get("permalink") or "")
        url = link if link.startswith("http") else "https://www.reddit.com" + link
        if not link or not guard.listing_url(url): continue
        try:
            date = dt.datetime.fromtimestamp(float(d.get("created_utc")), dates.UTC)
        except (TypeError, ValueError, OverflowError, OSError):
            date = None
        author = str(d.get("author") or "").strip()
        out.append({"url": url, "title": ou.clean(d.get("title")), "snippet": ou.clean(d.get("selftext"))[:600], "date": date, "cap_days": None,
                    "handle": f"u/{author}" if author and author != "[deleted]" else None})
    return out

def _search(s, sub, q):
    posts = parse_json(http.get_text(s, JSON.format(sub=quote(sub), q=quote(q)), headers={"User-Agent": UA, "Accept": "application/json"}, timeout=6))
    return posts or parse(http.get_text(s, RSS.format(sub=quote(sub), q=quote(q)), headers={"User-Agent": UA, "Accept": "application/atom+xml"}, timeout=6))

def collect(s, prof, rnd, ok, limit=12):
    """Search a few communities for the asset near the campaign's places; at most `limit` requests per round."""
    subs = [c.replace(" ", "") for c in prof["cities"][:1]] + (list(NATIONAL) if prof["country"] == "IN" else [])
    places = (prof["cities"][:1] + prof["corridors"]) or [""]
    asset = (prof["assets"] or [""])[0]
    out, n = [], 0
    for i in range(limit):
        if not ok(): break
        sub, place = subs[i % len(subs)] if subs else "", places[(i + rnd * 3) % len(places)]
        if not sub: break
        out += _search(s, sub, f"{asset} {place}".strip()); n += 1
    return out
