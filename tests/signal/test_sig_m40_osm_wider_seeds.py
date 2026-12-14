"""M40 gate (F16c wider OSM file seeds): the first live probe of the OpenStreetMap file found 255 tagged places but only 18 Maharashtra
businesses with a website, too few to grow the clean B2B pool. The job now also reads building-supply and trade tags, a business-type
place whose own name says builder / developer / interior / architect / supplier, and the site behind a business email domain (never a
free mail provider). The Render gates are untouched: every seed is still read and judged like any other site. Hosts are synthetic."""
import json

import osm_seed


def _feat(tags, lon=79.09, lat=21.15):
    return json.dumps({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": tags})


def test_supply_and_trade_tags_count():
    assert osm_seed.category({"shop": "hardware"}) == "supplier"
    assert osm_seed.category({"shop": "trade", "trade": "building_supplies"}) == "supplier"
    assert osm_seed.category({"shop": "bathroom_furnishing"}) == "supplier"
    assert osm_seed.category({"office": "engineer"}) == "construction_company"
    assert osm_seed.category({"craft": "carpenter"}) == "interior"


def test_business_type_place_counts_by_its_own_name_only():
    assert osm_seed.category({"office": "company", "name": "Shree Infra Developers"}) == "construction_company"
    assert osm_seed.category({"office": "company", "name": "Om Ceramic Tiles"}) == "supplier"
    assert osm_seed.category({"industrial": "factory", "name": "Vidarbha Plywood Works"}) == "supplier"
    assert osm_seed.category({"office": "company", "name": "Studio Interiors"}) == "interior"
    assert osm_seed.category({"office": "company", "name": "Lotus Realty"}) == "estate_agent"
    assert osm_seed.category({"office": "company", "name": "Bright Software"}) is None
    assert osm_seed.category({"shop": "bakery", "name": "Builders Bakery"}) is None        # consumer shops never count by name
    assert osm_seed.category({"amenity": "school", "name": "Architect Academy"}) is None


def test_site_from_business_email_never_free_mail():
    assert osm_seed.site({"email": "info@shree-build.example.com"}) == "https://shree-build.example.com"
    assert osm_seed.site({"contact:email": "sales@om-tiles.example.com; x@y.example.com"}) == "https://om-tiles.example.com"
    for free in ("gmail.com", "yahoo.co.in", "rediffmail.com", "hotmail.com", "outlook.com"):
        assert osm_seed.site({"email": f"owner@{free}"}) == ""
    assert osm_seed.site({"email": "not-an-email"}) == ""
    assert osm_seed.site({"website": "https://ace.example.com", "email": "a@other.example.com"}) == "https://ace.example.com"


def test_counters_show_how_each_seed_was_found_numbers_only():
    lines = [_feat({"office": "company", "name": "Shree Infra Developers", "email": "info@shree.example.com"}),
             _feat({"shop": "hardware", "name": "Om Hardware", "website": "om-hw.example.com"}),
             _feat({"office": "company", "name": "Bright Software", "website": "bright.example.com"})]
    out, n = osm_seed.seeds(lines, cap=10)
    assert sorted(r["category"] for r in out) == ["construction_company", "supplier"]
    assert n["from_email"] == 1 and n["by_name"] == 1 and n["candidates_filtered"] == 2
    assert all(isinstance(v, int) for v in n.values())
    osm_seed.telemetry(**n)


def test_filter_reads_business_types_for_name_matching():
    joined = " ".join(osm_seed.FILTER)
    for expr in ("nwr/office", "nwr/craft", "nwr/industrial", "hardware", "trade"):
        assert expr in joined
