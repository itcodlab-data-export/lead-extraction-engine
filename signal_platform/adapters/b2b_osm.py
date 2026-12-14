"""Source A: OpenStreetMap Overpass (₹0, no key). Real commercial establishments matching the client's buyer segments in the
client's cities, with name / website / phone / email / address tags exactly as mapped by volunteers. Pure parsing + one POST."""
import json, logging, re
from signal_platform.adapters import b2b_http as http

log = logging.getLogger("signal.b2b")

ENDPOINTS = ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
             "https://overpass.private.coffee/api/interpreter", "https://overpass.openstreetmap.fr/api/interpreter",
             "https://overpass.osm.ch/api/interpreter", "https://overpass.nchc.org.tw/api/interpreter")
CATEGORIES = (  # (trigger words in segment/keyword text, label, OSM tag filters)
    (("builder", "developer", "real estate", "construction", "property"), "real estate builder developer",
     (("office", "estate_agent"), ("office", "construction_company"), ("craft", "builder"), ("office", "property_management"))),
    (("preschool", "daycare", "kindergarten", "nursery", "creche", "play school"), "preschool daycare kindergarten",
     (("amenity", "kindergarten"), ("amenity", "childcare"))),
    (("toy", "wholesale", "wholesaler", "gift", "gifting"), "toy gift wholesaler shop",
     (("shop", "toys"), ("shop", "gift"), ("shop", "wholesale"))),
    (("mall", "shopping"), "shopping mall", (("shop", "mall"),)),
    (("hotel", "resort", "hospitality"), "hotel resort", (("tourism", "hotel"), ("tourism", "resort"))),
    (("corporate", "hr ", "office", "company", "companies"), "corporate office", (("office", "company"),)),
    (("play zone", "playzone", "amusement", "kids", "indoor play"), "kids play zone",
     (("leisure", "indoor_play"), ("leisure", "amusement_arcade"), ("leisure", "playground"))),
    (("architect",), "architect", (("office", "architect"),)),
    (("interior",), "interior design studio", (("shop", "interior_decoration"), ("craft", "interior_work"))),
    (("interior", "tile", "kitchen", "modular"), "tile and kitchen showroom", (("shop", "tiles"), ("shop", "kitchen"))),
)
CORPORATE, ASKS_CORPORATE = CATEGORIES[5], (" corporate", " hr ", " human resource")
# F13: the client used to wait 6 s for a query that asked the server for 25 s, so a busy mirror always lost; and the first silent place
# ended OSM for the burst. The server now gets a shorter budget than the client wait, each place tries 2 mirrors, 3 silent places in a row stop.
OSM_TIMEOUT, SERVER_TIMEOUT, MIRRORS_PER_CITY, DEAD_STOP = 20, 15, 2, 3
SAFE_CITY = re.compile(r"^[A-Za-z][A-Za-z .\-]{1,38}$")
COUNTRIES = {"india", "in", "ncr", "pan india"}

def categories(icp):
    text = " " + " ".join((icp.get("target_buyer_segments") or []) + (icp.get("target_keywords") or [])).lower().replace("/", " ") + " "
    hit = [c for c in CATEGORIES if any(w in text for w in c[0])]
    if CORPORATE in hit and len(hit) > 1 and not any(w in text for w in ASKS_CORPORATE):   # F12: "construction company" is not an office brief
        hit.remove(CORPORATE)
    return hit or [CORPORATE]

def cities(icp, cap=10):
    """The brief's places (as written), then the main cities of a state it names, or the country's metros when it names only the country:
    A "Maharashtra" entry gives Maharashtra, Mumbai, Pune, Nagpur ... instead of one place word for every query of the run."""
    from signal_platform.adapters import b2b_geo as geo
    from signal_platform.packs import regions
    out, raw = [], [str(loc).strip() for loc in icp.get("target_locations") or []]   # a WHOLE entry that is a state expands; the state
    for loc in icp.get("target_locations") or []:                                    # in "Nagpur, Maharashtra" only qualifies the city
        for part in re.split(r"[,;()/]", str(loc)):
            p = re.sub(r"\bNCR\b", "", part, flags=re.I).strip()
            if SAFE_CITY.match(p) and p.lower() not in COUNTRIES and p not in out: out.append(p)
    have = {p.lower() for p in out}
    out += [c.title() for c in regions.extra(geo.country(icp), raw) if c not in have]
    return list(dict.fromkeys(out))[:cap]

def query(city, cats, limit=40):
    flt = "".join(f'nwr(area.a)["{k}"="{v}"]["name"];' for c in cats for k, v in c[2])
    return f'[out:json][timeout:{SERVER_TIMEOUT}];area["name"="{city}"]["boundary"="administrative"]->.a;({flt});out tags center {limit};'

def parse(data, city, label_for):
    out = []
    for el in (data or {}).get("elements", []):
        t = el.get("tags") or {}
        name = (t.get("name") or "").strip()
        if not name: continue
        site = t.get("website") or t.get("contact:website") or t.get("url") or ""
        out.append({"company": name, "website": site, "email": (t.get("email") or t.get("contact:email") or "").split(";")[0].strip(),
                    "phone": (t.get("phone") or t.get("contact:phone") or "").split(";")[0].strip(), "city": t.get("addr:city") or city,
                    "address": " ".join(filter(None, (t.get("addr:housenumber"), t.get("addr:street")))),
                    "category": label_for(t), "osm": f"{el.get('type', 'node')}/{el.get('id')}"})
    return out

def search(icp, s, deadline_ok=lambda: True, per_city=40):
    cats, res = categories(icp), []
    def label_for(tags):
        for c in cats:
            if any(tags.get(k) == v for k, v in c[2]): return c[1]
        return cats[0][1]
    from signal_platform.adapters import b2b_geo as geo
    from signal_platform.packs import regions
    cc, dead = geo.country(icp), 0
    places = [c for c in cities(icp, cap=14) if not regions.is_state(cc, c) and not regions.is_country(cc, c)][:10]   # never a whole state
    for i, city in enumerate(places):
        if not deadline_ok() or dead >= DEAD_STOP: break
        for ep in [ENDPOINTS[(i + k) % len(ENDPOINTS)] for k in range(MIRRORS_PER_CITY)]:
            raw = http.post_text(s, ep, data={"data": query(city, cats, per_city)}, timeout=OSM_TIMEOUT)
            try: data = json.loads(raw) if raw else None
            except ValueError: data = None
            if isinstance(data, dict) and "elements" in data:
                res += parse(data, city, label_for); dead = 0; break
            log.warning("osm endpoint %s gave no data (%s)", ep.split("/")[2], "banned/error" if raw else "no response")
        else: dead += 1
    return res
