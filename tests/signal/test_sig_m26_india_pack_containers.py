"""M26 gate (Slice 2): the India `in_home_construction` pack fills keywords / segments / country and adds Hinglish phrases, community scopes,
portal blocks and local-development words; public Telegram preview pages and owner-given containers (YouTube video, Reddit thread, Telegram,
pasted rows) are read and tagged CONTAINER; POST /v1/campaigns/{id}/ingest-containers only works on QUEUED / PAUSED campaigns; leads and CSV
carry `discovery` and `sub_niche`. All HTTP is mocked; every host, handle and number is synthetic."""
import datetime as dt

import pytest

from signal_platform.adapters import exporter
from signal_platform.api import routes_leads
from signal_platform.connectors.b2c_public_intent import classify, containers, platforms, profile, queries, telegram, youtube
from signal_platform.packs import registry
from signal_platform.runtime import campaign_planner

PACK = {"industry_pack": "in_home_construction", "sub_niche": "land_plots_flats"}


# ---------- registry ----------

def test_registry_options_valid_and_get():
    opts = registry.options()
    assert [o["pack"] for o in opts] == ["in_home_construction"] and opts[0]["country"] == "IN"
    keys = {s["key"] for s in opts[0]["sub_niches"]}
    assert keys == {"land_plots_flats", "home_building_consultants", "interiors_home_decor", "local_home_services", "industry_b2b_suppliers"}
    assert {s["key"]: s["mode"] for s in opts[0]["sub_niches"]}["industry_b2b_suppliers"] == "B2B"
    assert registry.valid(None, None) and registry.valid("in_home_construction", None) and registry.valid("in_home_construction", "interiors_home_decor")
    assert not registry.valid("in_home_construction", "nope") and not registry.valid("nope", None)
    assert registry.get("in_home_construction")["sub_niche"] == "land_plots_flats"          # default sub-niche


def test_apply_fills_only_empty_fields_and_adds_country():
    out = registry.apply({**PACK, "target_locations": ["Nagpur"]})
    assert "plot" in out["target_keywords"] and out["target_locations"] == ["Nagpur, India"]
    assert out["_pack"]["sub_niche"] == "land_plots_flats" and "plot lena hai" in out["_pack"]["phrases"]
    assert "site:t.me" in out["_pack"]["scopes"] and "99acres.com" in out["_pack"]["portals"]
    kept = registry.apply({**PACK, "target_keywords": ["row house"], "target_locations": ["Pune, India"]})
    assert kept["target_keywords"] == ["row house"] and kept["target_locations"] == ["Pune, India"]
    b2b = registry.apply({"industry_pack": "in_home_construction", "sub_niche": "industry_b2b_suppliers"})
    assert "Builders / Developers" in b2b["target_buyer_segments"]
    assert registry.apply({"target_keywords": ["x"]}) == {"target_keywords": ["x"]}            # no pack: unchanged
    assert "_pack" not in registry.apply({"industry_pack": "nope"})


def test_profile_and_queries_use_pack_phrases_and_scopes():
    prof = profile.build({**PACK, "target_locations": ["Nagpur"], "client_offering": "NA plots, Rs 24 lakh"})
    assert prof["cities"] == ["nagpur"] and prof["country"] == "IN" and prof["sub_niche"] == "land_plots_flats"
    assert "site:t.me" in queries.scopes(prof) and queries.scopes(prof)[-1] == ""
    all_q = " | ".join(q for r in range(4) for q, _ in queries.build(prof, rnd=r))
    assert any(p in all_q for p in ("plot lena hai", "flat lena hai", "kaunsa area best hai", "budget mein plot"))
    yt = " ".join(q for r in range(60) for q in youtube.search_queries(prof, r, n=3))   # M28: buyer queries first, development words still rotate in
    assert any(d in yt for d in ("metro", "ring road", "upcoming area"))
    plain = profile.build({"target_locations": ["Nagpur"], "target_keywords": ["plot"]})
    assert plain["phrases"] == [] and plain["sub_niche"] is None and "site:t.me" not in queries.scopes(plain)


def test_pack_portals_are_blocked_in_judge_and_plan():
    prof = profile.build({**PACK, "target_locations": ["Nagpur"]})
    why, lead = classify.judge(prof, {"url": "https://www.nobroker.in/property/plot-nagpur-x1", "title": "plot lena hai", "snippet": "Nagpur"})
    assert why == "portal" and lead is None
    plan = campaign_planner.plan({**PACK, "target_locations": ["Nagpur"], "mode": "b2c_public_intent"})
    assert "anarock.com" in plan["blocklists"]["portals"]


# ---------- Telegram public preview ----------

PAGE = """<div class="tgme_channel_info_header_title">Plots Club</div>
<div class="tgme_widget_message" data-post="plotsclub_ngp/41"><div class="tgme_widget_message_owner_name">Plots Club</div>
<div class="tgme_widget_message_text">New layout launched, call now</div><time datetime="2026-12-01T10:00:00+00:00"></time></div>
<div class="tgme_widget_message" data-post="plotsclub_ngp/42"><div class="tgme_widget_message_from_author">Member A</div>
<div class="tgme_widget_message_text">plot lena hai 25 lakh tak, kaunsa area best hai?</div><time datetime="2026-12-02T10:00:00+00:00"></time></div>
<div class="tgme_widget_message" data-post="otherchan/9"><div class="tgme_widget_message_text">x</div></div>"""


def test_telegram_channel_and_parse():
    assert telegram.channel("https://t.me/s/plotsclub_ngp") == "plotsclub_ngp" == telegram.channel("https://t.me/plotsclub_ngp/")
    for bad in ("https://t.me/joinchat/AAAA", "https://t.me/+AbCdEf", "http://t.me/s/plotsclub_ngp", "https://t.me/ab", "https://evil.example/t.me/s/x"):
        assert telegram.channel(bad) is None
    posts = telegram.parse(PAGE, "plotsclub_ngp")
    assert [p["url"] for p in posts] == ["https://t.me/plotsclub_ngp/41", "https://t.me/plotsclub_ngp/42"]
    assert posts[0]["uploader"] is True and posts[1]["uploader"] is False and posts[1]["handle"] == "Member A"
    assert posts[1]["kind"] == "comment" and "plot lena hai" in posts[1]["snippet"] and posts[1]["date"].year == 2026
    assert platforms.name("https://t.me/plotsclub_ngp/42") == "Telegram" and platforms.name("https://www.mouthshut.com/x") == "MouthShut"


def test_telegram_collect_reads_only_the_public_preview(monkeypatch):
    seen = []
    def fake(s, method, url, **kw):
        seen.append(url); return 200, PAGE
    monkeypatch.setattr(telegram.http, "request_status", fake)
    code, posts = telegram.collect(object(), "https://t.me/plotsclub_ngp", lambda: True)
    assert code == 200 and len(posts) == 2 and seen == ["https://t.me/s/plotsclub_ngp"]
    assert telegram.collect(object(), "https://t.me/joinchat/AAAA", lambda: True) == (None, [])


# ---------- containers ----------

def test_container_kind_video_id_and_cleaning():
    assert containers.kind("https://www.youtube.com/watch?v=abcdefghijk") == "youtube"
    assert containers.kind("https://youtu.be/abcdefghijk") == "youtube" and containers.kind("https://www.youtube.com/shorts/abcdefghijk") == "youtube"
    assert containers.kind("https://www.reddit.com/r/nagpur/comments/abc123/plots/") == "reddit"
    assert containers.kind("https://t.me/s/plotsclub_ngp") == "telegram"
    for bad in ("http://www.youtube.com/watch?v=abcdefghijk", "https://www.youtube.com/watch?v=short", "https://www.reddit.com/r/nagpur/",
                "https://example.in/page", "javascript:alert(1)", ""):
        assert containers.kind(bad) is None
    urls = ["https://youtu.be/abcdefghijk"] * 2 + ["https://example.in/x"] + [f"https://t.me/s/chan_{i:04d}" for i in range(30)]
    assert len(containers.clean_urls(urls)) == containers.MAX_URLS and containers.clean_urls(urls)[0] == "https://youtu.be/abcdefghijk"
    rows = containers.clean_rows([{"url": "https://www.youtube.com/watch?v=abcdefghijk&lc=Ugx1", "text": "plot lena hai Besa mein, rate?", "handle": "@buyer1"},
                                  {"url": "ftp://x.example/y", "text": "long enough text"}, {"url": "https://x.example/y", "text": "short"}, "not a dict"])
    assert len(rows) == 1 and rows[0]["handle"] == "@buyer1"


def test_containers_collect_tags_every_item_container(monkeypatch):
    monkeypatch.setattr(youtube, "video_comments", lambda s, vid, ok: (200, [{"url": f"https://www.youtube.com/watch?v={vid}&lc=c1", "kind": "comment",
                                                                         "snippet": "flat lena hai", "uploader": False}]))
    monkeypatch.setattr(containers.reddit, "comments_status", lambda s, threads, ok, limit=1: (403, []))
    monkeypatch.setattr(telegram, "collect", lambda s, url, ok: (200, telegram.parse(PAGE, "plotsclub_ngp")))
    icp = {"container_urls": ["https://youtu.be/abcdefghijk", "https://www.reddit.com/r/nagpur/comments/abc123/plots/", "https://t.me/s/plotsclub_ngp"],
           "container_rows": [{"url": "https://www.quora.com/What-is-best-area-x", "text": "Besa mein plot lena hai 24 lakh budget"}]}
    stats, posts = containers.collect(object(), {}, icp, lambda: True)
    assert {p["discovery"] for p in posts} == {"CONTAINER"} and len(posts) == 1 + 2 + 1
    assert stats["youtube"] == {"calls": 1, "posts": 1, "last": 200} and stats["reddit"]["last"] == 403 and stats["pasted"]["posts"] == 1
    assert "Besa" not in str(stats)                                                     # counts and codes only


def test_youtube_video_comments_needs_key_and_id(monkeypatch):
    monkeypatch.setattr(youtube, "key", lambda: None)
    assert youtube.video_comments(object(), "abcdefghijk", lambda: True) == (None, [])
    monkeypatch.setattr(youtube, "key", lambda: "k")
    calls = []
    def fake_get(s, ep, **kw):
        calls.append(ep)
        if ep == "videos": return 200, {"items": [{"snippet": {"title": "Plots near ring road", "channelId": "UCx"}}]}
        return 200, {"items": []}
    monkeypatch.setattr(youtube, "_get", fake_get)
    code, posts = youtube.video_comments(object(), "abcdefghijk", lambda: True)
    assert code == 200 and posts == [] and calls == ["videos", "commentThreads"]


# ---------- API ----------

def _create(c, h, **extra):
    body = {"name": "Plots", "connectors": ["hiring"], "credits": 5, "target_locations": ["Nagpur"], **extra}
    return c.post("/v1/campaigns", json=body, headers=h)


def test_packs_endpoint_and_create_stores_pack_and_containers(world):
    c, h = world["client"], world["A_admin"]
    got = c.get("/v1/campaigns/packs", headers=world["A_member"])
    assert got.status_code == 200 and got.json()["packs"][0]["pack"] == "in_home_construction"
    r = _create(c, h, **PACK, container_urls=["https://youtu.be/abcdefghijk"],
                container_rows=[{"url": "https://www.quora.com/q-x", "text": "plot lena hai Besa 24 lakh"}])
    assert r.status_code == 201, r.text
    icp = c.get(f"/v1/campaigns/{r.json()['id']}", headers=h).json()["icp"]
    assert icp["industry_pack"] == "in_home_construction" and icp["sub_niche"] == "land_plots_flats"
    assert icp["container_urls"] == ["https://youtu.be/abcdefghijk"] and len(icp["container_rows"]) == 1
    bad = _create(c, h, industry_pack="in_home_construction", sub_niche="nope", container_urls=["https://example.in/x"])
    probs = bad.json()["detail"]["preflight"]
    assert bad.status_code == 422 and "unknown industry pack / sub-niche" in probs and any("container URL" in p for p in probs)


def test_ingest_containers_only_on_queued_or_paused(world):
    c, h = world["client"], world["A_admin"]
    cid = _create(c, h, **PACK).json()["id"]
    ok = c.post(f"/v1/campaigns/{cid}/ingest-containers", headers=h,
                json={"urls": ["https://t.me/s/plotsclub_ngp"], "rows": [{"url": "https://www.quora.com/q-y", "text": "flat lena hai near metro"},
                                                                          {"url": "https://www.quora.com/q-z", "text": "x" * 8 + " ok"}]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["container_urls"] == 1 and ok.json()["container_rows"] == 2 and ok.json()["dropped_rows"] == 0
    again = c.post(f"/v1/campaigns/{cid}/ingest-containers", headers=h, json={"urls": ["https://t.me/s/plotsclub_ngp"]})
    assert again.json()["container_urls"] == 1                                          # de-duplicated
    assert c.post(f"/v1/campaigns/{cid}/ingest-containers", headers=h, json={"urls": ["https://example.in/x"]}).status_code == 422
    assert c.post(f"/v1/campaigns/{cid}/ingest-containers", headers=world["A_member"], json={"urls": []}).status_code == 403
    assert c.post(f"/v1/campaigns/{cid}/ingest-containers", headers=world["B_admin"], json={"urls": []}).status_code == 404
    assert c.post(f"/v1/campaigns/{cid}/cancel", headers=h).json()["state"] == "CANCELLED"
    assert c.post(f"/v1/campaigns/{cid}/ingest-containers", headers=h, json={"urls": []}).status_code == 409


def test_leads_and_csv_carry_discovery_and_sub_niche():
    for k in ("discovery", "sub_niche"):
        assert k in routes_leads.OUT_KEYS and k in exporter.COLUMNS
    row = {k: None for k in exporter.COLUMNS} | {"outreach": {"discovery": "CONTAINER", "sub_niche": "land_plots_flats", "matched_terms": []}}
    head, line = exporter.to_csv([row]).splitlines()[:2]
    assert "discovery" in head and "CONTAINER" in line and "land_plots_flats" in line


def test_b2c_fetch_reads_containers_first_and_tags_leads(monkeypatch):
    import time
    from signal_platform.connectors import b2c_public_intent as b2c
    now = dt.datetime.now(dt.timezone.utc)
    post = {"url": "https://www.youtube.com/watch?v=abcdefghijk&lc=Ugx9", "kind": "comment", "parent_context": "Plots in Nagpur", "title": "Plots in Nagpur",
            "snippet": "I am looking to buy a plot in Nagpur, budget 24 lakh. Which area is best? Please suggest.", "date": now - dt.timedelta(days=3),
            "cap_days": None, "handle": "@buyer9", "uploader": False, "pinned": False, "discovery": "CONTAINER"}
    seen = {}
    def fake_containers(s, prof, icp, ok):
        seen["called"] = True; return {"youtube": {"calls": 1, "posts": 1, "last": 200}}, [post]
    monkeypatch.setattr(containers, "collect", fake_containers)
    monkeypatch.setattr(b2c, "_collect", lambda *a, **k: [])
    icp = {**PACK, "target_locations": ["Nagpur"], "client_offering": "NA plots, Rs 24 lakh", "container_urls": ["https://youtu.be/abcdefghijk"]}
    sigs = b2c.fetch(icp, time.time() + 30, s=type("S", (), {})(), rnd=0)
    assert seen.get("called") and len(sigs) == 1, sigs
    out = sigs[0].get("outreach") or sigs[0]
    assert out["discovery"] == "CONTAINER" and out["sub_niche"] == "land_plots_flats"
    seen.clear()
    assert b2c.fetch(icp, time.time() + 30, s=type("S", (), {})(), rnd=1) == [] and not seen          # later bursts: containers not re-read
