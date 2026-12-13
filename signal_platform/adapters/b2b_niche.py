"""Core-niche gate for B2B leads (pure functions, no I/O). A buyer-segment phrase like "Toy Wholesalers" has one CORE word (toy) and one
GENERIC modifier (wholesalers). Run evidence: segment words of 3 letters were dropped and generic modifiers matched by prefix, so chemical,
food and spice distributors were saved as "toy wholesalers". Here only core words count, short words match as whole words, and a company
whose own identity names a different industry (chemical, pharma, food, spice, textile, steel ...) is `off_industry` unless the brief names it.
Every rule is a generic word list; there are no site lists."""
import re

GENERIC = frozenset({
    "wholesaler", "wholesalers", "wholesale", "supplier", "suppliers", "supply", "manufacturer", "manufacturers", "manufacturing", "distributor",
    "distributors", "distribution", "dealer", "dealers", "trader", "traders", "trading", "exporter", "exporters", "export", "importer", "importers",
    "import", "vendor", "vendors", "company", "companies", "agency", "agencies", "services", "service", "india", "indian", "best", "top", "near",
    "me", "and", "the", "for", "of", "in", "with", "other", "others", "private", "limited", "pvt", "ltd", "llp", "business", "businesses",
    "buyers", "buyer", "clients", "client", "firms", "firm", "group", "enterprises", "enterprise", "store", "stores", "shop", "shops", "bulk",
    "retailer", "retailers", "retail", "brands", "brand", "products", "product", "solutions", "owners", "owner", "chains", "chain", "large",
    "small", "local", "new", "b2b", "online", "offline", "corporate", "corporates", "industry", "industries"})
OTHER_INDUSTRY = re.compile(
    r"\b(?:chem(?:ical)?s?|pharma\w*|drugs?|medicines?|foods?|spices?|masala|grocer\w*|rice|flour|dal|edible oils?|beverages?|dairy|"
    r"textiles?|fabrics?|yarns?|garments?|steel|iron|metals?|alloys?|cement|plastics? (?:raw|granules?)|polymers?|fertili[sz]ers?|pesticides?|"
    r"agro|seeds?|petro\w*|lubricants?|auto ?parts|tyres?|electricals?|hardware|paints?|solar|logistics|freight|packaging)\b", re.I)
DOMAIN_STEMS = ("chem", "pharma", "food", "spice", "masala", "textile", "fabric", "steel", "cement", "polymer", "petro")

def words(part):
    """Core words of one segment / keyword phrase: lower-case, 3+ letters, not a generic modifier."""
    return [w for w in re.findall(r"[a-z]{3,}", str(part).lower()) if w not in GENERIC]

def _rx(w):
    """Whole-word match for short words (toy -> toy / toys, never toyota); prefix match from the word start for longer ones."""
    w = w[:-1] if w.endswith("s") and len(w) > 4 else w      # malls -> mall, builders -> builder
    return re.compile(rf"\b{re.escape(w)}(?:s|es)?\b" if len(w) <= 4 else rf"\b{re.escape(w[:5])}", re.I)

def hits(ws, text):
    """How many of the core words `ws` appear in `text`."""
    return sum(1 for w in ws if _rx(w).search(text or ""))

def core_terms(icp):
    """Every core word of the brief: buyer segments, target keywords and sub-niche / offering phrases (deduped, order kept)."""
    src = [*(icp.get("target_buyer_segments") or []), *(icp.get("target_keywords") or []), icp.get("client_offering") or "",
           str(icp.get("sub_niche") or "").replace("_", " ")]
    return list(dict.fromkeys(w for s in src for w in words(s)))

def phrases(icp):
    """Core-word lists, one per segment part / keyword / offering phrase ("Real Estate Builders" -> [real, estate, builders])."""
    src = [*(icp.get("target_buyer_segments") or []), *(icp.get("target_keywords") or []), icp.get("client_offering") or ""]
    return [ws for ws in (words(p) for s in src for p in re.split(r"[/&,;|]", str(s))) if ws]

def matches(icp, text):
    """True when at least one brief phrase is present: half or more of its core words ("real estate builders" needs two of three, so a
    lone "real" or "estate" never counts; "soft toy" is met by "toy")."""
    return any(hits(ws, text) * 2 >= len(ws) for ws in phrases(icp))

def foreign(icp, ident, domain=""):
    """The other industry the company's own name / title (`ident`) or its domain names, when the brief never mentions it; else ''."""
    brief = " ".join(core_terms(icp))
    found = [m.group(0).lower() for m in OTHER_INDUSTRY.finditer(ident or "")] + [d for d in DOMAIN_STEMS if d in (domain or "").lower()]
    for w in found:
        if not re.search(rf"\b{re.escape(w[:4])}", brief): return w
    return ""

def off_industry(icp, ident, head, domain=""):
    """True when the company is not in the campaign's niche: no core term in its first-party identity + opening text (`head`), or its own
    name / title / domain names another industry and no core term. A brief with only generic modifiers (no core word) cannot be checked."""
    terms = core_terms(icp)
    if not terms: return False
    return not matches(icp, head) or (bool(foreign(icp, ident, domain)) and not hits(terms, f"{ident} {domain}"))
