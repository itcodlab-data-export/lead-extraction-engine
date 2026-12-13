"""Intent-first query builder: buying-trigger queries derived ONLY from the campaign's own segments, keywords, offering and
locations (no client- or industry-specific words in code). Returns [(kind, query, city, segment)] with kind search|news|places."""
import re
from signal_platform.adapters import b2b_osm as osm

TEMPLATES = (("search", "{seg} {city} new project launch {kw}"), ("search", "{seg} {city} bulk supply corporate enquiry"),
             ("news", "{seg} {city} new launch OR expansion OR opening"), ("search", "{seg} {city} expansion new branch franchise"),
             ("places", "{seg} {city}"), ("search", "{seg} {city} contact us enquiry"), ("search", "{seg} {city} tender OR vendor registration OR procurement"),
             ("news", "{seg} {city} announces OR inaugurates OR opens"))

CITIES = 24                                        # places a run rotates through (brief places first, then the state's cities)

def build(icp, cap=40, start=0):
    cities = osm.cities(icp, CITIES) or [(icp.get("target_locations") or [""])[0]]
    segs = icp.get("target_buyer_segments") or icp.get("target_keywords") or []
    parts = [p.strip() for s in segs for p in re.split(r"[/&,;]", str(s)) if len(p.strip()) > 3] or [""]
    kw = (icp.get("target_keywords") or [""])[0]
    out, k = [], start
    while len(out) < cap and k < start + cap * 3:
        seg, city = parts[k % len(parts)], cities[(k + k // len(parts)) % len(cities)]
        kind, tpl = TEMPLATES[k % len(TEMPLATES)]
        q = " ".join(tpl.format(seg=seg, city=city, kw=kw).split())
        if (kind, q) not in {(a, b) for a, b, *_ in out}: out.append((kind, q, city, seg))
        k += 1
    return out
