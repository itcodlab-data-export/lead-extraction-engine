"""Universal ₹0 B2B Business Discovery connector (`b2b_business_discovery`). Works for ANY client ICP (offering, buyer segments,
keywords, locations) with no paid key: Candidates come from Serper intent queries (key) or public search engines / OSM (fallback); every one is
enriched on its own website and kept only if b2b_intent.judge passes (buyer segment + buying trigger + country proof + contact). Output = legacy-style signal dicts carrying a real `contact` (email / phone / website) read from public
sources; nothing is invented. Pure orchestration: HTTP lives in b2b_http, parsing in b2b_osm / b2b_web."""
import logging, re, time
from concurrent.futures import ThreadPoolExecutor
from signal_platform.adapters import b2b_geo as geo, b2b_http as http, b2b_intent as intent, b2b_osm as osm, b2b_search as search, b2b_serper as serper, b2b_web as web

NAME = "b2b_business_discovery"
log = logging.getLogger("signal.b2b")

SUFFIX = ("contact", "email", "enquiry")

def _queries(icp):
    cities = osm.cities(icp)[:4] or [(icp.get("target_locations") or [""])[0]]
    parts = [p.strip() for seg in (icp.get("target_buyer_segments") or []) for p in re.split(r"[/&,;]", seg) if len(p.strip()) > 3]
    terms = parts[:8] or list(icp.get("target_keywords") or [])[:4]
    return [(f"{t} {c} {SUFFIX[(i + j) % 3]}".strip(), c) for i, t in enumerate(terms) for j, c in enumerate(cities)][:32]

def _engines(icp, s, cc, ok, workers):
    """Fallback without SERPER_API_KEY: geo-locked public search engines (results still pass the full intent gate)."""
    qs, out, seen = _queries(icp), [], set()
    with ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(qs), workers):
            if not ok(): break
            for (q, city), urls in zip(qs[i:i + workers], ex.map(lambda qc: search.search(s, qc[0], cc) if ok() else [], qs[i:i + workers])):
                for r in urls:
                    if web.domain(r) not in seen: seen.add(web.domain(r)); out.append({"root": r, "city": city, "seg": "", "snippet": "", "link": r})
    return out

def _osm(icp, s, ok):
    out = []
    for b in osm.search(icp, s, ok):
        if b["website"].startswith("http"): out.append({"root": b["website"].rstrip("/"), "city": b["city"], "seg": "", "snippet": "", "link": b["website"], "phone": b["phone"]})
    return out

def _signal(name, c, got, r):
    seg = r["segment"]
    return {"source_platform": NAME, "source_url": got["website"], "company": name, "country": "INDIA", "people": [],
            "signal": f"{name} - {seg} in {c['city']} | intent: {r['type']} - {r['snippet']}", "evidence": c.get("link") or got["website"],
            "domain_hint": web.domain(got["website"]), "contact": {"email": got["email"], "phone": r["phone"], "website": got["website"]},
            "intent_signal_type": r["type"], "evidence_snippet": r["snippet"], "intent_score": r["score"], "segment": seg}

def _judge(icp, cc, cands, s, ok, seen, cap, workers):
    out, st = [], {"roots": len(cands), "contact": 0}
    with ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(cands), workers * 2):
            if not ok() or len(out) >= cap: break
            batch = [c for c in cands[i:i + workers * 2] if web.domain(c["root"]) not in seen]
            for c, got in zip(batch, ex.map(lambda c: web.contacts(s, c["root"]) if ok() else None, batch)):
                if not got or not (got["email"] or got["phone"] or c.get("phone")): continue
                st["contact"] += 1
                name = (got["name"] or re.split(r"\s[|\-–:]\s", got["title"])[0]).strip()
                if not name or web.LISTY.search(got["title"]): continue
                r = intent.judge(icp, cc, c, got)
                if r: seen.add(web.domain(c["root"])); out.append(_signal(name, c, got, r))
    log.warning("b2b web: sites_found=%d with_contact=%d kept=%d", st["roots"], st["contact"], len(out))
    return out

def fetch(icp, deadline, s=None, workers=6):
    """Returns intent-verified signal dicts for real buyers (each with a public contact). Never raises; stops at `deadline` (epoch secs)."""
    s, ok, icp = s or http.session(), (lambda: time.time() < deadline), icp or {}
    s.deadline, cc = deadline, geo.country(icp)
    cap, sigs, seen = max(60, 3 * int(icp.get("target_lead_count") or 20)), [], set()
    try:
        cands = serper.candidates(icp, s, cc, ok, 8) or _engines(icp, s, cc, ok, workers)
        log.warning("b2b candidates=%d", len(cands))
        sigs = _judge(icp, cc, cands, s, ok, seen, cap, workers)
        if len(sigs) < cap and ok():
            sigs += _judge(icp, cc, _osm(icp, s, ok), s, ok, seen, cap - len(sigs), workers)
    except Exception:
        pass
    log.warning("b2b discovery: %d signals", len(sigs))
    return sigs[:cap]
