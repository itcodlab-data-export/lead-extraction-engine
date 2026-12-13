"""M23 gate: buyer-only B2C. A YouTube video URL is never a lead; only a buyer's own public comment (watch?v=ID&lc=COMMENT) can be. Comments are
judged on their own text (Hinglish included) with the parent title as place / asset context. Uploader, pinned, broker, generic and off-geo comments
are rejected. A phone is kept ONLY when the buyer's own comment asks to be contacted. Search providers fail over on 402 / 429 / timeout.
All HTTP is mocked; every handle, id, number and URL is synthetic."""
import datetime as dt
import json
import time

from test_sig_m12_b2c_public_intent import ICP, NOW, PROF

from signal_platform.adapters import b2b_http as http
from signal_platform.adapters import provider_waterfall as pw
from signal_platform.adapters import search_quota as quota
from signal_platform.adapters.b2b_discovery import Feed
from signal_platform.connectors import b2c_public_intent as b2c
from signal_platform.connectors.b2c_public_intent import (
    classify,
    extra_search,
    platforms,
    reddit,
    youtube,
)
from signal_platform.runtime import waves

VID = {"id": "vidAAA11111", "title": "Residential plots near Besa Nagpur | NMRDA sanctioned", "channel": "UCowner"}

def comment(text, cid="Ugw1", age=5, handle="Sample Buyer", **kw):
    return {"url": platforms.comment_permalink(VID["id"], cid), "kind": "comment", "parent_context": VID["title"], "title": VID["title"],
            "snippet": text, "date": NOW - dt.timedelta(days=age), "cap_days": None, "handle": handle, "uploader": False, "pinned": False, **kw}

def test_video_url_is_never_a_lead_and_lc_permalink_is_kept():
    for url in ("https://www.youtube.com/watch?v=vidAAA11111", "https://www.youtube.com/shorts/vidAAA11111", "https://youtu.be/vidAAA11111"):
        post = {"url": url, "title": "I am planning to buy a plot in Besa Nagpur, budget 25 lakh", "snippet": "My family wants a plot near Besa, suggest.",
                "date": NOW, "handle": None}
        assert classify.judge(PROF, post, NOW)[0] == "video"
    why, lead = classify.judge(PROF, comment("Rate kya hai? 1000 sqft plot chahiye, loan milega kya"), NOW)
    assert why == "ok" and "&lc=Ugw1" in lead["source_url"] and lead["post_kind"] == "comment"
    assert lead["buyer_quote"].startswith("Rate kya hai") and lead["parent_context"].startswith("Residential plots near Besa")
    assert platforms.canon(platforms.comment_permalink("v1", "c1")) != platforms.canon(platforms.comment_permalink("v1", "c2"))

def test_hinglish_buyer_asks_are_accepted():
    for text in ("kitne ka hai ye plot?", "send details please, interested", "site visit possible this sunday?", "NMRDA hai kya?",
                 "share brochure", "contact number?", "Plot available hai kya Besa me? budget 25 lakh"):
        assert classify.judge(PROF, comment(text), NOW)[0] == "ok", text

def test_uploader_pinned_broker_generic_and_offgeo_comments_are_rejected():
    assert classify.judge(PROF, comment("Rate kya hai?", uploader=True), NOW)[0] == "uploader"
    assert classify.judge(PROF, comment("Rate kya hai?", pinned=True), NOW)[0] == "uploader"
    assert classify.judge(PROF, comment("We have plots in Besa at best price, contact me for details"), NOW)[0] == "seller"
    assert classify.judge(PROF, comment("Nice video 👍"), NOW)[0] == "generic"
    assert classify.judge(PROF, comment("good info"), NOW)[0] == "generic"
    assert classify.judge(PROF, comment("Rate kya hai? I am looking in Pune Wakad actually"), NOW)[0] == "offgeo"
    assert classify.judge(PROF, comment("Rate kya hai?", age=700), NOW)[0] == "stale"

def test_phone_only_when_the_buyer_asks_to_be_contacted_and_never_in_the_quote():
    why, lead = classify.judge(PROF, comment("Interested in 1000 sqft plot, please call me 9876543210"), NOW)
    assert why == "ok" and lead["public_contact_in_post"] == "9876543210" and "9876543210" not in lead["buyer_quote"] + lead["evidence_snippet"]
    why, lead = classify.judge(PROF, comment("Rate kya hai? 9876543210"), NOW)                     # a number without a contact ask is not kept
    assert why == "ok" and lead["public_contact_in_post"] is None and "9876543210" not in lead["buyer_quote"]
    sig = b2c.signal.build(PROF, lead, ICP)
    assert sig["contact"] == {"profile_url": lead["canon"]} and "buyer_quote" in sig["outreach"] and "parent_context" in sig["outreach"]

def test_youtube_api_parsing_flags_uploader_and_needs_a_key(monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    assert youtube.collect(None, PROF, 0, lambda: True) == (None, [])
    data = {"items": [{"snippet": {"topLevelComment": {"id": "c1", "snippet": {"authorChannelId": {"value": "UCowner"}, "authorDisplayName": "Owner",
                                                                                "textOriginal": "Call us for plots", "publishedAt": "2026-12-01T10:00:00Z"}}}},
                      {"snippet": {"topLevelComment": {"id": "c2", "snippet": {"authorChannelId": {"value": "UCbuyer"}, "authorDisplayName": "Buyer",
                                                                                "textOriginal": "rate kya hai", "publishedAt": "2026-12-01T10:00:00Z"}}}}]}
    out = youtube.parse_comments(data, VID)
    assert [c["uploader"] for c in out] == [True, False] and all("&lc=" in c["url"] for c in out)
    assert youtube.parse_videos({"items": [{"id": {"videoId": "ok_ID-1"}, "snippet": {"title": "t", "channelId": "UC"}}, {"id": {"videoId": "bad/id"}}]}) == \
        [{"id": "ok_ID-1", "title": "t", "channel": "UC", "desc": ""}]

def test_reddit_comments_skip_op_sticky_and_deleted():
    thread = [{"data": {"children": [{"data": {"title": "Plots near Besa Nagpur?", "author": "op"}}]}},
              {"data": {"children": [
                  {"kind": "t1", "data": {"author": "mod", "body": "Rules", "permalink": "/r/nagpur/comments/t1/x/m1/", "stickied": True, "created_utc": 1765000000}},
                  {"kind": "t1", "data": {"author": "[deleted]", "body": "x", "permalink": "/r/nagpur/comments/t1/x/m2/", "created_utc": 1765000000}},
                  {"kind": "t1", "data": {"author": "buyer1", "body": "I want a plot near Besa too, budget 25 lakh", "permalink": "/r/nagpur/comments/t1/x/m3/",
                                          "created_utc": 1765000000}}]}}]
    out = reddit.parse_comments(json.dumps(thread))
    assert [c["handle"] for c in out] == ["u/mod", "u/buyer1"] and out[0]["pinned"] and not out[1]["pinned"]
    assert out[1]["url"].endswith("/m3/") and out[1]["parent_context"] == "Plots near Besa Nagpur?"

def test_waterfall_fails_over_on_402_429_and_timeout():
    stats, calls = {}, []
    def prov(name, code, posts):
        def f(q): calls.append(name); return code, posts
        return f
    wf = pw.Waterfall([("serper", prov("serper", 402, [])), ("ddg", prov("ddg", 429, [])), ("brave", prov("brave", 0, [])),
                       ("tavily", prov("tavily", 200, [{"url": "u"}])), ("off", None)], stats)
    assert wf.search("q") == ("tavily", [{"url": "u"}])
    assert wf.search("q2") == ("tavily", [{"url": "u"}]) and calls == ["serper", "ddg", "brave", "tavily", "tavily"]
    assert stats["serper"]["fails"] == 1 and stats["tavily"]["posts"] == 2 and "off" not in stats and wf.used() == ["tavily"]

def test_serper_402_fails_over_to_ddg_and_records_provider_stats(monkeypatch):
    quota.reset()
    monkeypatch.setenv("SERPER_API_KEY", "t" + "k" * 20)
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    monkeypatch.setattr(http, "POLITE_SEC", 0)
    monkeypatch.setattr(http, "RESOLVER", lambda h, p, *a: [(2, 1, 6, "", ("93.184.216.34", p))])
    monkeypatch.setattr(http, "post_status", lambda s, url, **kw: (402, "Not enough credits"))
    ddg = ('<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.reddit.com%2Fr%2Fnagpur%2Fcomments%2Fw1%2Fplot%2F">'
           'Looking for plot near Besa Nagpur 25 lakh</a><a class="result__snippet">2 days ago — I am planning to buy a plot near Besa, budget 25 lakh. Suggest?</a></div>')
    monkeypatch.setattr(http, "get_text", lambda s, url, **kw: ddg if "duckduckgo.com/html" in url else "")
    monkeypatch.setattr(http, "request_status", lambda s, m, url, **kw: (200, ddg) if "duckduckgo.com/html" in url else (404, ""))   # M25: real statuses
    feed = Feed()
    b2c.fetch({**ICP, "_providers": ["serper", "ddg"]}, time.time() + 20, sink=feed)
    st = feed.stats["waterfall"]
    assert st["serper"]["fails"] == 1 and st["serper"]["calls"] == 1 and st["ddg"]["posts"] >= 1 and "ddg" in feed.stats["provider"]
    assert feed.stats["accepted"] >= 1 and not any("youtube" in k for k in st)
    cp = waves.fresh(4); waves.note_waterfall(cp, st); waves.note_waterfall(cp, st)
    assert cp["provider_state"]["waterfall"]["serper"]["fails"] == 2
    quota.reset()

def test_brave_and_tavily_only_with_a_key(monkeypatch):
    monkeypatch.delenv("BRAVE_API_KEY", raising=False); monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    assert extra_search.brave(None) is None and extra_search.tavily(None) is None
    assert extra_search.parse_brave(json.dumps({"web": {"results": [{"url": "https://www.quora.com/x", "title": "t", "description": "d"},
                                                                     {"url": "http://127.0.0.1/x"}]}}))[0]["url"] == "https://www.quora.com/x"
    assert len(extra_search.parse_brave(json.dumps({"web": {"results": [{"url": "http://10.0.0.1/a"}]}}))) == 0
    assert extra_search.parse_tavily(json.dumps({"results": [{"url": "https://www.reddit.com/r/nagpur/comments/q/", "title": "t", "content": "c"}]}))
