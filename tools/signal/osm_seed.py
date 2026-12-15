"""F16: free B2B discovery from the static OpenStreetMap file (Geofabrik western India), run on GitHub Actions.

Every public Overpass mirror refused the Render server, so the map source fed nothing. This job reads the static file instead (no API, no
rate limit), keeps construction / architect / interior businesses near Maharashtra cities that publish their own website, and hands them
to the Signal API as `seed_sites` of a normal B2B campaign (runner token -> short JWT). Render reads every seed with the same crawler,
niche gate, QA patterns and encryption as any other site. The public log gets numbers only: never a name, site, phone, email or token.

    python3 tools/signal/osm_seed.py --pbf western-zone.osm.pbf --max 600 [--post]      (env SIGNAL_RUNNER_TOKEN when --post)"""
import argparse, json, math, os, re, subprocess, sys, time, urllib.error, urllib.request
from urllib.parse import urlsplit

API = "https://signal-v23-api.onrender.com"
TAGS = {("office", "architect"): "architect", ("office", "construction_company"): "construction_company", ("craft", "builder"): "builder",
        ("craft", "interior_work"): "interior", ("craft", "interior_designer"): "interior", ("shop", "interior_decoration"): "interior",
        ("shop", "tiles"): "tiles_kitchen", ("shop", "kitchen"): "tiles_kitchen", ("office", "estate_agent"): "estate_agent",
        # F16c: building-supply shops and construction trades (the first probe found only 18 sites from the tags above)
        ("office", "engineer"): "construction_company", ("craft", "carpenter"): "interior", ("craft", "tiler"): "builder",
        ("craft", "stonemason"): "builder", ("craft", "glaziery"): "builder", ("craft", "window_construction"): "builder",
        ("craft", "metal_construction"): "builder", ("craft", "plasterer"): "builder", ("craft", "roofer"): "builder",
        ("shop", "hardware"): "supplier", ("shop", "doityourself"): "supplier", ("shop", "trade"): "supplier",
        ("shop", "building_materials"): "supplier", ("shop", "bathroom_furnishing"): "supplier", ("shop", "flooring"): "supplier",
        ("shop", "doors"): "supplier", ("shop", "windows"): "supplier", ("shop", "paint"): "supplier", ("shop", "glaziery"): "supplier"}
RANK = ("architect", "construction_company", "builder", "interior", "tiles_kitchen", "supplier", "estate_agent")   # brokers last
# A business-type place (any office, craft or industrial site, or a trade shop) also counts when its OWN name says what it does.
# Consumer shops and amenities never count by name ("Builders Bakery" stays out).
BY_NAME = (("construction_company", r"builders?|developers?|constructions?|infra(?:structure|projects?)?|contractors?|engineers?"),
           ("architect", r"architects?|architecture"), ("interior", r"interiors?|interior designers?|modular kitchens?|furnishers?"),
           ("supplier", r"tiles|ceramics?|plywood|laminates?|granite|marble|sanitary(?:ware)?|cement|tmt|steel|ready ?mix|hardware|glass|aluminium"),
           ("estate_agent", r"realty|realtors?|estates?|properties"))
BY_NAME_RE = [(c, re.compile(rf"\b(?:{pat})\b", re.I)) for c, pat in BY_NAME]
NAMEABLE = (("office", None), ("craft", None), ("industrial", None), ("shop", ("trade", "wholesale", "hardware")))
FREE_MAIL = ("gmail.", "googlemail.", "yahoo.", "ymail.", "rediffmail.", "rediff.", "hotmail.", "outlook.", "live.", "msn.", "icloud.",
             "me.com", "aol.", "protonmail.", "proton.me", "zoho.", "zohomail.", "mail.com", "gmx.", "yandex.", "inbox.")
FILTER = ["nwr/office", "nwr/craft", "nwr/industrial",
          "nwr/shop=interior_decoration,tiles,kitchen,hardware,doityourself,trade,wholesale,building_materials,bathroom_furnishing,"
          "flooring,doors,windows,paint,glaziery"]
NOT_OWN_SITE = ("facebook.", "instagram.", "linkedin.", "twitter.", "x.com", "youtube.", "youtu.be", "google.", "goo.gl", "wa.me", "whatsapp.",
                "justdial.", "indiamart.", "sulekha.", "wikipedia.", "bit.ly", "linktr.ee", "business.site", "99acres.", "magicbricks.", "housing.com")
CITIES = {"Mumbai": (72.878, 19.076), "Thane": (72.978, 19.218), "Navi Mumbai": (73.030, 19.033), "Kalyan": (73.136, 19.244),
          "Bhiwandi": (73.048, 19.281), "Vasai-Virar": (72.840, 19.391), "Palghar": (72.770, 19.697), "Panvel": (73.118, 18.989),
          "Alibag": (72.872, 18.641), "Lonavala": (73.406, 18.755), "Pune": (73.857, 18.520), "Pimpri-Chinchwad": (73.800, 18.630),
          "Baramati": (74.582, 18.152), "Satara": (74.018, 17.681), "Karad": (74.182, 17.290), "Sangli": (74.582, 16.852),
          "Kolhapur": (74.243, 16.705), "Ratnagiri": (73.312, 16.990), "Solapur": (75.906, 17.660), "Ahmednagar": (74.748, 19.095),
          "Nashik": (73.790, 19.998), "Dhule": (74.775, 20.904), "Jalgaon": (75.563, 21.008), "Aurangabad": (75.343, 19.876),
          "Jalna": (75.882, 19.835), "Beed": (75.760, 18.989), "Latur": (76.560, 18.409), "Osmanabad": (76.042, 18.186),
          "Nanded": (77.321, 19.138), "Parbhani": (76.760, 19.270), "Akola": (77.008, 20.700), "Amravati": (77.780, 20.937),
          "Yavatmal": (78.131, 20.390), "Wardha": (78.602, 20.745), "Nagpur": (79.088, 21.146), "Bhandara": (79.650, 21.167),
          "Gondia": (80.192, 21.462), "Chandrapur": (79.296, 19.962)}
RADIUS_KM = 40
BRIEF = {"connectors": ["b2b_business_discovery"], "credits": 200, "campaign_mode": "B2B", "max_waves": 4, "country_code": "IN",
         "state_slug": "maharashtra", "client_offering": "Construction and interior supply partner for builders, developers, architects and interior firms",
         "target_buyer_segments": ["Builders", "Interior studios", "Architects"],
         "target_keywords": ["builder", "real estate developer", "architect", "interior designer", "construction company", "contractor"],
         "target_locations": ["Maharashtra", "Nagpur, Maharashtra", "Pune, Maharashtra", "Mumbai, Maharashtra", "Nashik, Maharashtra",
                              "Aurangabad, Maharashtra", "Thane, Maharashtra", "India"],
         "target_lead_count": 100, "target_leads": 100, "required_contact_fields": ["email", "website"], "industry_pack": "in_home_construction",
         "sub_niche": "industry_b2b_suppliers"}
LIVE = ("CREATED", "VALIDATING", "RESERVED", "QUEUED", "RUNNING", "")
LIFECYCLE = ("RUNNING", "WAITING_QUOTA_AUTO_RESUME", "COMPLETED_GOAL_MET", "PAUSED", "EXHAUSTED_NEEDS_BROADER_SCOPE")   # logged as index+1 (0 = unknown)
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

def _tag_category(tags):
    return next((c for (k, v), c in TAGS.items() if tags.get(k) == v), None)

def _name_category(tags):
    if not any(tags.get(k) and (vals is None or tags.get(k) in vals) for k, vals in NAMEABLE): return None
    name = str(tags.get("name") or "")
    return next((c for c, rx in BY_NAME_RE if rx.search(name)), None)

def category(tags):
    return _tag_category(tags) or _name_category(tags)

def email_site(tags):
    """The business's own site behind its email domain; never a free mail provider."""
    raw = str(tags.get("email") or tags.get("contact:email") or "").split(";")[0].strip().lower()
    m = re.fullmatch(r"[^@\s]+@([a-z0-9-]+(?:\.[a-z0-9-]+)+)", raw)
    if not m: return ""
    host = m.group(1)
    if any(host.startswith(f) or ("." + f) in host for f in FREE_MAIL) or any(k in host for k in NOT_OWN_SITE): return ""
    return f"https://{host}"

def site(tags):
    raw = str(tags.get("website") or tags.get("contact:website") or tags.get("url") or "").split(";")[0].strip()
    if not raw: return email_site(tags)
    u = urlsplit(raw if "://" in raw else "https://" + raw)
    host = u.netloc.lower()
    if u.scheme not in ("http", "https") or "." not in host or any(k in host for k in NOT_OWN_SITE): return ""
    return f"{u.scheme}://{host}"

def _km(a, b):
    (lo1, la1), (lo2, la2) = a, b
    p = math.pi / 180
    h = math.sin((la2 - la1) * p / 2) ** 2 + math.cos(la1 * p) * math.cos(la2 * p) * math.sin((lo2 - lo1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))

def city(lon, lat):
    """Nearest Maharashtra city within RADIUS_KM, else '' (keeps Goa, Gujarat and other states out)."""
    name, d = min(((n, _km((lon, lat), xy)) for n, xy in CITIES.items()), key=lambda t: t[1])
    return name if d <= RADIUS_KM else ""

def _point(geom):
    c = (geom or {}).get("coordinates")
    while isinstance(c, list) and c and isinstance(c[0], list): c = c[0]
    return (float(c[0]), float(c[1])) if isinstance(c, list) and len(c) >= 2 else None

def seeds(lines, cap):
    """GeoJSON-seq features -> (seed rows ranked by category, numeric counters)."""
    n = dict.fromkeys(("pois_scanned", "in_niche", "by_name", "with_website", "from_email", "in_maharashtra", "candidates_filtered"), 0)
    found, have = [], set()
    for line in lines:
        n["pois_scanned"] += 1
        try:
            f = json.loads(str(line).lstrip("\x1e"))
            tags, xy = f.get("properties") or {}, _point(f.get("geometry"))
        except (ValueError, TypeError, AttributeError):
            continue
        cat = category(tags)
        if not cat or not tags.get("name"): continue
        n["in_niche"] += 1
        n["by_name"] += _tag_category(tags) is None
        url = site(tags)
        if not url: continue
        n["with_website"] += 1
        n["from_email"] += not (tags.get("website") or tags.get("contact:website") or tags.get("url"))
        place = city(*xy) if xy else ""
        if not place: continue
        n["in_maharashtra"] += 1
        key = urlsplit(url).netloc.removeprefix("www.")
        if key in have: continue
        have.add(key)
        phone = str(tags.get("phone") or tags.get("contact:phone") or "").split(";")[0].strip()[:30]
        found.append({"url": url, "city": place, "phone": phone, "category": cat})
    found.sort(key=lambda r: RANK.index(r["category"]))
    out = found[:max(0, cap)]
    n["candidates_filtered"] = len(out)
    return out, n

def telemetry(**kv):
    """One public log line: lower-case names and whole numbers only."""
    for k, v in kv.items():
        if not isinstance(v, int) or isinstance(v, bool) or not k.replace("_", "").isalpha() or k != k.lower(): raise ValueError("numbers only")
    return " ".join(f"{k}={v}" for k, v in kv.items())

def _call(method, path, token=None, body=None, headers=None):
    h = {"Accept": "application/json", **(headers or {})}
    if token: h["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    if data is not None: h["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(API + path, data=data, method=method, headers=h), timeout=90) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception:
        return 0, {}

def _int(v):
    try: return int(v or 0)
    except (TypeError, ValueError): return 0

def handoff(rows, token, call=_call, sleep=time.sleep, run_id="", wait_min=40, company=""):
    """Runner token -> JWT -> one goal-loop B2B campaign (target_leads 100, optional client company) carrying the seeds -> numeric progress
    until its first cycle ends. Later cycles run on the API worker on their own (Slice 2 goal loop). Returns the exit code."""
    st, j = call("POST", "/v1/auth/runner", headers={"X-Signal-Runner-Token": token})
    if st != 200 or not j.get("access_token"):
        print(telemetry(auth_status=st)); return 1
    jwt = j["access_token"]
    co = str(company or "").strip().lower()
    extra = {"client_company_id": co} if UUID_RE.match(co) else {}
    st, j = call("POST", "/v1/campaigns", jwt, {"name": f"OSM file B2B Maharashtra {run_id}".strip()[:200], **BRIEF, **extra, "seed_sites": rows})
    if st != 201 or not j.get("id"):
        print(telemetry(campaign_status=st)); return 1
    print(telemetry(batches_posted=1, seeds_posted=len(rows)))
    cid, f, end = j["id"], {}, time.time() + wait_min * 60
    while True:
        sleep(60)
        st, p = call("GET", f"/v1/runs/{cid}/progress", jwt)
        if st == 200:
            f = p.get("funnel") or {}
            print(telemetry(pct=_int(p.get("progress_pct")), candidates=_int(f.get("candidates_found")), crawled=_int(f.get("sites_crawled")),
                            contacts=_int(f.get("contacts_found")), leads_saved=_int(f.get("leads_accepted")), leads_rejected=_int(f.get("leads_rejected"))))
            if str(p.get("state") or "") not in LIVE: break
        if time.time() > end: break
    st, g = call("GET", f"/v1/campaigns/{cid}", jwt)
    goal = (g or {}).get("goal") or {} if st == 200 else {}
    life = str(goal.get("lifecycle_state") or "")
    print(telemetry(done=1, leads_saved=_int(f.get("leads_accepted")), leads_rejected=_int(f.get("leads_rejected")),
                    net_new=_int(goal.get("net_new_verified_leads")), target=_int(goal.get("target_leads")),
                    lifecycle=LIFECYCLE.index(life) + 1 if life in LIFECYCLE else 0, company_set=int(bool(extra))))
    return 0

def extract(pbf, work):
    """osmium: keep only the niche tags, then write one GeoJSON feature per line (points and areas)."""
    small, seq = os.path.join(work, "niche.osm.pbf"), os.path.join(work, "niche.geojsonseq")
    subprocess.run(["osmium", "tags-filter", pbf, *FILTER, "-O", "-o", small], check=True, capture_output=True)
    subprocess.run(["osmium", "export", small, "-f", "geojsonseq", "-O", "-o", seq, "--format-option", "print_record_separator=false"],
                   check=True, capture_output=True)
    return seq

def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--pbf", required=True); a.add_argument("--max", default="600"); a.add_argument("--post", action="store_true")
    a.add_argument("--work", default="/tmp")
    args = a.parse_args(argv)
    try:
        cap = max(1, min(1500, int(args.max)))
        with open(extract(args.pbf, args.work), encoding="utf-8") as fh:
            rows, n = seeds(fh, cap)
        print(telemetry(**n))
        if not args.post or not rows: return 0
        token = os.environ.get("SIGNAL_RUNNER_TOKEN", "").strip()
        if len(token) < 32:
            print(telemetry(token_present=0)); return 1
        return handoff(rows, token, run_id=os.environ.get("GITHUB_RUN_ID", ""), company=os.environ.get("COMPANY_ID", ""))
    except subprocess.CalledProcessError as e:
        print(telemetry(osmium_exit=_int(e.returncode))); return 1
    except Exception:
        print(telemetry(error=1)); return 1

if __name__ == "__main__":
    sys.exit(main())
