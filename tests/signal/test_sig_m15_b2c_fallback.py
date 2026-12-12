"""M15 gate: when Serper returns nothing (quota spent / API error / no key), b2c_public_intent still finds public buyer posts through keyless
public result pages (DuckDuckGo HTML; Bing RSS was dropped in M16 because it ignores the query). All HTTP is mocked; posts and URLs are synthetic. Nothing is fetched from a result URL."""
import time

import pytest
from test_sig_m12_b2c_public_intent import ICP

from signal_platform.adapters import b2b_http as http, search_quota as quota
from signal_platform.connectors import b2c_public_intent as b2c
from signal_platform.connectors.b2c_public_intent import engines

RSS = """<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>Bing</title><link>https://www.bing.com/</link>
<item><title>Looking for NMRDA plot near Besa Nagpur under 25 lakhs</title><link>https://www.reddit.com/r/nagpur/comments/fb1/looking_for_plot/</link>
<description>Planning to buy a residential plot near Besa, budget around 25 lakh. Which layouts are safe?</description><pubDate>Thu, 11 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Plots for sale Nagpur booking open</title><link>https://www.99acres.com/plots-in-nagpur</link><description>Book your plot now</description></item>
<item><title>Internal</title><link>http://10.0.0.7/x</link><description>Nagpur plot 25 lakh want to buy</description></item>
</channel></rss>"""
DDG = """<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.quora.com%2FWhich-area-is-best-to-buy-a-plot-in-Nagpur">Which area is best to buy a plot in Nagpur?</a>
<a class="result__snippet">3 weeks ago — I want to buy a plot in Nagpur around 25 lakh, Wardha Road or Hingna? Need suggestions.</a></div>"""

@pytest.fixture(autouse=True)
def _clean_quota():
    quota.reset(); yield; quota.reset()

def _fake(monkeypatch, rss=RSS, ddg=DDG):
    monkeypatch.setenv("SERPER_API_KEY", "t" + "k" * 20)
    monkeypatch.setattr(http, "POLITE_SEC", 0)
    monkeypatch.setattr(http, "RESOLVER", lambda h, p, *a: [(2, 1, 6, "", ("93.184.216.34", p))])
    monkeypatch.setattr(http, "post_status", lambda s, url, **kw: (500, ""))     # Serper errors on every query
    calls = []
    def get(s, url, **kw):
        calls.append(url)
        if "bing.com/search" in url: return rss
        if "duckduckgo.com/html" in url: return ddg
        return ""
    monkeypatch.setattr(http, "get_text", get)
    monkeypatch.setattr(http, "request_status", lambda s, m, url, **kw: (200, t) if (t := get(s, url, **kw)) else (404, ""))   # status-aware feeds (M25)
    return calls

def test_serper_empty_falls_back_to_public_result_pages(monkeypatch):
    calls = _fake(monkeypatch, ddg=DDG.replace("quora.com%2FWhich-area-is-best-to-buy-a-plot-in-Nagpur", "reddit.com%2Fr%2Fnagpur%2Fcomments%2Ffb1%2Flooking_for_plot%2F"))
    sigs = b2c.fetch(ICP, time.time() + 20)
    urls = [s["source_url"] for s in sigs]
    assert any("reddit.com/r/nagpur/comments/fb1" in u for u in urls)
    assert all("99acres" not in u and "10.0.0.7" not in u for u in urls)
    assert not any("bing.com" in c for c in calls)
    assert 0 < sum("duckduckgo.com/html" in c for c in calls) <= b2c.ENGINE_QUERIES
    assert all(".json?" in c for c in calls if c.startswith("https://www.reddit.com/r/nagpur/comments"))  # M23: only Reddit's public comment JSON, never the HTML page
    assert not any(c.startswith("https://www.quora.com") for c in calls)                                                   # other result pages are never fetched
    for s in sigs:
        assert s["contact"].get("email") is None and s["contact"].get("phone") is None

def test_rss_pubdate_is_not_used_as_post_date_and_ddg_snippet_date_is():
    rss = engines.parse_rss(RSS)
    assert rss[0]["url"].startswith("https://www.reddit.com/") and all(p["date"] is None for p in rss)
    assert not any("10.0.0.7" in p["url"] for p in rss)
    d = engines.parse_html(DDG)
    assert d[0]["url"] == "https://www.quora.com/Which-area-is-best-to-buy-a-plot-in-Nagpur" and d[0]["date"] is not None
    assert d[0]["snippet"].startswith("I want to buy a plot")

def test_ddg_results_are_used_and_unsafe_feeds_are_ignored(monkeypatch):
    _fake(monkeypatch, rss="<html>challenge</html>")
    sigs = b2c.fetch(ICP, time.time() + 20)
    assert any("quora.com/Which-area-is-best-to-buy-a-plot-in-Nagpur" in s["source_url"] for s in sigs)
    assert engines.parse_rss('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss><channel></channel></rss>') == []

def test_no_fallback_when_serper_answers(monkeypatch):
    from test_sig_m12_b2c_public_intent import fake_http
    _, calls = fake_http(monkeypatch)
    b2c.fetch(ICP, time.time() + 20)
    assert not any("bing.com/search" in c or "duckduckgo.com" in c for c in calls)
