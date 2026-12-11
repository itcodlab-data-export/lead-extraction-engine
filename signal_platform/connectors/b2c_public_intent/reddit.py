"""Public Reddit search feeds (Atom/RSS): newest first, no login, polite descriptive User-Agent, SSRF-pinned requests, short timeout. Reddit may refuse cloud
IPs; any failure just yields no posts. The public author handle shown on the feed is the only identity kept."""
import xml.etree.ElementTree as ET
from urllib.parse import quote
from signal_platform.adapters import b2b_http as http
from signal_platform.connectors.b2c_public_intent import dates, guard, outreach as ou

RSS = "https://www.reddit.com/r/{sub}/search.rss?q={q}&restrict_sr=on&sort=new&t=year"
UA = "SignalPublicIntent/1.0 (public posts only; read-only search)"
NS = "{http://www.w3.org/2005/Atom}"
NATIONAL = ("IndianRealEstate", "IndiaInvestments", "personalfinanceindia")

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
        txt = http.get_text(s, RSS.format(sub=quote(sub), q=quote(f"{asset} {place}".strip())), headers={"User-Agent": UA, "Accept": "application/atom+xml"}, timeout=6)
        out += parse(txt); n += 1
    return out
