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
    r"agro|seeds?|petro\w*|lubricants?|auto ?parts|tyres?|electricals?|hardware|paints?|solar|logistics|freight|packaging|"
    r"web ?(?:design\w*|develop\w*)|website\w*|software|seo|digital marketing|it services|recruit\w*|staffing|hiring|placements?|magazines?)\b", re.I)
# Not the niche even though a niche word follows: "web developers" are not real estate developers, "app development" is not construction.
NOT_NICHE = re.compile(r"\b(?:web|website|software|app|apps|mobile app|android|ios|game|wordpress|shopify|php|full ?stack|front ?end|back ?end|"
                       r"python|java|react|seo|it)\s+(?:developers?|development|developing)\b", re.I)
# Vertical synonyms (singular / plural) a brief's core word switches on: a toy brief also counts plush, dolls, kids games, play zones; a
# construction brief also counts builders, architects, interiors, plots, townships, turnkey, contractors, modular kitchens, real estate.
VERTICALS = {
    "toys": (re.compile(r"\b(?:toys?|plush|dolls?|play|playground|playzones?|preschools?|daycares?)\b", re.I),
             re.compile(r"\b(?:toys?|plush\w*|soft toys?|wooden toys?|kids?'?\s*games?|play[\s-]?(?:zones?|areas?|schools?|equipment)|playgrounds?|"
                        r"educational (?:games?|toys?)|board games?|dolls?|baby products?)\b", re.I)),
    "construction": (re.compile(r"\b(?:builders?|developers?|construction|contractors?|architects?|interiors?|real estate|plots?|townships?|civil)\b", re.I),
                     re.compile(r"\b(?:builders?|developers?|architects?|architecture|interiors?|interior design\w*|plots?|townships?|turnkey|"
                                r"contractors?|modular kitchens?|real estate)\b", re.I)),
}
DOMAIN_STEMS = ("chem", "pharma", "food", "spice", "masala", "textile", "fabric", "steel", "cement", "polymer", "petro")

def words(part):
    """Core words of one segment / keyword phrase: lower-case, 3+ letters, not a generic modifier."""
    return [w for w in re.findall(r"[a-z]{3,}", str(part).lower()) if w not in GENERIC]

def _rx(w):
    """Whole-word match for short words (toy -> toy / toys, never toyota); stem match from the word start for longer ones, the stem being all
    but the last two letters and at least five (builder -> build..., interior -> interi..., so "international" is never an interior)."""
    w = w[:-1] if w.endswith("s") and len(w) > 4 else w      # malls -> mall, builders -> builder
    return re.compile(rf"\b{re.escape(w)}(?:s|es)?\b" if len(w) <= 4 else rf"\b{re.escape(w[:max(5, len(w) - 2)])}", re.I)

def _clean(text):
    return NOT_NICHE.sub(" ", text or "")

def hits(ws, text):
    """How many of the core words `ws` appear in `text` ("web developers" never counts as developers)."""
    t = _clean(text)
    return sum(1 for w in ws if _rx(w).search(t))

def verticals(icp):
    """Synonym patterns of every vertical the brief's own core words switch on (toys, construction); [] for other briefs."""
    brief = " ".join(core_terms(icp))
    return [syn for trig, syn in VERTICALS.values() if trig.search(brief)]

def vhit(icp, text):
    """True when a synonym of one of the brief's verticals is in `text` (whole word, singular or plural)."""
    t = _clean(text)
    return any(syn.search(t) for syn in verticals(icp))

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
    return any(hits(ws, text) * 2 >= len(ws) for ws in phrases(icp)) or vhit(icp, text)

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
    own = f"{ident} {domain}"
    return not matches(icp, head) or (bool(foreign(icp, ident, domain)) and not (hits(terms, own) or vhit(icp, own)))
