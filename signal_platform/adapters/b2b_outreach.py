"""Cold-outreach intelligence for one accepted lead (pure, no I/O). Every field is derived from the page text, the ICP and the
matched trigger; nothing is invented. Returns the six saved fields: signal_reason_type, pain_or_achievement, matched_terms,
evidence_snippet (<=240 chars), source_url, outreach_hook."""
import re

REASONS = ("New Project Launch", "Play-Zone / Amenity Need", "Expansion / Franchise", "Bulk / Corporate Gifting", "Active Hiring",
           "Pain Point", "Achievement / Growth", "Direct B2B Buyer Match")
EXTRA = r"play[- ]?zone|play area|kids? zone|amenit\w+|corporate gift\w*|gift hampers?|franchise|bulk (?:orders?|supply)|wholesale|distributor\w*|hiring|new launch|new branch|expansion"
PAIN = re.compile(r"shortage|delay\w*|difficult\w*|struggl\w+|looking for (?:a )?(?:supplier|vendor|partner)|need(?:s|ed)? (?:a )?(?:supplier|vendor)|requirement", re.I)

def _terms(icp, text):
    words = {w for k in (icp.get("target_keywords") or []) for w in re.findall(r"[a-z]{4,}", str(k).lower())}
    found = {m.group(0).lower() for m in re.finditer(EXTRA, text, re.I)}
    found |= {w for w in words if re.search(r"\b" + re.escape(w[:5]), text, re.I) and w not in {"bulk", "zone"}}
    return sorted(found)[:8]

def reason(typ, text, segment):
    t = text.lower()
    if PAIN.search(text): return "Pain Point"
    if typ == "bulk_procurement": return "Bulk / Corporate Gifting" if re.search(r"gift", t) else "Direct B2B Buyer Match"
    if typ == "expansion_hiring": return "Active Hiring" if re.search(r"hiring|openings|join our team", t) and not re.search(r"franchise|expan", t) else "Expansion / Franchise"
    if typ == "new_launch":
        if re.search(r"play[- ]?zone|play area|kids? zone|amenit", t): return "Play-Zone / Amenity Need"
        return "New Project Launch" if re.search(r"builder|develop|real|project|infra", (segment or "").lower() + t[:300]) else "Achievement / Growth"
    return "Direct B2B Buyer Match"

def build(icp, name, segment, typ, snippet, text, source_url, city=""):
    snip = " ".join((snippet or "").split())[:240]
    rt = reason(typ, snip + " " + text[:600], segment)
    terms = _terms(icp, snip + " " + text)
    note = f"{name} ({segment or 'target buyer'}{', ' + city if city else ''}): {snip}"[:260]
    offer = (icp.get("client_offering") or ", ".join((icp.get("target_keywords") or [])[:2]) or "our offering").strip()[:90]
    angle = {"Pain Point": "the supply need on your page", "Achievement / Growth": "your recent growth", "Active Hiring": "your team growth",
             "Expansion / Franchise": "your expansion", "Bulk / Corporate Gifting": "your bulk and gifting requirement",
             "Play-Zone / Amenity Need": "the play and amenity space you are planning", "New Project Launch": "your new project",
             "Direct B2B Buyer Match": "your buying requirement"}[rt]
    hook = f"Hi {name} team, I noticed {angle} ({snip[:110].rstrip(' ,.-')}). We supply {offer}; happy to share a quick fit for {segment or 'your business'}."[:420]
    return {"signal_reason_type": rt, "pain_or_achievement": note, "matched_terms": terms, "evidence_snippet": snip,
            "source_url": source_url, "outreach_hook": hook}
