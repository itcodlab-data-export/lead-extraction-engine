"""M35 gate (F12 free B2B supply): Run A7 (Maharashtra builders / interior studios / architects) ran with the Tavily free month spent.
204 sites were read over 4 waves and 0 were saved: 93 had no contact, 52 timed out and 22 were off the niche.
1. The free search-engine path still built its 32 queries the old way (4 places, 3 suffixes) and asked the SAME 32 in every burst, so
   later bursts only met sites already read. Each burst now asks the next unused queries of the full F11 query space.
2. OpenStreetMap had no category for architects or interior studios, and the word "company" in a keyword such as "construction company"
   added generic corporate offices to a construction brief. Architects and interior studios now have their own tags, and corporate offices
   come in only when the brief asks for them (or nothing more specific matches).
All network is mocked."""
from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import b2b_osm as osm
from signal_platform.adapters import b2b_queries as bq

MH = {"target_keywords": ["builder", "real estate developer", "architect", "interior designer", "construction company", "contractor"],
      "target_buyer_segments": ["Builders", "Interior studios", "Architects"],
      "target_locations": ["Maharashtra", "Nagpur, Maharashtra", "Pune, Maharashtra", "India"],
      "client_offering": "Construction and interior supply partner"}

def _asked(monkeypatch):
    asked = []
    monkeypatch.setattr(bd.search, "search", lambda s, q, cc, **kw: (asked.append(q), [])[1])
    return asked

def test_free_engine_bursts_never_repeat_a_query(monkeypatch):
    asked = _asked(monkeypatch)
    for rnd in range(8):
        bd._engines(MH, None, "IN", lambda: True, 4, rnd)
    per = len(asked) // 8
    assert per >= 16 and len(asked) == len(set(asked))                     # old: the same 32 queries in every burst
    assert len({q for q in asked if any(c in q for c in ("Mumbai", "Nashik", "Thane", "Aurangabad"))}) > 0   # the state's cities, not 4 places

def test_free_engine_queries_come_from_the_full_query_space(monkeypatch):
    asked = _asked(monkeypatch)
    bd._engines(MH, None, "IN", lambda: True, 4, 0)
    space = {q for kind, q, _c, _s in bq.build(MH, cap=10_000) if kind in ("search", "places")}
    assert asked and set(asked) <= space

def test_osm_has_architect_and_interior_tags_and_no_generic_offices_for_construction():
    labels = {c[1] for c in osm.categories(MH)}
    q = osm.query("Nagpur", osm.categories(MH))
    assert '"office"="architect"' in q and '"shop"="interior_decoration"' in q
    assert "corporate office" not in labels                                 # "construction company" is not a corporate-office brief
    assert "corporate office" in {c[1] for c in osm.categories({"target_buyer_segments": ["Corporate HR teams"]})}
    assert "corporate office" in {c[1] for c in osm.categories({"target_buyer_segments": ["Software companies"]})}   # nothing more specific
