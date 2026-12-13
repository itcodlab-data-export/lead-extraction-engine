"""M33 gate (F10 volume): why Run A stopped at 8 B2B leads and Run B at 4 B2C buyers, with waves still unused.
1. A brief that names only a state ("Maharashtra") gave discovery ONE place word, so every burst asked near-identical queries and saw the
   same sites; a state entry now expands to the state's main cities (and a country-only brief to its metros).
2. A B2B site that says "Pune" never proved Maharashtra, so it was dropped as off-area.
3. One burst with 0 accepted ended the whole wave even when it found NEW sites / posts; the wave now goes on while bursts find new supply.
All discovery is mocked: no network."""
from test_sig_m11_outreach_runner import queued
from test_sig_m22_waves_runner import ICP, _cp, _run, _sig, _uniq

from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import b2b_osm as osm
from signal_platform.adapters import b2b_queries as bq
from signal_platform.adapters import legacy_sources as ls
from signal_platform.connectors import b2c_public_intent as b2c
from signal_platform.connectors.b2c_public_intent import profile, queries, youtube
from signal_platform.packs import regions
from signal_platform.runtime import runner, waves

MH = {"target_keywords": ["construction material supplier"], "target_buyer_segments": ["Builders", "Interior Studios", "Architects"],
      "target_locations": ["Maharashtra", "India"], "client_offering": "Construction material supply"}
NAGPUR_MH = {"target_keywords": ["plot in Nagpur", "flat in Nagpur"], "target_locations": ["Nagpur", "Maharashtra"],
             "client_offering": "Residential plots and flats (Rs 24 lakh)", "target_buyer_segments": ["Home buyers with Rs 24L budget"]}

# ---------- 1. state / country expansion ----------
def test_regions_expand_state_country_and_qualified_city():
    assert regions.expand("IN", ["Maharashtra"])[:4] == ["maharashtra", "mumbai", "pune", "nagpur"]
    assert len(regions.cities_of_state("IN", "maharashtra")) >= 20
    assert regions.extra("IN", ["Maharashtra, India"])[:2] == ["mumbai", "pune"]     # the country after a comma only qualifies the state
    assert regions.extra("IN", ["Nagpur, Maharashtra"]) == []                       # a city with its state is one place, nothing added
    assert regions.extra("IN", ["Nagpur"]) == []
    assert regions.extra("IN", ["India"])[:3] == ["mumbai", "delhi", "bengaluru"]   # country only: the metros
    assert regions.extra("IN", ["Gujarat", "India"])[0] == "ahmedabad"              # a state is named: no metros of other states
    assert all(c == c.lower() and "." not in c and "/" not in c for c in regions.expand("IN", ["Maharashtra", "Karnataka"]))

def test_b2b_query_places_cover_the_state_not_one_word():
    got = osm.cities(MH, bq.CITIES)
    assert got[:3] == ["Maharashtra", "Mumbai", "Pune"] and "Nashik" in got and len(got) == bq.CITIES
    assert osm.cities({"target_locations": ["Nagpur, Maharashtra"]}) == ["Nagpur", "Maharashtra"]   # unchanged for a city brief
    assert len(osm.cities(MH)) == 10                                                                  # default cap kept for OSM lookups
    places = {city for start in range(0, 200, 40) for _k, _q, city, _s in bq.build(MH, 40, start)}
    assert len(places) > 8                                                          # Run A: every query named "Maharashtra" only

# ---------- 2. B2B state proof ----------
def test_site_in_a_main_city_proves_the_state():
    geo = {"state_slug": "maharashtra", "city_slug": None}
    assert runner.b2b_geo({"place_text": "Office: Baner, Pune 411045"}, geo, ["Maharashtra"]) == {"state_slug": "maharashtra"}
    assert runner.b2b_geo({"place_text": "Showroom in Nashik"}, geo, ["Maharashtra"]) == {"state_slug": "maharashtra"}
    assert runner.b2b_geo({"place_text": "Head office Bengaluru"}, geo, ["Maharashtra"]) == {}         # another state's city proves nothing
    assert runner.b2b_geo({"place_text": "Pune"}, {"state_slug": "maharashtra", "city_slug": "nagpur"}, ["Nagpur, Maharashtra"]) == \
        {"state_slug": "maharashtra"}                                                                  # a Nagpur brief still needs Nagpur

# ---------- B2C places ----------
def test_b2c_profile_keeps_city_first_and_rotates_state_cities():
    p = profile.build(NAGPUR_MH)
    assert p["cities"][0] == "nagpur" and "pune" in p["cities"] and p["label"] == "Nagpur"
    assert profile.build({**NAGPUR_MH, "target_locations": ["Nagpur, Maharashtra"]})["cities"] == ["nagpur"]   # city brief unchanged
    rot = [profile.query_places(p, r) for r in range(4)]
    assert all(r[0] == "nagpur" for r in rot) and len({r[1] for r in rot}) == 4          # Nagpur always, plus a new state city each burst
    yt = {q for r in range(6) for q in youtube.search_queries(p, r, 3)}
    assert any("nagpur" in q for q in yt) and any(c in q for q in yt for c in ("mumbai", "pune", "thane", "nashik"))
    qs = {q for r in range(3) for q, _s in queries.build(p, r, 60)}
    assert any("pune" in q or "mumbai" in q for q in qs)
    assert profile.query_places({"cities": ["nagpur"]}, 3) == ["nagpur"] and profile.query_places({"cities": []}, 1) == []

# ---------- 3. a burst that found new supply keeps the wave going ----------
def _burst_runner(monkeypatch, fresh_on_dry):
    rounds = []
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        rounds.append(rnd)
        if rnd == 0: sink.stats["fresh"] = fresh_on_dry          # burst 1: new sites read, none saved (crawl / contact gates)
        elif rnd == 1: sink.put(_sig(name, _uniq()))             # burst 2 of the same wave finds a lead
        sink.done = True; return [], None
    monkeypatch.setattr(ls, "run_connector", fake)
    return rounds

def test_dry_burst_with_fresh_candidates_does_not_end_the_wave(db, monkeypatch):
    rounds = _burst_runner(monkeypatch, 7)
    tid, cid, tok = queued(db, {**ICP, "target_lead_count": 1}, reserve=1, connectors=("b2b_business_discovery",), allow=False, industry="other")
    assert _run(db, tid, cid, tok) == "SUCCEEDED"
    assert rounds == [0, 1] and _cp(db, tid, cid)["current_wave"] == 1      # Run A / B: wave 1 ended after burst 1 and burst 2 never ran

def test_dry_burst_without_new_supply_still_ends_the_wave(db, monkeypatch):
    rounds = _burst_runner(monkeypatch, 0)
    tid, cid, tok = queued(db, {**ICP, "target_lead_count": 1}, reserve=1, connectors=("b2b_business_discovery",), allow=False, industry="other")
    _run(db, tid, cid, tok)
    assert rounds[:2] == [0, waves.BURSTS]                                  # no new supply: on to the next wave, as before

def test_b2b_feed_counts_only_new_sites_as_fresh(monkeypatch):
    sites = [{"root": "https://a.example.in"}, {"root": "https://b.example.in"}]
    monkeypatch.setattr(bd.serper, "candidates", lambda *a, **k: sites)
    monkeypatch.setattr(bd, "_engines", lambda *a, **k: [])
    monkeypatch.setattr(bd.news, "candidates", lambda *a, **k: [])
    monkeypatch.setattr(bd, "_osm", lambda *a, **k: [])
    monkeypatch.setattr(bd, "_judge", lambda *a, **k: [])
    feed = bd.Feed()
    assert feed.stats["fresh"] == 0
    bd.fetch(dict(ICP), 10 ** 12, s=bd.http.session(), sink=feed, skip=set())
    assert feed.stats["fresh"] == 2
    again = bd.Feed()
    bd.fetch(dict(ICP), 10 ** 12, s=bd.http.session(), sink=again, skip={"a.example.in", "b.example.in"})
    assert again.stats["fresh"] == 0                                        # sites an earlier burst read are not new supply

def test_b2c_counts_unseen_posts_as_fresh(monkeypatch):
    posts = [{"url": f"https://www.reddit.com/r/nagpur/comments/x{i}/plot/", "title": "news", "text": "metro update"} for i in range(3)]
    monkeypatch.setattr(b2c, "_collect", lambda *a, **k: list(posts))
    feed = bd.Feed()
    b2c.fetch(dict(NAGPUR_MH), 10 ** 12, sink=feed, skip=set())
    assert feed.stats["fresh"] == 3
    seen = {b2c.platforms.canon(p["url"]) for p in posts}
    again = bd.Feed()
    b2c.fetch(dict(NAGPUR_MH), 10 ** 12, sink=again, skip=seen)
    assert again.stats["fresh"] == 0
