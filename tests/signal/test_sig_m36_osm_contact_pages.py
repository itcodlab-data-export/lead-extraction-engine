"""M36 gate (F13 non-Tavily B2B yield): Run A8 (Maharashtra builders / interior studios / architects, no Tavily) found 180 sites over
4 waves and saved 0: 90 had no contact, 61 never answered, 19 were off the niche. Waves 3 and 4 (news + OpenStreetMap) added 0 new sites.
1. OpenStreetMap asked Overpass for the whole STATE first (area "Maharashtra"), the heaviest query there is, with a 6 s client wait
   against a 25 s server budget; every mirror timed out and the first dead place stopped OSM for the whole burst. OSM now asks real
   cities only, waits long enough for the server's own budget, and one silent city no longer stops the next.
2. A construction / interior brief had no tile or modular-kitchen showroom tags.
3. The contact reader tried only fixed paths (/contact, /about ...). A site whose contact page lives at its own link (contact.html,
   /pages/reach-us) gave "no contact". The reader now follows the homepage's own same-site contact / about links (bounded, never off-site).
All network is mocked."""
import json
from signal_platform.adapters import b2b_mail as mail
from signal_platform.adapters import b2b_osm as osm
from signal_platform.adapters import b2b_web as web

MH = {"target_keywords": ["builder", "real estate developer", "architect", "interior designer", "construction company", "contractor"],
      "target_buyer_segments": ["Builders", "Interior studios", "Architects"],
      "target_locations": ["Maharashtra", "Nagpur, Maharashtra", "Pune, Maharashtra", "India"],
      "client_offering": "Construction and interior supply partner"}

def _area(q): return q.split('area["name"="', 1)[1].split('"', 1)[0]

def _osm(monkeypatch, answer):
    asked = []
    def post(s, url, data=None, timeout=None, **kw):
        asked.append((url, _area(data["data"]), timeout, data["data"]))
        return answer(_area(data["data"]))
    monkeypatch.setattr(osm.http, "post_text", post)
    return asked

ONE = {"elements": [{"type": "node", "id": 1, "tags": {"name": "Acme Interiors", "website": "https://acme-interiors.test", "shop": "interior_decoration"}}]}

def test_osm_asks_cities_never_the_whole_state_or_country(monkeypatch):
    asked = _osm(monkeypatch, lambda city: json.dumps(ONE))
    res = osm.search(MH, None)
    areas = [a for _u, a, _t, _q in asked]
    assert "Maharashtra" not in areas and "India" not in areas                  # old: the state-wide area was asked first and timed out
    assert {"Nagpur", "Pune"} <= set(areas) and len(set(areas)) >= 5
    assert res and all(r["website"] for r in res)

def test_osm_waits_for_the_server_budget_and_asks_a_shorter_one(monkeypatch):
    asked = _osm(monkeypatch, lambda city: json.dumps(ONE))
    osm.search(MH, None)
    _u, _a, wait, q = asked[0]
    server = int(q.split("[timeout:", 1)[1].split("]", 1)[0])
    assert wait >= 15 and server < wait                                         # old: client 6 s, server 25 s -> always gave up first

def test_one_silent_city_does_not_stop_osm(monkeypatch):
    seen = []
    def answer(city):
        seen.append(city)
        return "" if city == "Nagpur" else json.dumps(ONE)
    _osm(monkeypatch, answer)
    res = osm.search(MH, None)
    assert "Nagpur" in seen and "Pune" in seen and res                          # old: the first dead place ended the whole OSM pass

def test_construction_interior_brief_includes_tile_and_kitchen_showrooms():
    q = osm.query("Pune", osm.categories(MH))
    assert '"shop"="tiles"' in q and '"shop"="kitchen"' in q
    assert '"shop"="tiles"' not in osm.query("Pune", osm.categories({"target_buyer_segments": ["Preschools"]}))

HOME = ('<html><head><title>Acme Builders | Pune</title></head><body><nav><a href="/projects">Projects</a>'
        '<a href="/pages/reach-us.html">Contact Us</a><a href="https://elsewhere.test/contact">Partner contact</a></nav></body></html>')
REACH = '<html><body><p>Write to sales@acme-builders.test for site enquiries.</p></body></html>'

def test_contact_reader_follows_the_sites_own_contact_link(monkeypatch):
    fetched = []
    def get(s, url, **kw):
        fetched.append(url)
        return {"https://acme-builders.test/": HOME, "https://acme-builders.test/pages/reach-us.html": REACH}.get(url, "")
    monkeypatch.setattr(web.http, "get_text", get)
    monkeypatch.setattr(mail, "mx_ok", lambda d: True)
    got = web.contacts(None, "https://acme-builders.test")
    assert got["email"] == "sales@acme-builders.test"                            # old: only fixed paths, so "no contact"
    assert "https://acme-builders.test/pages/reach-us.html" in fetched
    assert not any("elsewhere.test" in u for u in fetched)                       # never leaves the site
    assert len(fetched) <= len(web.PATHS) + 2                                    # bounded
