"""M17 gate: Rs 0 discovery without paid search. (1) Strict city + corridor geo-lock read from the campaign's own locations
("Nagpur (MIHAN, Wardha Road, ...)" keeps Nagpur itself as a place), off-city posts rejected; (2) broker / portal spam rejected;
(3) Google News India RSS -> company names -> first-party domains for B2B (publishers, portals and private hosts never kept);
(4) the run records which discovery provider it used (serper vs direct_free_feeds). All HTTP is mocked; names and hosts are synthetic."""
import datetime as dt
import json

import sigkit as K
from test_sig_m11_outreach_runner import FakeRedis, queued
from test_sig_m12_b2c_public_intent import NOW

from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import b2b_http as http
from signal_platform.adapters import b2b_news as bn
from signal_platform.adapters import legacy_sources as ls
from signal_platform.adapters import search_quota as quota
from signal_platform.connectors.b2c_public_intent import classify, profile
from signal_platform.runtime import progress, runner

CORRIDORS = ("MIHAN, Wardha Road, Besa, Pipla, Beltarodi, Shankarpur, Hingna, Jamtha, Koradi, Kanholi, Samruddhi, Umred Road, "
             "Amravati Road, Kapsi, Pardi, Dighori, Hudkeshwar, Manish Nagar, NMRDA")
NAG = {"client_offering": "Residential plots around ₹25 Lakhs", "target_keywords": ["plot 25 lakh"], "target_buyer_segments": ["Plot buyers"],
       "target_locations": [f"Nagpur ({CORRIDORS})"], "target_lead_count": 50, "required_contact_fields": []}
PROF = profile.build(NAG)

def post(title, snippet="", age=3, url="https://www.reddit.com/r/IndianRealEstate/comments/m17x/q/"):
    return {"url": url, "title": title, "snippet": snippet, "date": NOW - dt.timedelta(days=age), "handle": "u/sample_buyer"}

def test_city_in_front_of_corridor_list_is_a_place():
    assert "nagpur" in PROF["cities"] and {"beltarodi", "manish nagar", "umred road"} <= set(PROF["cities"])
    assert PROF["label"] == "Nagpur"

def test_nagpur_and_corridor_buyers_kept_other_cities_rejected():
    ok, lead = classify.judge(PROF, post("Looking for a plot in Nagpur, budget 25 lakh", "Please suggest safe layouts, we want to buy this year."), NOW)
    assert ok == "ok" and lead["tier"]
    assert classify.judge(PROF, post("Planning to buy a plot near Beltarodi under 25 lakh", "Any suggestions?"), NOW)[0] == "ok"
    for city in ("Pune Baner", "Hyderabad", "Indore"):
        assert classify.judge(PROF, post(f"Looking for a plot in {city}, budget 25 lakh", "Please suggest."), NOW)[0] == "offgeo"

def test_broker_ads_and_portals_rejected():
    spam = post("Booking open! Plots near Besa Nagpur", "Free site visit. Call for price. Limited plots left.")
    assert classify.judge(PROF, spam, NOW)[0] == "seller"
    portal = post("Looking for plot in Nagpur 25 lakh", "suggest", url="https://www.99acres.com/plot-in-nagpur-ffid")
    assert classify.judge(PROF, portal, NOW)[0] == "portal"
    assert classify.judge(PROF, post("Nagpur plot prices in 2026", "Market report."), NOW)[0] == "no_intent"

GNEWS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Google News</title>
<item><title>Little Sprouts Preschool opens new branch in Nagpur - The Daily Example</title><link>https://news.example.in/a</link>
<pubDate>Wed, 10 Dec 2026 08:00:00 GMT</pubDate></item>
<item><title>Orbit Play Zones announces franchise expansion across Maharashtra - Example Times</title><link>https://times.example.in/b</link>
<pubDate>Tue, 09 Dec 2026 08:00:00 GMT</pubDate></item>
<item><title>Nagpur sees rise in demand for daycare centres - Example Times</title><link>https://times.example.in/c</link></item>
<item><title>Ghost Toys launches store in Nagpur - Example</title><link>http://10.0.0.7/x</link></item>
</channel></rss>"""

def test_news_headlines_give_company_names():
    items = bn.parse(GNEWS)
    names = [i["company"] for i in items]
    assert names == ["Little Sprouts Preschool", "Orbit Play Zones"]          # trend headline has no company; private-host link dropped
    assert items[0]["trigger"] == "new branch" and items[1]["trigger"] == "franchise"

def test_news_companies_resolve_to_first_party_domains(monkeypatch):
    monkeypatch.setattr(http, "get_text", lambda s, url, **kw: GNEWS if "news.google.com/rss/search" in url else "")
    sites = {"Little Sprouts Preschool": ["https://www.99acres.com", "https://news.example.in", "https://littlesprouts.example.in"],
             "Orbit Play Zones": ["https://unrelated-shop.example.in"]}
    monkeypatch.setattr(bn.search, "search", lambda s, q, cc=None, limit=8: next((v for k, v in sites.items() if k in q), []))
    icp = {"target_buyer_segments": ["Preschools/Daycares"], "target_keywords": ["play-zone equipment"], "target_locations": ["Nagpur, India"]}
    cands = bn.candidates(icp, http.session(), "IN", lambda: True)
    assert [c["root"] for c in cands] == ["https://littlesprouts.example.in"]   # no match for Orbit: never guessed
    assert cands[0]["city"] == "Nagpur" and "new branch" in cands[0]["snippet"] and cands[0]["link"] == "https://news.example.in/a"

def test_news_queries_use_campaign_terms_and_triggers():
    icp = {"target_buyer_segments": ["Preschools/Daycares"], "target_keywords": [], "target_locations": ["Nagpur (Besa), India"]}
    qs = bn.queries(icp)
    assert qs and len(qs) <= bn.MAX_QUERIES and all("nagpur" in q.lower() for q in qs)
    assert any("new branch" in q for q in qs) and any("Preschools" in q for q in qs)

def test_provider_label_follows_quota_state(monkeypatch):
    quota.reset(); monkeypatch.setenv("SERPER_API_KEY", "t" + "k" * 20)
    assert quota.provider() == "serper"
    quota.note(402, ""); assert quota.provider() == "direct_free_feeds"
    quota.reset(); monkeypatch.delenv("SERPER_API_KEY")
    assert quota.provider() == "direct_free_feeds"

def test_discovery_falls_back_to_news_and_reports_provider(monkeypatch):
    quota.reset(); monkeypatch.delenv("SERPER_API_KEY", raising=False)
    seen = []
    monkeypatch.setattr(bd.serper, "candidates", lambda *a, **k: [])
    monkeypatch.setattr(bd, "_engines", lambda *a, **k: [])
    monkeypatch.setattr(bd, "_osm", lambda *a, **k: [])
    monkeypatch.setattr(bd.news, "candidates", lambda icp, s, cc, ok: [{"root": "https://a.example.in", "city": "Nagpur", "seg": "", "snippet": "x", "link": "l"}])
    monkeypatch.setattr(bd, "_judge", lambda icp, cc, cands, *a, **k: seen.extend(cands) or [])
    feed = bd.Feed()
    bd.fetch({"target_locations": ["Nagpur, India"], "target_lead_count": 5}, 10 ** 12, s=http.session(), sink=feed)
    assert [c["root"] for c in seen] == ["https://a.example.in"] and feed.stats["provider"] == "direct_free_feeds"

def test_runner_records_provider_on_run(db, monkeypatch):
    quota.reset(); monkeypatch.setenv("SERPER_API_KEY", "t" + "k" * 20); quota.note(402, "")
    def fake(name, budget=0, icp=None, sink=None, rnd=0, skip=()):
        sink.done = True; return [], None
    monkeypatch.setattr(ls, "run_connector", fake)
    cfg = {"target_keywords": ["toys"], "target_buyer_segments": ["Toy Wholesalers"], "target_lead_count": 1, "required_contact_fields": []}
    tid, cid, tok = queued(db, cfg, reserve=1, connectors=("b2b_business_discovery",), allow=False, industry="other")
    r = FakeRedis()
    with db.app() as c: runner.run_campaign(c, tid, str(cid), tok, redis=r)
    assert progress.read(r, tid, cid)["discovery_provider_used"] == "direct_free_feeds"
    rows = K.count(db, tid, "SELECT count(*) AS n FROM campaign_events WHERE event_type = 'connector.discovery' "
                            "AND metadata_json->>'discovery_provider_used' = 'direct_free_feeds'")
    assert rows == 1
    quota.reset()

def test_feeds_never_keep_private_contacts():
    ok, lead = classify.judge(PROF, post("Looking for plot in Nagpur 25 lakh", "Suggest please, call me 9876543210 or mail buyer@example.com"), NOW)
    blob = json.dumps(lead, default=str)
    assert ok == "ok" and "9876543210" not in blob and "buyer@example.com" not in blob
