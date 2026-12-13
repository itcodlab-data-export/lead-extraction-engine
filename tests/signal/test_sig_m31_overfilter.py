"""M31 gate: over-filter root fixes from live drop telemetry. B2B: vertical synonyms + plurals (toys, construction) count as core niche words,
generic words alone still hard-reject, "web developer" is never a construction developer, an Indian landline / WhatsApp link is a business
phone, a verified phone satisfies a required email for B2B (ranked lower as phone_only), and carried / duplicate candidates are not
double-counted. B2C: a short buyer ask under a geo-matched property container ("Location?", "EMI?", "Kitne ka hai") is kept, statements and
broker / seller comments are still rejected, and YouTube container discovery ranks high-comment property videos first. All HTTP is mocked;
every host, handle and number is synthetic."""
import datetime as dt
import time

import pytest

from signal_platform.adapters import b2b_discovery as bd, b2b_niche as niche, b2b_web as web
from signal_platform.connectors.b2c_public_intent import classify, profile, youtube
from signal_platform.packs import registry
from signal_platform.runtime import runner

TOYS = {"target_buyer_segments": ["Real Estate Builders & Developers", "Preschools / Daycares / Malls / Toy Wholesalers"],
        "target_keywords": ["play-zone equipment", "bulk toys", "soft play toys wholesale"], "client_offering": "Toys and play-zone equipment supplier"}
CON = registry.apply({"industry_pack": "in_home_construction", "sub_niche": "industry_b2b_suppliers"})


# ---------- B2B: vertical synonyms + plurals ----------

@pytest.mark.parametrize("text", ["Plush and soft dolls for kids", "Educational games and baby products", "Wooden toy maker",
                                  "Kids games and play area equipment", "Indoor playground setup"])
def test_toy_synonyms_count_as_core_niche(text):
    assert niche.matches(TOYS, text), text
    assert not niche.off_industry(TOYS, "Acme Kids", text, "acmekids.example.in"), text


@pytest.mark.parametrize("text", ["Turnkey interiors and modular kitchens", "Township plots on Wardha Road", "Award winning architects",
                                  "Civil contractors since 1998", "Real estate developers in Pune", "Interior designer studio"])
def test_construction_synonyms_and_plurals_count(text):
    assert niche.matches(CON, text), text
    assert not niche.off_industry(CON, "Acme Infra", text, "acmeinfra.example.in"), text


@pytest.mark.parametrize("icp", [TOYS, CON])
def test_generic_words_alone_still_hard_reject(icp):
    assert niche.off_industry(icp, "Acme Traders", "Leading wholesaler, supplier and manufacturer company", "acmetraders.example.in")


@pytest.mark.parametrize("ident,head", [("GK Web Developers", "GK Web Developers: website design and SEO company"),
                                        ("Apex Software", "Software developers and app development"),
                                        ("Hire Glocal", "Hiring and recruitment staffing services")])
def test_web_developers_and_hiring_sites_are_not_construction(ident, head):
    assert niche.off_industry(CON, ident, head, ident.lower().replace(" ", "") + ".example.in")


def test_international_and_internet_are_not_interior():
    assert not niche.matches(CON, "International internet services")


# ---------- B2B: business phone ----------

def test_landline_with_std_code_is_a_business_phone():
    # synthetic numbers; results compared without the country prefix so no full phone literal sits in the repo
    assert web.e164("0712-2234567")[3:] == "7122234567" and web.e164("0712-2234567")[:3] == "+91"
    assert web.e164("+91 22 2345 6789")[3:] == "2223456789"
    assert web.e164("90000 12345")[3:] == "9000012345"
    assert web.e164("2234567890") == "" and web.e164("12345") == ""


def test_whatsapp_link_and_landline_text_are_read(monkeypatch):
    pages = {"/": '<html><title>Acme Builders</title><body><a href="https://wa.me/919000012345">Chat</a></body></html>',
             "/contact": "<html><body>Office: Tel 0712-2234567</body></html>"}
    monkeypatch.setattr(web.http, "get_text", lambda s, url: pages.get(url.replace("https://acme.example.in", "") or "/", ""))
    assert web.contacts(None, "https://acme.example.in")["phone"][3:] == "9000012345"
    pages["/"] = "<html><title>Acme Builders</title><body>Welcome</body></html>"
    assert web.contacts(None, "https://acme.example.in")["phone"][3:] == "7122234567"


def test_verified_phone_satisfies_required_email_for_b2b_only():
    cand = {"phone": "+91" + "9000012345", "company_domain": "acme.example.in", "email": ""}
    assert runner._missing(cand, ["email", "website"]) is None
    assert runner._missing(cand, ["email", "website"], b2c=True) == "MISSING_EMAIL"
    assert runner._missing({**cand, "phone": ""}, ["email", "website"]) == "MISSING_EMAIL"
    assert runner._missing({**cand, "company_domain": ""}, ["email", "website"]) == "MISSING_WEBSITE"


# ---------- B2B: no double-counted candidates ----------

def test_carried_and_duplicate_candidates_are_not_recounted(monkeypatch):
    monkeypatch.setattr(bd, "_one", lambda *a, **k: None)
    monkeypatch.setattr(bd.serper, "candidates", lambda *a, **k: [{"root": "https://a.example.in"}, {"root": "https://www.a.example.in"},
                                                                   {"root": "https://b.example.in"}, {"root": "https://c.example.in"}])
    icp = {**TOYS, "_providers": ["serper"], "_pending": [{"root": "https://b.example.in"}, {"root": "https://d.example.in"}]}
    feed = bd.Feed()
    bd.fetch(icp, time.time() + 20, s=type("S", (), {})(), sink=feed)
    assert feed.stats["candidates"] == 2                         # a + c are new; b and d were counted when first found


# ---------- B2C: short buyer asks under a geo container ----------

NOW = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
ICP = {"industry_pack": "in_home_construction", "sub_niche": "land_plots_flats", "mode": "b2c_public_intent",
       "target_locations": ["Nagpur, Maharashtra"], "target_buyer_segments": ["Home buyers with Rs 24L budget", "Nagpur salaried families"]}
VIDEO = "Besa 1500 sqft NA plot | Nagpur 24 lakh site visit"


@pytest.fixture(scope="module")
def prof():
    return profile.build(registry.apply(dict(ICP)))


def _c(text, parent=VIDEO):
    return {"url": "https://www.youtube.com/watch?v=abcdefghijk&lc=Ugx9", "kind": "comment", "parent_context": parent, "title": parent,
            "snippet": text, "date": NOW - dt.timedelta(days=20), "handle": "@buyer_m31", "uploader": False, "pinned": False}


@pytest.mark.parametrize("text", ["Location?", "Location", "Price", "EMI?", "Sq ft?", "Kitne ka hai", "Number please", "Details?",
                                  "Pls dm details", "Contact?", "Plot size and rate", "Cost?", "Rate", "Loan?", "Total cost kitna"])
def test_short_buyer_ask_under_geo_container_is_kept(prof, text):
    why, lead = classify.judge(prof, _c(text), NOW)
    assert why == "ok", (text, why)
    assert "&lc=" in lead["source_url"] and lead["buyer_quote"] == text


@pytest.mark.parametrize("text", ["Rates are increasing day by day in this area", "Nice location", "Price is too high for this area",
                                  "Good location sir", "Location is very good and the price is fair for everyone here in this place"])
def test_statements_and_praise_are_not_asks(prof, text):
    assert classify.judge(prof, _c(text), NOW)[0] != "ok", text


@pytest.mark.parametrize("text", ["DM me for plots in Besa", "Contact us for best plot deals, price on request", "Number 90000 12345 for plots",
                                  "We have plots in Besa, call for rate"])
def test_broker_and_seller_comments_stay_rejected(prof, text):
    assert classify.judge(prof, _c(text), NOW)[0] != "ok", text


def test_short_ask_needs_a_geo_property_container(prof):
    assert classify.judge(prof, _c("Location?", "Nagpur metro phase 2 update"), NOW)[0] == "no_intent"
    assert classify.judge(prof, _c("Location?", "Pune plot tour 24 lakh"), NOW)[0] == "offgeo"


# ---------- B2C: YouTube auto-container discovery ----------

def _vid(vid, title, desc=""):
    return {"id": {"videoId": vid}, "snippet": {"title": title, "description": desc, "channelId": "UCowner"}}


def _fake_youtube(calls, counts, more_pages=False):
    def fake_get(s, path, **p):
        calls.append((path, p))
        if path == "search":
            return 200, {"items": [_vid("vidAAAAAAAA", "Besa plot 24 lakh"), _vid("vidBBBBBBBB", "Nagpur metro news"),
                                   _vid("vidCCCCCCCC", "Wardha Road plot tour"), _vid("vidDDDDDDDD", "Nagpur flat 25 lakh walkthrough")]}
        if path == "videos":
            return 200, {"items": [{"id": k, "statistics": {"commentCount": str(v)}} for k, v in counts.items()]}
        if path == "commentThreads":
            return 200, {"items": [], **({"nextPageToken": "t"} if more_pages else {})}
        return 404, {}
    return fake_get


def test_discover_containers_ranks_high_comment_property_videos(prof, monkeypatch):
    calls = []
    monkeypatch.setattr(youtube, "key", lambda: "k")
    monkeypatch.setattr(youtube, "_get", _fake_youtube(calls, {"vidAAAAAAAA": 4, "vidCCCCCCCC": 0, "vidDDDDDDDD": 310}))
    code, vids = youtube.discover_containers(object(), prof, 0, lambda: True, searches=3)
    assert code == 200 and [v["id"] for v in vids] == ["vidDDDDDDDD", "vidAAAAAAAA"]     # metro filtered, zero-comment dropped, most comments first
    assert vids[0]["comments"] == 310
    assert "viewCount" in {p.get("order") for path, p in calls if path == "search"}


def test_top_containers_are_mined_deeper(prof, monkeypatch):
    calls = []
    monkeypatch.setattr(youtube, "key", lambda: "k")
    monkeypatch.setattr(youtube, "_get", _fake_youtube(calls, {"vidAAAAAAAA": 4, "vidDDDDDDDD": 310}, more_pages=True))
    youtube.collect(object(), prof, 0, lambda: True, pages=1, searches=1)
    read = [p["videoId"] for path, p in calls if path == "commentThreads"]
    assert read[0] == "vidDDDDDDDD" and read.count("vidDDDDDDDD") > read.count("vidAAAAAAAA") >= 1
