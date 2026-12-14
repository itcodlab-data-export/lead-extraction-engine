"""M39 gate (F16 OSM file seeds): every public Overpass mirror refused the Render server (Run A11: 6 of 6, businesses 0), so the map
source never fed a single builder. A GitHub Actions job now reads the static OpenStreetMap file of western India (no API, no rate
limit), keeps construction / architect / interior businesses near Maharashtra cities that publish a website, and hands them to the
Signal API as `seed_sites` of a normal campaign (runner token -> JWT). Render then reads each seed with the SAME crawler and gates as
every other site: nothing about the gates changes. The job prints numbers only. All network and files are mocked; hosts are synthetic."""
import io
import json
import re
from contextlib import redirect_stdout

import osm_seed
import pytest
from pydantic import ValidationError

from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import b2b_seeds as seeds
from signal_platform.api import schemas

MH = {"target_keywords": ["builder", "real estate developer", "architect", "interior designer", "construction company", "contractor"],
      "target_buyer_segments": ["Builders", "Interior studios", "Architects"], "client_offering": "Construction and interior supply partner",
      "target_locations": ["Maharashtra", "Nagpur, Maharashtra", "Pune, Maharashtra", "India"], "target_lead_count": 25}

def _feat(tags, lon, lat, kind="Point"):
    geo = {"type": "Point", "coordinates": [lon, lat]} if kind == "Point" else \
          {"type": "Polygon", "coordinates": [[[lon, lat], [lon + 0.001, lat], [lon + 0.001, lat + 0.001], [lon, lat]]]}
    return json.dumps({"type": "Feature", "geometry": geo, "properties": tags})

# ---- the GitHub job (tools/signal/osm_seed.py) ----

def test_only_construction_architect_interior_tags_count():
    assert osm_seed.category({"office": "architect"}) == "architect"
    assert osm_seed.category({"office": "construction_company"}) == "construction_company"
    assert osm_seed.category({"shop": "interior_decoration"}) == "interior"
    assert osm_seed.category({"shop": "tiles"}) == "tiles_kitchen"
    assert osm_seed.category({"office": "estate_agent"}) == "estate_agent"
    assert osm_seed.category({"amenity": "restaurant"}) is None
    assert osm_seed.category({"shop": "bakery", "name": "Builders Bakery"}) is None      # a name alone never makes a category

def test_website_is_a_real_business_site_root():
    assert osm_seed.site({"website": "www.shree-build.example.com/about"}) == "https://www.shree-build.example.com"
    assert osm_seed.site({"contact:website": "http://ace-arch.example.com"}) == "http://ace-arch.example.com"
    assert osm_seed.site({"website": "https://www.facebook.com/acebuilders"}) == ""       # social / directory pages are not the business site
    assert osm_seed.site({"website": "https://maps.google.com/?q=x"}) == ""
    assert osm_seed.site({"phone": "+919000000001"}) == ""

def test_only_places_near_a_maharashtra_city_are_kept():
    assert osm_seed.city(79.09, 21.15) == "Nagpur"
    assert osm_seed.city(73.86, 18.52) == "Pune"
    assert osm_seed.city(72.83, 21.17) == ""          # Surat, Gujarat
    assert osm_seed.city(73.83, 15.49) == ""          # Panaji, Goa
    assert osm_seed.city(77.59, 12.97) == ""          # Bengaluru

def test_seeds_dedupe_by_site_rank_by_category_and_cap():
    lines = [_feat({"office": "estate_agent", "name": "Prop Deals", "website": "https://propdeals.example.com"}, 79.08, 21.14),
             _feat({"office": "architect", "name": "Ace Arch", "website": "ace-arch.example.com"}, 73.85, 18.53, "Polygon"),
             _feat({"office": "architect", "name": "Ace Arch Studio", "website": "https://ace-arch.example.com/team"}, 73.86, 18.52),
             _feat({"office": "construction_company", "name": "Shree Build", "phone": "+919000000001"}, 79.09, 21.15),     # no website
             _feat({"office": "construction_company", "name": "Far Build", "website": "https://farbuild.example.com"}, 77.59, 12.97),
             _feat({"amenity": "cafe", "name": "Cafe", "website": "https://cafe.example.com"}, 79.09, 21.15),
             "not json"]
    out, n = osm_seed.seeds(lines, cap=10)
    assert [s["url"] for s in out] == ["https://ace-arch.example.com", "https://propdeals.example.com"]   # architect before estate agent
    assert out[0]["city"] == "Pune" and out[0]["category"] == "architect"
    assert n == {"pois_scanned": 7, "in_niche": 5, "by_name": 0, "with_website": 4, "from_email": 0, "in_maharashtra": 3,
                 "candidates_filtered": 2}
    assert len(osm_seed.seeds(lines, cap=1)[0]) == 1

def test_public_log_lines_are_numbers_only():
    line = osm_seed.telemetry(pois_scanned=7, candidates_filtered=2, leads_saved=0)
    assert re.fullmatch(r"(?:[a-z_]+=\d+ ?)+", line)
    with pytest.raises(ValueError):
        osm_seed.telemetry(domain="ace-arch.example.com")

def test_handoff_posts_one_campaign_and_prints_no_business_data(monkeypatch):
    calls = []
    def fake(method, path, token=None, body=None, headers=None):
        calls.append((method, path, body, headers))
        if path == "/v1/auth/runner": return 200, {"access_token": "jwt"}
        if path == "/v1/campaigns": return 201, {"id": "11111111-1111-1111-1111-111111111111", "state": "QUEUED"}
        return 200, {"state": "PARTIAL_SUCCESS", "progress_pct": 100, "funnel": {"candidates_found": 2, "sites_crawled": 2, "contacts_found": 1,
                                                                             "leads_accepted": 1, "leads_rejected": 0}}
    rows = [{"url": "https://ace-arch.example.com", "city": "Pune", "phone": "+919000000001", "category": "architect"}]
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert osm_seed.handoff(rows, "r" * 40, call=fake, sleep=lambda s: None, run_id="77") == 0
    out = buf.getvalue()
    assert calls[0][3] == {"X-Signal-Runner-Token": "r" * 40}
    body = calls[1][2]
    assert body["seed_sites"] == rows and body["connectors"] == ["b2b_business_discovery"] and body["industry_pack"] == "in_home_construction"
    assert "example.com" not in out and "9000000001" not in out and "r" * 40 not in out and "jwt" not in out and "1111" not in out
    assert "leads_saved=1" in out
    assert all(re.fullmatch(r"(?:[a-z_]+=\d+ ?)+", l) for l in out.strip().splitlines())

def test_handoff_stops_on_a_refused_token_without_echoing_it():
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert osm_seed.handoff([{"url": "https://a.example.com", "city": "Pune", "phone": "", "category": "architect"}], "r" * 40,
                                call=lambda *a, **k: (401, {"detail": "invalid runner token"}), sleep=lambda s: None) == 1
    assert buf.getvalue().strip() == "auth_status=401"

# ---- the Signal API side ----

def test_campaign_accepts_bounded_seed_sites():
    ok = schemas.CampaignCreate(name="x", connectors=["b2b_business_discovery"], credits=5,
                                seed_sites=[{"url": "https://ace-arch.example.com", "city": "Pune", "phone": "", "category": "architect"}])
    assert ok.seed_sites[0].url == "https://ace-arch.example.com"
    with pytest.raises(ValidationError):
        schemas.CampaignCreate(name="x", connectors=["b2b_business_discovery"], credits=5, seed_sites=[{"url": "ftp://x.example.com", "city": "Pune"}])
    with pytest.raises(ValidationError):
        schemas.CampaignCreate(name="x", connectors=["b2b_business_discovery"], credits=5,
                               seed_sites=[{"url": f"https://s{i}.example.com", "city": "Pune"} for i in range(1501)])

def test_seeds_are_cleaned_to_business_roots():
    rows = [{"url": "https://ace-arch.example.com/team", "city": "Pune", "phone": "", "category": "architect"},
            {"url": "https://www.ace-arch.example.com", "city": "Pune", "phone": "", "category": "architect"},
            {"url": "https://www.facebook.com/ace", "city": "Pune", "phone": "", "category": "architect"},
            {"url": "https://shree.example.com", "city": "Nagpur", "phone": "+919000000001", "category": "construction_company"}]
    assert seeds.clean(rows) == [{"root": "https://ace-arch.example.com", "city": "Pune", "phone": "", "cat": "architect"},
                                 {"root": "https://shree.example.com", "city": "Nagpur", "phone": "+919000000001", "cat": "construction_company"}]
    cands = seeds.candidates({"seed_sites": seeds.clean(rows)}, {"ace-arch.example.com"})
    assert [c["root"] for c in cands] == ["https://shree.example.com"] and cands[0]["src"] == "osm_file" and cands[0]["phone"] == "+919000000001"

def _stub_sources(monkeypatch, order):
    monkeypatch.setattr(bd.serper, "candidates", lambda *a, **k: [])
    monkeypatch.setattr(bd.tavily, "candidates", lambda *a, **k: [])
    monkeypatch.setattr(bd, "_engines", lambda *a, **k: order.append("engines") or [])
    monkeypatch.setattr(bd.news, "candidates", lambda *a, **k: [])
    monkeypatch.setattr(bd.osm, "search", lambda *a, **k: [])

def test_seeds_are_read_first_with_the_same_gates(monkeypatch):
    order, read = [], []
    _stub_sources(monkeypatch, order)
    def contacts(s, root):
        read.append(root); order.append("seed")
        return {"email": "", "phone": "", "website": root, "title": "Prop Deals Realtors", "name": "Prop Deals", "pages": 2, "mx_dropped": 0,
                "text": "real estate brokers buy sell rent property", "body": "real estate brokers buy sell rent property"}
    monkeypatch.setattr(bd.web, "contacts", contacts)
    icp = {**MH, "seed_sites": [{"root": "https://propdeals.example.com", "city": "Nagpur", "phone": "+919000000001", "cat": "estate_agent"}]}
    feed = bd.Feed()
    assert bd.fetch(icp, 10 ** 12, s=type("S", (), {})(), workers=2, sink=feed) == []           # a broker seed is still a broker: 0 leaks
    assert read == ["https://propdeals.example.com"] and order[:1] == ["seed"]
    assert feed.stats["candidates"] == 1 and feed.stats["drops"]["broker_spam"] == 1
    assert any(":osm_file:" in k for k in feed.stats["audit"])

def test_a_seed_read_in_an_earlier_burst_is_not_read_again(monkeypatch):
    read = []
    _stub_sources(monkeypatch, [])
    monkeypatch.setattr(bd.web, "contacts", lambda s, root: read.append(root) or None)
    icp = {**MH, "seed_sites": [{"root": "https://ace-arch.example.com", "city": "Pune", "phone": "", "cat": "architect"}]}
    bd.fetch(icp, 10 ** 12, s=type("S", (), {})(), workers=2, skip={"ace-arch.example.com"})
    assert read == []
