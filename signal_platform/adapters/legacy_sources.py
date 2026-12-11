"""Read-only adapters over the legacy extraction engine (SIG-18). Imports and calls legacy functions; never edits them.
Every legacy HTTP request goes through the SSRF-pinned transport mounted on the legacy session object at runtime.
Output: Signal "items" -> candidates that feed settle.settle_accepted_item_atomic (7-gate routing, credits, locks)."""
import datetime as dt, hashlib, os, sys, time
from signal_platform.adapters import b2b_discovery
from signal_platform.connectors import b2c_public_intent

ICP_CONNECTORS = (b2b_discovery.NAME, b2c_public_intent.NAME)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
COUNTRY = {"US": "US", "INDIA": "IN"}
_installed = False

def install_ssrf_guard(adapter=None):
    """Mount the pinned SSRF adapter on legacy core.net's shared requests.Session (no legacy file is modified)."""
    global _installed
    from core import net
    from signal_platform.security import pinned_http
    pinned_http.install(net._S, adapter); _installed = True
    return net._S

def _registry():
    from sources import hiring, funding, shopify, batch1, batch2
    reg = {"hiring": lambda deadline: hiring.fetch(), "funding": lambda deadline: funding.fetch(),
           "shopify": lambda deadline: shopify.fetch([])}
    for name, fn in tuple(batch1.SOURCES) + tuple(batch2.SOURCES):
        reg[name] = (lambda f: (lambda deadline: f(deadline=deadline)))(fn)
    return reg

def run_connector(name, budget_sec=120, icp=None, sink=None, rnd=0, skip=()):
    """Run one legacy source (or an ICP-driven connector: b2b_business_discovery, b2c_public_intent) in isolation.
    Returns (signals, error_code or None). Never raises."""
    if name in ICP_CONNECTORS:
        mod = b2b_discovery if name == b2b_discovery.NAME else b2c_public_intent
        try:
            return mod.fetch(icp or {}, time.time() + budget_sec, sink=sink, rnd=rnd, skip=skip), None
        except Exception as e:
            return [], type(e).__name__
    if not _installed: install_ssrf_guard()
    try:
        fn = _registry()[name]
    except KeyError:
        return [], "UNKNOWN_CONNECTOR"
    except Exception as e:                      # missing legacy dependency etc. must fail this connector only
        return [], type(e).__name__
    try:
        return list(fn(time.time() + budget_sec) or []), None
    except Exception as e:                      # one source failing never stops the run
        return [], type(e).__name__

def _h(*parts):
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:32]

def to_item(sig, now=None):
    """Legacy signal dict -> Signal item (stable ids, fingerprint, timestamp)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return {"source_item_id": _h(sig.get("source_platform"), sig.get("source_url"), sig.get("company")),
            "signal_fingerprint": _h(sig.get("signal"), sig.get("source_url"), sig.get("evidence")),
            "signal_occurred_at": sig.get("occurred_at") or now, "company_name": sig.get("company"), "domain_hint": sig.get("domain_hint") or "",
            "country_code": COUNTRY.get(str(sig.get("country", "")).upper()), "signal": sig.get("signal"),
            "people": list(sig.get("people") or []), "contact": sig.get("contact"), "outreach": sig.get("outreach"),
            "quality": sig.get("quality")}

def _contact_candidates(item):
    """b2b_business_discovery / b2c_public_intent items already carry a real public contact: build the candidate without legacy auditing.
    B2B: a company email or phone. B2C public intent: only the public thread URL (no email/phone is ever required or invented)."""
    from signal_platform.adapters import b2b_web
    c = item["contact"]
    if not (c.get("email") or c.get("phone") or c.get("profile_url")): return []
    dom = b2b_web.domain(c.get("website") or "") or (c["email"].split("@")[1] if c.get("email") else None)
    return [{"company_domain": dom, "company_name": item["company_name"], "full_name": None, "role_title": "Business contact",
             "email": c.get("email") or None, "phone": c.get("phone") or None, "profile_url": c.get("profile_url"), "origin_class": "PUBLIC_SIGNAL",
             "country_code": item["country_code"], "signal_fingerprint": item["signal_fingerprint"],
             "signal_occurred_at": item["signal_occurred_at"], "industry_hint": item["signal"], "outreach": item.get("outreach"),
             "quality": item.get("quality")}]

def enrich(item):
    """Legacy audit + stakeholders + email pattern -> list of PUBLIC_SIGNAL candidates (no SMTP probing)."""
    if item.get("contact") is not None: return _contact_candidates(item)
    if not _installed: install_ssrf_guard()
    from core import auditor, stakeholders, contacts, verifier
    a = auditor.audit(item["company_name"], item["domain_hint"])
    if not a: return []
    scraped = sorted(set(a["emails"]) | set(contacts.deep_emails(a["root"], a["domain"], a.get("html", ""))))
    people = stakeholders.extract(a["root"], item["people"])
    pattern = verifier.detect_pattern(scraped, people, a["domain"])
    out = []
    for p in people:
        parts = p["name"].split()
        perms = verifier.permutations(parts[0], parts[-1], a["domain"]) if len(parts) >= 2 else {}
        email = next((e for e in scraped if perms and e in perms.values()), None) or (perms.get(pattern) if pattern else None)
        if not email and not p.get("linkedin"): continue
        out.append({"company_domain": a["domain"], "company_name": item["company_name"], "full_name": p["name"],
                    "role_title": p.get("role"), "email": email, "phone": None, "profile_url": p.get("linkedin"),
                    "origin_class": "PUBLIC_SIGNAL", "country_code": item["country_code"],
                    "signal_fingerprint": item["signal_fingerprint"], "signal_occurred_at": item["signal_occurred_at"],
                    "industry_hint": a.get("industry")})
    return out
