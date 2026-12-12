"""M16 gate: Serper quota failover + Rs 0 direct public feeds. When Serper answers 400 "Not enough credits" / 402 / 429, the run logs
SERPER_QUOTA_EXHAUSTED, stops calling Serper for a cool-down, records the state for the UI badge, and b2c_public_intent switches to direct public
feeds (Reddit search JSON, Google News India RSS, DuckDuckGo HTML). All HTTP is mocked (no live internet); posts, handles and URLs are synthetic."""
import datetime as dt
import json
import time

import pytest
from test_sig_m11_outreach_runner import FakeRedis
from test_sig_m12_b2c_public_intent import ICP, NOW, PROF

from signal_platform.adapters import b2b_http as http
from signal_platform.adapters import search_quota as quota
from signal_platform.connectors import b2c_public_intent as b2c
from signal_platform.connectors.b2c_public_intent import classify, engines, news, reddit
from signal_platform.runtime import search_status

FRESH = int((dt.datetime.now(dt.UTC) - dt.timedelta(days=4)).timestamp())

def _child(pid, title, text, sub="nagpur", author="sample_buyer", created=FRESH, nsfw=False, permalink=None):
    return {"kind": "t3", "data": {"title": title, "selftext": text, "subreddit": sub, "author": author, "created_utc": created, "over_18": nsfw,
                                   "permalink": permalink or f"/r/{sub}/comments/{pid}/post/"}}

REDDIT_JSON = json.dumps({"kind": "Listing", "data": {"children": [
    _child("m16a", "Looking for NMRDA plot near Besa Nagpur, budget 25 lakh", "We want to buy a residential plot near Besa or Pipla this year. Any suggestions on safe layouts?"),
    _child("m16b", "Want to buy a plot in Pune Baner under 30 lakh", "Any suggestions?", sub="pune"),
    _child("m16c", "Booking open! NMRDA plots for sale near MIHAN Nagpur", "Limited plots left, free site visit, call now", author="promo_seller"),
    _child("m16d", "Nagpur plot 25 lakh", "adult", nsfw=True),
    _child("m16e", "Looking for plot near Hingna Nagpur", "Planning to buy, need suggestions", permalink="http://10.0.0.9/r/nagpur/comments/x/"),
]}})
GNEWS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Google News</title>
<item><title>Nagpur real estate: plot prices rise along Wardha Road - The Daily Example</title><link>https://news.example.in/nagpur-plot-prices</link>
<pubDate>Wed, 10 Dec 2026 08:00:00 GMT</pubDate><description>Developers report demand near MIHAN.</description><source url="https://news.example.in">The Daily Example</source></item>
<item><title>Internal</title><link>http://127.0.0.1/a</link><pubDate>Wed, 10 Dec 2026 08:00:00 GMT</pubDate></item>
</channel></rss>"""

@pytest.fixture(autouse=True)
def _clean_quota():
    quota.reset(); yield; quota.reset()

def _fake(monkeypatch, serper=(400, '{"message":"Not enough credits","statusCode":400}')):
    monkeypatch.setenv("SERPER_API_KEY", "t" + "k" * 20)
    monkeypatch.setattr(http, "POLITE_SEC", 0)
    monkeypatch.setattr(http, "RESOLVER", lambda h, p, *a: [(2, 1, 6, "", ("93.184.216.34", p))])
    quota.reset()
    calls = []
    def status(s, method, url, **kw):
        calls.append(url)
        if "serper.dev" in url: return serper
        if "reddit.com/r/" in url and "search.json" in url: return 200, REDDIT_JSON
        if "news.google.com/rss" in url: return 200, GNEWS
        return 404, ""
    monkeypatch.setattr(http, "request_status", status)
    return calls

def test_serper_credit_error_marks_quota_and_stops_paid_calls(monkeypatch):
    calls = _fake(monkeypatch)
    b2c.fetch(ICP, time.time() + 20)
    assert quota.exhausted() and quota.state() == "QUOTA_EXHAUSTED"
    assert sum("serper.dev" in c for c in calls) == 1                 # first credit error stops every later Serper call in this cool-down
    for code in (402, 429):
        _fake(monkeypatch, serper=(code, ""))
        b2c.fetch(ICP, time.time() + 5)
        assert quota.exhausted(), code
    _fake(monkeypatch, serper=(400, '{"message":"Query not allowed"}'))   # a plain bad request is not a quota problem
    b2c.fetch(ICP, time.time() + 5)
    assert not quota.exhausted()

def test_quota_failover_uses_direct_feeds_and_keeps_only_nagpur_buyers(monkeypatch):
    calls = _fake(monkeypatch)
    sigs = b2c.fetch(ICP, time.time() + 20)
    assert any("reddit.com/r/nagpur/search.json" in c and "sort=new" in c for c in calls)
    assert any(c.startswith("https://news.google.com/rss/search?") and "gl=IN" in c and "ceid=IN:en" in c for c in calls)
    urls = [s["source_url"] for s in sigs]
    assert any("/comments/m16a/" in u for u in urls)
    assert not any(x in u for u in urls for x in ("m16b", "m16c", "m16d", "10.0.0.9", "127.0.0.1", "news.example.in"))
    lead = next(s for s in sigs if "/comments/m16a/" in s["source_url"])
    o = {**lead.get("outreach", {}), **lead}
    for f in ("platform", "public_handle", "freshness_badge", "signal_reason_type", "pain_or_achievement", "matched_terms", "source_url", "outreach_hook"):
        assert o.get(f), f
    assert o["platform"] == "Reddit" and o["public_handle"] == "u/sample_buyer"
    assert lead["contact"].get("email") is None and lead["contact"].get("phone") is None
    assert all(".json?" in c and c.startswith("https://www.reddit.com/") for c in calls if "/comments/m16" in c)   # M23: only Reddit's public comment JSON

def test_reddit_json_parser_is_safe():
    posts = reddit.parse_json(REDDIT_JSON)
    assert {p["handle"] for p in posts} >= {"u/sample_buyer"} and all(p["date"] for p in posts)
    assert not any("m16d" in p["url"] or "10.0.0.9" in p["url"] for p in posts)
    assert reddit.parse_json("not json") == [] and reddit.parse_json('{"data": 5}') == [] and reddit.parse_json("") == []

def test_google_news_rss_is_parsed_safely_and_articles_are_not_buyers():
    items = news.parse(GNEWS)
    assert [p["url"] for p in items] == ["https://news.example.in/nagpur-plot-prices"] and items[0]["date"] is not None
    assert news.parse('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss><channel></channel></rss>') == [] and news.parse("<html/>") == []
    assert classify.judge(PROF, {**items[0], "date": NOW - dt.timedelta(days=1)}, NOW)[0] != "ok"

def test_bing_rss_is_no_longer_used():
    assert all("bing.com" not in u for _, u in engines.urls("looking for plot nagpur", "IN"))

def test_run_state_is_recorded_for_the_ui_badge():
    r = FakeRedis()
    assert search_status.read(r) == "UNKNOWN" and search_status.read(None) == "UNKNOWN"
    search_status.mark(r, "QUOTA_EXHAUSTED")
    assert search_status.read(r) == "QUOTA_EXHAUSTED"
    search_status.mark(r, "bogus")
    assert search_status.read(r) == "QUOTA_EXHAUSTED"
    class Down:
        def set(self, *a, **k): raise OSError
        def get(self, *a): raise OSError
    search_status.mark(Down(), "OK")
    assert search_status.read(Down()) == "UNKNOWN"

def test_overview_reports_paid_search_state(world):
    c = world["client"]
    body = c.get("/v1/overview", headers=world["A_member"]).json()
    assert body["search"]["serper"] in ("OK", "QUOTA_EXHAUSTED", "NO_KEY", "UNKNOWN")
