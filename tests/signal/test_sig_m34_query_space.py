"""M34 gate (F11 query space): Run A5 (Maharashtra builders / interior studios / architects) found 205 sites and saved 8, with 2 leaks.
1. The query index tied each segment + template pair to 3 of the 24 places: a brief had only 72 distinct queries, and later bursts asked
   the same ones again. Every (place, segment, template) is now asked once per cycle, places first.
2. Tavily took a window of 30 built queries and kept 10 of them, so later bursts repeated earlier queries. Each burst now takes the next
   10 unused search queries.
3. A page that lists new-launch projects across several cities (a property portal) and a construction media house passed as buyers.
All network is mocked."""
from signal_platform.adapters import b2b_identity as ident
from signal_platform.adapters import b2b_osm as osm
from signal_platform.adapters import b2b_queries as bq
from signal_platform.adapters import b2b_tavily as tavily

MH = {"target_keywords": ["construction material supplier"], "target_buyer_segments": ["Builders", "Interior Studios", "Architects"],
      "target_locations": ["Maharashtra", "Nagpur, Maharashtra", "Pune, Maharashtra", "India"], "client_offering": "Construction material supply"}

def test_every_segment_and_template_reaches_every_place():
    places = osm.cities(MH, bq.CITIES)
    allq = bq.build(MH, cap=10_000)
    assert len(allq) == len(places) * 3 * len(bq.TEMPLATES)                       # old index: 72 queries for this brief
    for seg in ("Builders", "Interior Studios", "Architects"):
        hit = {city for kind, q, city, s in allq if s == seg and "new project launch" in q}
        assert hit == set(places)                                                 # old index: 3 of 24 places per pair
    first = [city for _k, _q, city, _s in bq.build(MH, cap=len(places))]
    assert first == places                                                        # the brief's own places come first

def test_tavily_bursts_never_repeat_a_query(monkeypatch):
    asked = []
    monkeypatch.setattr(tavily, "key", lambda: "k")
    monkeypatch.setattr(tavily, "search", lambda s, q, cc: (asked.append(q), (200, []))[1])
    for rnd in range(12):
        tavily.candidates(MH, None, "IN", lambda: True, rnd)
    assert len(asked) == 120 and len(set(asked)) == 120                           # old: under 72 distinct, many repeats
    assert len({q.split(" new project")[0].split(" bulk")[0] for q in asked}) >= 40   # many segment + place pairs, not a few

def test_multi_city_listing_portal_and_media_house_are_intermediaries():
    t = "New Launch Projects in Navi Mumbai, Mumbai & Thane | NewProjectsOnline"
    assert ident.intermediary(t, "", "newprojectsonline.com", t, "") == "portal"
    t2 = "Buildcon Media | Construction industry reach"
    assert ident.intermediary(t2, "", "buildconmedia.in", t2, "") == "media"
    for title, dom in (("Konark Builders | Ongoing Projects in Pune", "konarkbuilders.com"),
                       ("RS Meraki Interiors | Premier Interior Designer in Aurangabad", "rsmerakiinteriors.com"),
                       ("Nanded City | New Launch | Homes in Pune", "nandedcitypune.com"),
                       ("Social media and blog | ABC Architects", "abcarchitects.in")):
        assert ident.intermediary(title, "", dom, title, "") == "", title

# ---------- 4. B2C: YouTube containers per search ----------
def test_youtube_reads_deeper_search_ranks_at_the_same_search_cost(monkeypatch):
    """B5 (Nagpur + Maharashtra, 24L): 323 YouTube comments in the whole run, both buyers already saved by B3 / B4. A search costs 100 units
    whatever maxResults is; 8 results per search left containers unread. Every container a search returns is now read (15 per search)."""
    from signal_platform.connectors.b2c_public_intent import profile, youtube
    prof = profile.build({"target_keywords": ["plot in Nagpur", "flat in Nagpur"], "target_locations": ["Nagpur", "Maharashtra"],
                          "client_offering": "Residential plots and flats (Rs 24 lakh)", "target_buyer_segments": ["Home buyers with Rs 24L budget"]})
    calls = {"search": 0, "comments": set()}
    def get(s, path, **p):
        if path == "search":
            calls["search"] += 1; base = calls["search"] * 100
            return 200, {"items": [{"id": {"videoId": f"v{base + i}"}, "snippet": {"title": f"Nagpur plot for sale tour {i}", "channelId": "c",
                                                                               "description": "Nagpur plots"}} for i in range(p["maxResults"])]}
        if path == "videos": return 200, {"items": [{"id": i, "statistics": {"commentCount": "3"}} for i in p["id"].split(",")]}
        calls["comments"].add(p["videoId"]); return 200, {"items": []}
    monkeypatch.setattr(youtube, "key", lambda: "k")
    monkeypatch.setattr(youtube, "_get", get)
    youtube.collect(None, prof, 0, lambda: True)
    assert calls["search"] == 3 and len(calls["comments"]) == 45            # old: 8 per search -> 24 containers for the same 300 units
