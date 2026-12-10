"""Universal ₹0 B2B Business Discovery connector (`b2b_business_discovery`). Works for ANY client ICP (offering, buyer segments,
keywords, locations) with no paid key: Source A = OpenStreetMap businesses, Source B = public web search + each company's own
website contact page. Output = legacy-style signal dicts carrying a real `contact` (email / phone / website) read from public
sources; nothing is invented. Pure orchestration: HTTP lives in b2b_http, parsing in b2b_osm / b2b_web."""
import logging, re, time
from concurrent.futures import ThreadPoolExecutor
from signal_platform.adapters import b2b_geo as geo, b2b_http as http, b2b_osm as osm, b2b_search as search, b2b_web as web

NAME = "b2b_business_discovery"
log = logging.getLogger("signal.b2b")

def _words(icp):
    txt = " ".join((icp.get("target_buyer_segments") or []) + (icp.get("target_keywords") or []))
    return {w for w in re.findall(r"[a-z]{4,}", txt.lower()) if w not in ("buyers", "companies", "business", "india")}

def _segment(icp, cat):
    segs = icp.get("target_buyer_segments") or []
    return next((s for s in segs if any(w in s.lower() for w in cat[0])), segs[0] if segs else "")

def _signal(name, cat_label, city, segment, c, src):
    return {"source_platform": NAME, "source_url": c.get("website") or src, "company": name, "country": "INDIA", "people": [],
            "signal": f"{name} - {cat_label} in {city} - buyer segment: {segment}", "evidence": src,
            "domain_hint": web.domain(c.get("website") or ""), "contact": c}

def _from_osm(icp, s, ok):
    cats, out = osm.categories(icp), []
    for b in osm.search(icp, s, ok):
        cat = next((c for c in cats if c[1] == b["category"]), cats[0])
        out.append((b, _segment(icp, cat)))
    out.sort(key=lambda x: (not x[0]["email"], not x[0]["website"]))
    return out

def _fill(s, b):
    c = {"email": b["email"], "phone": osm_phone(b["phone"]), "website": b["website"]}
    if not c["email"] and b["website"].startswith("http"):
        got = web.contacts(s, b["website"].rstrip("/"))
        c["email"], c["phone"] = got["email"], c["phone"] or got["phone"]
    return c

def osm_phone(raw): return web.e164(raw) if raw else ""

SUFFIX = ("contact", "email", "enquiry")

def _queries(icp):
    cities = osm.cities(icp)[:4] or [(icp.get("target_locations") or [""])[0]]
    parts = [p.strip() for seg in (icp.get("target_buyer_segments") or []) for p in re.split(r"[/&,;]", seg) if len(p.strip()) > 3]
    terms = parts[:8] or list(icp.get("target_keywords") or [])[:4]
    return [(f"{t} {c} {SUFFIX[(i + j) % 3]}".strip(), c) for i, t in enumerate(terms) for j, c in enumerate(cities)][:32]

def _from_web(icp, s, ok, seen, workers=6):
    words, cc, out, segs = _words(icp), geo.country(icp), [], icp.get("target_buyer_segments") or icp.get("target_keywords") or []
    st, qs = {"roots": 0, "contact": 0, "kept": 0}, _queries(icp)
    with ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(qs), workers):
            if not ok(): break
            batch = qs[i:i + workers]
            found = list(ex.map(lambda qc: search.search(s, qc[0], cc) if ok() else [], batch))
            todo = {}
            for (q, city), urls in zip(batch, found):
                for r in urls:
                    if web.domain(r) not in seen and web.domain(r) not in todo: todo[web.domain(r)] = (r, city)
            st["roots"] += len(todo)
            items = list(todo.items())
            pages = list(ex.map(lambda it: web.contacts(s, it[1][0]) if ok() else None, items))
            for (d, (root, city)), got in zip(items, pages):
                if not got or d in seen or not (got["email"] or got["phone"]): continue
                st["contact"] += 1
                name = (got["name"] or re.split(r"\s[|\-–:]\s", got["title"])[0]).strip()
                if not name or web.LISTY.search(got["title"]) or not any(w in (got["text"] + " " + d).lower() for w in words): continue
                seen.add(d); st["kept"] += 1
                out.append((name, got, next((x for x in segs if any(w in x.lower() for w in words)), segs[0] if segs else ""), city))
    log.warning("b2b web: sites_found=%d with_contact=%d kept=%d", st["roots"], st["contact"], st["kept"])
    return out

def fetch(icp, deadline, s=None, workers=6):
    """Returns signal dicts for real businesses (each with a public contact). Never raises; stops at `deadline` (epoch secs)."""
    s, ok, icp = s or http.session(), (lambda: time.time() < deadline), icp or {}
    s.deadline = deadline
    cap, sigs, seen = max(60, 3 * int(icp.get("target_lead_count") or 20)), [], set()
    try:
        pairs = _from_osm(icp, s, ok)[:cap]
        log.warning("b2b osm: businesses=%d", len(pairs))
        with ThreadPoolExecutor(workers) as ex:
            for (b, seg), c in zip(pairs, ex.map(lambda p: _fill(s, p[0]) if ok() else {"email": "", "phone": "", "website": ""}, pairs)):
                key = web.domain(c["website"]) or b["company"].lower()
                if key in seen or not (c["email"] or c["phone"]): continue
                seen.add(key); sigs.append(_signal(b["company"], b["category"], b["city"], seg, c, f"osm:{b['osm']}"))
    except Exception:
        pass
    try:
        for name, got, seg, city in (_from_web(icp, s, ok, seen) if len(sigs) < cap else []):
            sigs.append(_signal(name, "company website", city, seg, got, got["website"]))
    except Exception:
        pass
    log.warning("b2b discovery: %d signals (osm+web)", len(sigs))
    return sigs[:cap]
