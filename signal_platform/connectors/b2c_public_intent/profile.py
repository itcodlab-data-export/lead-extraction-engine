"""Campaign profile for public buyer-intent discovery. Everything is read from the campaign's own ICP (keywords, offering, locations):
cities, corridors/areas, the asset being bought, legal terms and the budget band. No client, city or site list is hard-coded here."""
import re
from signal_platform.adapters import b2b_geo as geo
from signal_platform.packs import localities, regions

NAME = "b2c_public_intent"
LEGAL_KNOWN = frozenset({"nmrda", "rl", "rera", "dtcp", "mmrda", "pmrda", "hmda", "bda", "bbmp", "cmda", "dda", "rda", "ts"})
STOP = frozenset({"looking", "for", "the", "and", "near", "around", "best", "area", "areas", "buy", "buying", "want", "plan", "planning", "good", "road", "roads", "expressway",
                  "highway", "sanctioned", "sanction", "approved", "lakh", "lakhs", "lac", "lacs", "crore", "budget", "under", "price", "prices", "with", "from", "that", "this", "your",
                  "residential", "commercial", "affordable", "ready", "new", "city", "town", "nagar", "colony", "east", "west", "north", "south", "central", "india", "real", "estate"})
COUNTRY_WORDS = frozenset({"india", "usa", "us", "uk", "uae", "united", "states", "kingdom", "emirates", "any", "worldwide", "global"})
SYNONYMS = {"plot": ("plots", "land", "layout", "layouts"), "flat": ("flats", "apartment", "apartments"), "house": ("houses", "home", "homes", "villa", "villas")}
TOPIC_WORDS = frozenset([*SYNONYMS, *(w for v in SYNONYMS.values() for w in v)])   # an asset word ("Flat", "2BHK") is never a place
UNIT = {"l": 1.0, "lac": 1.0, "lacs": 1.0, "lakh": 1.0, "lakhs": 1.0, "cr": 100.0, "crore": 100.0, "crores": 100.0}
MONEY = re.compile(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr|l)\b", re.I)
INDIAN_DIGITS = re.compile(r"\b(\d{1,2}),(\d{2}),(\d{3})\b")

def money_values(text):
    """Every amount in lakh found in `text` ('25 lakhs', '25L', '1.2 cr', '25,00,000')."""
    out = [float(n) * UNIT[u.lower()] for n, u in MONEY.findall(text or "")]
    out += [int(a + b + c) / 1e5 for a, b, c in INDIAN_DIGITS.findall(text or "")]
    return out

def _cities(icp):
    out = []
    for loc in icp.get("target_locations") or []:
        inner = re.findall(r"\(([^)]*)\)", str(loc))
        head = re.split(r"[,(]", str(loc))[0]                     # "Nagpur (MIHAN, Besa)": the city itself is a place too
        parts = [head] + ([p for p in re.split(r"[,/&;]", ",".join(inner))] if inner else [])
        out += [p.strip().lower() for p in parts if p.strip() and p.strip().lower() not in COUNTRY_WORDS]
    whole = [str(loc).strip() for loc in icp.get("target_locations") or []]           # a WHOLE entry naming a state ("Maharashtra") adds its main
    out += [c for c in regions.extra(geo.country(icp), whole) if c not in out]         # cities, so a Pune buyer counts; "Nagpur, Maharashtra" stays Nagpur
    return list(dict.fromkeys(out))

def query_places(prof, rnd):
    """Places this burst's searches name: the brief's first place always, plus one more of its places / expanded state cities, rotated by
    burst, so a state-wide brief asks about Pune, Nashik ... in turn instead of the first city every burst."""
    c = list(prof.get("cities") or ())
    return c[:1] + ([c[1 + rnd % (len(c) - 1)]] if len(c) > 1 else [])

def _texts(icp):
    off = str(icp.get("client_offering") or "")
    paren = [x for grp in re.findall(r"\(([^)]*)\)", off) for x in re.split(r"[,;/]", grp)]
    return [str(k) for k in icp.get("target_keywords") or []] + paren, re.sub(r"\([^)]*\)", " ", off)

def _words(texts):
    return [w for t in texts for w in re.findall(r"[A-Za-z0-9]+", t.replace("-", " "))]

def build(icp):
    """dict: cities, country, corridors, assets, core (asset variants), legal, budget (lo, hi, centre in lakh) or None, offering, label, and the
    industry pack's extra phrases / scopes / portals / local-development words (empty without a pack)."""
    from signal_platform.packs import registry
    icp = registry.apply(icp or {})
    pk = icp.get("_pack") or {}
    cities = _cities(icp)
    texts, off = _texts(icp)
    cap = {w.lower() for w in _words(texts) if (w[0].isupper() and w[1:].islower()) or w.isupper()}
    legal = sorted(w for w in (x.lower() for x in _words(texts + [off])) if w in LEGAL_KNOWN)
    skip = STOP | set(cities) | LEGAL_KNOWN
    country = geo.country(icp)
    corridors = sorted(w for w in cap if len(w) > 3 and w not in skip and w.isalpha() and w not in TOPIC_WORDS and w not in (pk.get("topic") or ()))
    corridors += [x for x in localities.of(country, cities) if x not in corridors]   # Besa / MIHAN / Wardha Road are Nagpur too
    freq = {}
    for w in (x.lower() for x in _words([str(k) for k in icp.get("target_keywords") or []])):
        if len(w) > 2 and w not in skip and w not in corridors and not w.isdigit() and w not in {"for", "buy"}: freq[w] = freq.get(w, 0) + 1
    assets = sorted(freq, key=lambda w: (w not in SYNONYMS, -freq[w], w))[:4]
    core = [w for a in assets for w in (a, *SYNONYMS.get(a, (a + "s",)))] + [str(w).lower() for w in pk.get("topic") or ()]
    core = list(dict.fromkeys(core))                     # every asset the buyer may ask about (plot AND flat), plus the pack's topic words
    segs = [str(x) for x in icp.get("target_buyer_segments") or []]   # "Home buyers with Rs 24L budget": the budget often lives here
    amounts = money_values(" ".join(texts + segs) + " " + off)
    c = sorted(amounts)[len(amounts) // 2] if amounts else None
    budget = (round(c * 0.6, 1), round(c * 1.4, 1), c) if c else None
    return {"cities": cities, "country": country, "corridors": corridors, "assets": assets, "core": core, "legal": legal, "budget": budget,
            "offering": re.sub(r"\s+", " ", off).strip(" ,.-")[:90], "label": (cities or [""])[0].title(),
            "phrases": list(pk.get("phrases") or ()), "scopes": list(pk.get("scopes") or ()), "portals": list(pk.get("portals") or ()),
            "dev": list(pk.get("dev") or ()), "tours": list(pk.get("tours") or ()), "sub_niche": pk.get("sub_niche")}
