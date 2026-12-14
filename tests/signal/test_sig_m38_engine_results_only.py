"""M38 gate (F15 free-search junk): the F14 per-site audit of Run A10 (Render fe4ec85, Maharashtra builders / interior studios / architects,
no Tavily) read 194 sites, 34 with a contact, 0 saved, and not ONE of the 34 was a builder, interior studio or architect: pizza chains,
dictionaries, slide makers, a tourism site, a bank, college portals, a web host. Every gate was right to reject them. Root cause:
1. `b2b_search._links` took EVERY link on the engine's page (header, footer, trending, consent / challenge page), not the search results,
   so a page that showed no real results still gave ~150 "candidates" per burst. Only real result entries count now (Bing b_algo,
   DuckDuckGo result, Mojeek result list, RSS items), and the free B2B path keeps a result only when its own title / snippet / link
   names the campaign's niche (the same `b2b_niche.matches` rule the gate uses later; no gate changed).
2. Sites a burst could not read were carried to the next burst without their source and their OpenStreetMap phone, and that carried
   junk was read first in waves 3-4, so the OSM step never ran in A10 (0 OSM lines in the audit). Carried sites now keep src and phone.
All network is mocked; hosts are synthetic."""
import base64
from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import b2b_search as search
from signal_platform.runtime import waves

MH = {"target_keywords": ["builder", "real estate developer", "architect", "interior designer", "construction company", "contractor"],
      "target_buyer_segments": ["Builders", "Interior studios", "Architects"],
      "target_locations": ["Maharashtra", "Pune, Maharashtra", "India"], "client_offering": "Construction and interior supply partner"}

def _bing(u): return "https://www.bing.com/ck/a?!&&p=x&u=a1" + base64.urlsafe_b64encode(u.encode()).decode().rstrip("=") + "&ntb=1"

PAGE = ('<html><header><a href="https://pizza-chain.example.com/">Order pizza</a><a href="https://dictionary.example.org/">Word of the day</a></header>'
        '<ol id="b_results"><li class="b_algo"><h2><a href="' + _bing("https://shree-builders.example.com/projects") + '">Shree Builders | Pune</a></h2>'
        '<div class="b_caption"><p>Residential builders and developers in Pune since 1998.</p></div></li>'
        '<li class="b_algo"><h2><a href="' + _bing("https://pizza-chain.example.com/menu") + '">Pizza menu</a></h2><p>Order online</p></li></ol>'
        '<footer><a href="https://tourism.example.net/">Visit Dubai</a></footer></html>')
HOME = ('<html><div class="trending"><a href="https://pizza-chain.example.com/">Pizza deals</a><a href="https://bank.example.com/">Bank</a>'
        '<a href="https://slides.example.io/">Make slides</a></div></html>')     # consent / home / challenge page: no result entries

def test_only_real_result_entries_count(monkeypatch):
    monkeypatch.setattr(search.http, "get_text", lambda s, url, **kw: PAGE if "bing.com/search?q" in url and "format=rss" not in url else "")
    assert search.search(None, "Builders Pune contact", "IN") == ["https://shree-builders.example.com", "https://pizza-chain.example.com"]
    monkeypatch.setattr(search.http, "get_text", lambda s, url, **kw: HOME)
    assert search.search(None, "Builders Pune contact", "IN") == []            # old: pizza, bank and slides became candidates

def test_free_b2b_path_keeps_only_results_that_name_the_niche(monkeypatch):
    monkeypatch.setattr(search.http, "get_text", lambda s, url, **kw: PAGE if "bing.com/search?q" in url and "format=rss" not in url else "")
    roots = [c["root"] for c in bd._engines(MH, None, "IN", lambda: True, 2)]
    assert roots == ["https://shree-builders.example.com"]                     # the pizza result names no builder / interior / architect

def test_carried_sites_keep_source_and_osm_phone():
    cp = waves.fresh(4)
    waves.set_pending(cp, "b2b_business_discovery", [{"root": "https://acme.example.com", "city": "Pune", "link": "https://acme.example.com",
                                                      "src": "osm", "phone": "+919000000001"}])
    got = waves.pending_for(cp, "b2b_business_discovery")[0]
    assert got["src"] == "osm" and got["phone"] == "+919000000001"             # old: only root / city / link survived the carry
