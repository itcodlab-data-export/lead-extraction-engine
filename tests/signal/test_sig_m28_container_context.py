"""M28 gate: B2C parent-container context. A short viewer comment ("Rate kya hai?") under a property video / thread whose title or description
names the campaign's city or one of its localities AND a property topic inherits that geo + topic + budget and can become a buyer lead, while
the strict buyer-only guard stays: video URL never a lead, uploader / pinned / broker / portal / generic / stale comments rejected. YouTube
search is buyer-first (city + asset + budget, locality + city + asset, tours), only container videos with comments are read, and the run keeps a
per-provider funnel. All HTTP is mocked; every host, handle and number is synthetic."""
import datetime as dt

import pytest

from signal_platform.connectors import b2c_public_intent as b2c
from signal_platform.connectors.b2c_public_intent import classify, profile, youtube
from signal_platform.packs import localities, registry
from signal_platform.runtime import waves

NOW = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
ICP = {"industry_pack": "in_home_construction", "sub_niche": "land_plots_flats", "mode": "b2c_public_intent",
       "target_locations": ["Nagpur, Maharashtra"], "target_buyer_segments": ["Home buyers with Rs 24L budget", "Nagpur salaried families"]}
VIDEO = "Besa 1500 sqft NA plot | Nagpur 24 lakh site visit"


@pytest.fixture(scope="module")
def prof():
    return profile.build(registry.apply(dict(ICP)))


def _c(text, parent=VIDEO, days=30, **kw):
    return {"url": "https://www.youtube.com/watch?v=abcdefghijk&lc=Ugx1", "kind": "comment", "parent_context": parent, "title": parent,
            "snippet": text, "date": NOW - dt.timedelta(days=days), "handle": "@buyer_test", "uploader": False, "pinned": False, **kw}


# ---------- profile ----------

def test_profile_reads_budget_from_segments_localities_and_flats(prof):
    assert prof["budget"] == (14.4, 33.6, 24.0)
    for loc in ("wardha road", "mihan", "besa", "pipla", "beltarodi", "hingna", "jamtha", "koradi", "kanholi", "samruddhi", "nmrda"):
        assert loc in prof["corridors"]
    assert {"plot", "flat", "property"} <= set(prof["core"]) and prof["tours"]


def test_localities_lookup_is_per_country_and_city():
    assert "besa" in localities.of("IN", ["nagpur"]) and localities.of("IN", ["pune"]) == [] and localities.of(None, ["nagpur"]) == []
    plain = profile.build({"target_locations": ["Nagpur, India"], "target_keywords": ["plot"]})
    assert "mihan" in plain["corridors"]


# ---------- comment inherits the container ----------

@pytest.mark.parametrize("text", ["Rate kya hai?", "Price?", "Location details bhejo", "Interested", "Contact number?", "Loan milega?",
                                  "Sq ft rate?", "NMRDA RL hai kya?", "Details please", "Mujhe bhi chahiye, budget 22 lakh"])
def test_short_viewer_comment_inherits_geo_topic_budget(prof, text):
    why, lead = classify.judge(prof, _c(text), NOW)
    assert why == "ok", text
    assert "&lc=" in lead["source_url"] and lead["buyer_quote"] == text and lead["parent_context"].startswith("Besa")
    assert lead["post_kind"] == "comment" and lead["public_handle"] == "@buyer_test"


@pytest.mark.parametrize("parent", ["Wardha Road plot tour, 20 lakh", "MIHAN NMRDA plots", "Pipla flat 25 lakh walkthrough"])
def test_locality_only_title_counts_as_nagpur(prof, parent):
    assert classify.judge(prof, _c("Rate kya hai?", parent), NOW)[0] == "ok"


def test_comment_without_property_container_is_not_a_buyer(prof):
    assert classify.judge(prof, _c("Rate kya hai?", "Nagpur metro phase 2 update"), NOW)[0] == "no_intent"
    assert classify.judge(prof, _c("Rate kya hai?", "Pune plot tour 24 lakh"), NOW)[0] == "offgeo"


@pytest.mark.parametrize("post,why", [
    (dict(uploader=True), "uploader"), (dict(pinned=True), "uploader"), (dict(days=600), "stale"),
])
def test_guard_rejects_owner_pinned_stale(prof, post, why):
    days = post.pop("days", 30)
    assert classify.judge(prof, _c("Rate kya hai?", days=days, **post), NOW) == (why, None)


@pytest.mark.parametrize("text,why", [("nice video", "generic"), ("👍👍", "generic"), ("Plots available, call me broker deal", "seller")])
def test_guard_rejects_generic_and_broker_comments(prof, text, why):
    assert classify.judge(prof, _c(text), NOW)[0] == why


def test_video_and_portal_urls_are_never_leads(prof):
    assert classify.judge(prof, {**_c("Rate kya hai?"), "url": "https://www.youtube.com/watch?v=abcdefghijk", "kind": "post"}, NOW) == ("video", None)
    for host in ("99acres.com", "magicbricks.com", "housing.com", "nobroker.in", "olx.in", "justdial.com", "indiamart.com"):
        assert classify.judge(prof, {**_c("plot chahiye Besa"), "url": f"https://www.{host}/x1", "kind": "post"}, NOW)[0] == "portal", host


def test_contact_only_when_buyer_wrote_it_and_asked(prof):
    _, lead = classify.judge(prof, _c("Interested, call me on 90000 00000"), NOW)
    assert lead["public_contact_in_post"] == "90000 00000"
    assert classify.judge(prof, _c("Rate kya hai?"), NOW)[1]["public_contact_in_post"] is None


# ---------- YouTube discovery ----------

def test_search_queries_are_buyer_first_dev_last(prof):
    first = youtube.search_queries(prof, 0, n=3)
    assert first == ["nagpur plot 24 lakh", "nagpur plot 20 lakh", "nagpur plot 25 lakh"]
    seen = " | ".join(q for r in range(40) for q in youtube.search_queries(prof, r, n=3))
    for q in ("wardha road nagpur plot", "mihan nagpur plot", "besa nagpur plot", "nagpur residential plot tour"):
        assert q in seen
    assert any(d in seen for d in ("metro", "ring road"))


def test_container_ok_needs_place_and_topic(prof):
    assert youtube.container_ok(prof, {"title": "Besa NA plot tour", "desc": ""})
    assert youtube.container_ok(prof, {"title": "Site visit", "desc": "Nagpur 2bhk flat at 24 lakh"})
    assert not youtube.container_ok(prof, {"title": "Nagpur metro update", "desc": "traffic news"})
    assert not youtube.container_ok(prof, {"title": "Plot tour 24 lakh", "desc": "Pune"})


def _vid(vid, title, desc="", ch="UCowner"):
    return {"id": {"videoId": vid}, "snippet": {"title": title, "description": desc, "channelId": ch}}


def test_collect_reads_only_container_videos_with_comments(prof, monkeypatch):
    calls = []

    def fake_get(s, path, **p):
        calls.append((path, p.get("q") or p.get("videoId") or p.get("id")))
        if path == "search":
            return 200, {"items": [_vid("vidAAAAAAAA", "Besa plot 24 lakh"), _vid("vidBBBBBBBB", "Nagpur metro news"),
                                   _vid("vidCCCCCCCC", "Wardha Road plot tour")]}
        if path == "videos":
            return 200, {"items": [{"id": "vidAAAAAAAA", "statistics": {"commentCount": "4"}}, {"id": "vidCCCCCCCC", "statistics": {"commentCount": "0"}}]}
        if path == "commentThreads":
            return 200, {"items": [{"snippet": {"topLevelComment": {"id": "Ugx1", "snippet": {"textOriginal": "Rate kya hai?", "authorDisplayName": "@buyer_test",
                                                                                         "authorChannelId": {"value": "UCviewer"}, "publishedAt": "2026-11-01T00:00:00Z"}}}},
                                   {"snippet": {"topLevelComment": {"id": "Ugx2", "snippet": {"textOriginal": "Call for plots", "authorDisplayName": "Owner",
                                                                                         "authorChannelId": {"value": "UCowner"}, "publishedAt": "2026-11-01T00:00:00Z"}}}}]}
        return 404, {}

    monkeypatch.setattr(youtube, "key", lambda: "k")
    monkeypatch.setattr(youtube, "_get", fake_get)
    code, posts = youtube.collect(object(), prof, 0, lambda: True, pages=1, searches=1)
    assert code == 200
    read = [v for p, v in calls if p == "commentThreads"]
    assert read == ["vidAAAAAAAA"]                                   # metro video filtered, zero-comment tour skipped
    assert all("&lc=" in p["url"] for p in posts) and posts[0]["parent_context"].startswith("Besa plot")
    assert [p["uploader"] for p in posts] == [False, True] and {p["via"] for p in posts} == {"youtube"}
    assert "relevanceLanguage" not in str(calls)


# ---------- per-provider funnel ----------

def test_funnel_line_counts_only():
    assert b2c.funnel_line({"youtube": {"ok": 2, "offgeo": 5}, "tavily": {"no_intent": 40}}) == "tavily:no_intent=40 | youtube:offgeo=5,ok=2"
    assert b2c.funnel_line({}) == "none"


def test_funnel_is_kept_in_checkpoint_and_badges():
    cp = waves.fresh(3)
    waves.note_waterfall(cp, {"youtube": {"calls": 1, "posts": 9, "fails": 0, "last": 200}})
    waves.note_funnel(cp, {"youtube": {"ok": 2, "no_intent": 7}})
    waves.note_funnel(cp, {"youtube": {"ok": 1}, "news_rss": {"offgeo": 3}})
    b = waves.provider_badges(cp)
    assert b["youtube"] == {"posts": 9, "fails": 0, "last": 200, "reasons": {"ok": 3, "no_intent": 7}}
    assert b["news_rss"]["reasons"] == {"offgeo": 3} and waves.note_funnel(cp, None) is None


def test_fetch_tags_providers_and_reports_funnel(prof, monkeypatch):
    posts = [_c("Rate kya hai?", via="youtube"), {**_c("nice video"), "url": "https://www.youtube.com/watch?v=abcdefghijk&lc=Ugx2", "via": "youtube"}]
    monkeypatch.setattr(b2c, "_collect", lambda *a, **k: posts)

    class Sink:
        cancel, done = False, False
        def __init__(self): self.stats, self.got = {"crawled": 0, "contacts": 0, "filtered_out": 0}, []
        def put(self, s): self.got.append(s)

    sink = Sink()
    b2c.fetch(registry.apply(dict(ICP)), deadline=9e12, s=type("S", (), {})(), sink=sink)
    assert sink.stats["funnel_by_provider"] == {"youtube": {"ok": 1, "generic": 1}} and len(sink.got) == 1


def test_capitalised_asset_words_are_never_places():
    p = profile.build(registry.apply({**ICP, "target_keywords": ["2BHK flat Nagpur", "Flat in Nagpur", "residential plot Wardha Road Besa MIHAN"]}))
    assert "2bhk" not in p["corridors"] and "flat" not in p["corridors"] and {"besa", "mihan"} <= set(p["corridors"])
    assert classify.judge(p, _c("2bhk rate kya hai?", "2BHK flat tour 24 lakh"), NOW)[0] == "offgeo"


def test_runner_saves_b2c_buyers_without_keyword_phrase_and_with_city_slugs(db, monkeypatch):
    """Live Nagpur run read 731 posts and saved 0: classifier-approved buyers were then dropped by the B2B keyword-phrase filter
    ("plot in Nagpur under 24 lakh" never appears verbatim in a comment) and by the geo gate (candidates carried no state / city slug)."""
    import json
    import sigkit as K
    from signal_platform.db import session, state_machine as sm
    from signal_platform.runtime import runner
    from signal_platform.security import source_registry as reg
    from test_sig_m11_outreach_runner import FakeRedis
    import uuid
    from test_sig_m12_b2c_public_intent import _org, fake_http
    u = uuid.uuid4().hex[:8]                                  # fresh thread URLs: industry locks are shared across tenants
    fake_http(monkeypatch, month=[_org(f"{u}a", "Looking for plot near Besa Nagpur under 25 lakhs", "Planning to buy a residential plot, which area is best?", "5 days ago"),
                                  _org(f"{u}b", "Want to buy plot Wardha Road Nagpur 25 lakh budget", "Anyone bought NMRDA sanctioned land recently?", "2 weeks ago")],
              year=[_org(f"{u}c", "Which area to buy plot in Nagpur around 25 lakh?", "Looking for suggestions on Hingna vs Jamtha.", "8 months ago")])
    icp = {"target_keywords": ["plot in Nagpur under 24 lakh", "flat in Nagpur 24 lakh budget", "2BHK flat Nagpur"],
           "target_buyer_segments": ["Home buyers with ₹24L budget", "Nagpur salaried families"], "target_locations": ["Nagpur, Maharashtra"],
           "target_lead_count": 3, "required_contact_fields": [], "mode": "b2c_public_intent"}
    tid, ind = db.new_tenant("real_estate", credits_amount=50)
    cid, tok, _h = K.campaign(db, tid, ind, reserve=5, running=False, recipe=json.dumps({"connectors": [b2c.NAME]}), icp=json.dumps(icp),
                              campaign_mode="B2C", max_signal_age_days=365, country_code="IN", state_slug="maharashtra", city_slug="nagpur")
    with db.app() as c, session.tenant_tx(c, tid) as t:
        tok = sm.transition(t, cid, tok, "RESERVED", "QUEUED"); reg.set_permission(t, tid, b2c.NAME, True)
    with db.app() as c: end = runner.run_campaign(c, tid, str(cid), tok, redis=FakeRedis())
    with db.app() as c, session.tenant_tx(c, tid) as t:
        rows = t.execute("SELECT profile_url FROM contacts").fetchall()
        why = [r["reason"] for r in t.execute("SELECT metadata_json->>'reason' AS reason FROM campaign_events WHERE event_type = 'item.rejected'").fetchall()]
    assert end in ("SUCCEEDED", "PARTIAL_SUCCESS") and len(rows) >= 2 and all(r["profile_url"] for r in rows)
    assert "ICP_MISMATCH" not in why and "GEO" not in why
