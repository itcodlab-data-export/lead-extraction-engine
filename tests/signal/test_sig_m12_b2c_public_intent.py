"""M12 gate: `b2c_public_intent` (public buyer-intent listening). All HTTP is mocked (no live internet); posts, handles and URLs are
synthetic. Only public self-published posts are used: no email/phone is ever required, extracted or invented for a consumer."""
import datetime as dt, json, time
import sigkit as K
from signal_platform.adapters import b2b_http as http, legacy_sources as ls
from signal_platform.connectors import b2c_public_intent as b2c
from signal_platform.connectors.b2c_public_intent import classify, dates, guard, platforms, profile, queries, reddit
from signal_platform.db import session, state_machine as sm
from signal_platform.runtime import runner
from signal_platform.security import source_registry as reg
from test_sig_m11_outreach_runner import FakeRedis

NOW = dt.datetime(2026, 12, 12, 6, 0, tzinfo=dt.timezone.utc)
ICP = {"client_offering": "NMRDA / RL sanctioned residential plots near Nagpur around ₹25 Lakhs (MIHAN, Wardha Road, Besa-Pipla, Hingna, Jamtha, Koradi Road, Kanholi, Samruddhi Expressway)",
       "target_buyer_segments": ["Direct Homebuyers Looking for Plots", "NRI / Nagpur Investors", "MIHAN & Nagpur Salaried Professionals Seeking Residential Land"],
       "target_keywords": ["looking for plot Nagpur", "buy plot Wardha Road MIHAN Besa", "NMRDA RL plot 25 lakh Nagpur", "best area to buy plot Nagpur",
                           "residential plot Hingna Jamtha Koradi Kanholi"],
       "target_locations": ["Nagpur, Maharashtra, India"], "target_lead_count": 100, "required_contact_fields": []}
PUNE = {"client_offering": "2BHK flats near Baner around ₹60 Lakhs", "target_keywords": ["looking for flat Pune", "2bhk Baner Wakad"],
        "target_buyer_segments": ["First time flat buyers"], "target_locations": ["Pune, Maharashtra, India"]}
PROF = profile.build(ICP)
REDDIT = "https://www.reddit.com/r/nagpur/comments/abc123/looking_for_nmrda_plot/"

def post(url=REDDIT, title="Looking for NMRDA plot near Wardha Road Nagpur under 25 lakhs", snippet="Hi all, planning to buy a residential plot, budget is around 25 lakhs.",
         age=3, handle="u/sample_buyer", **kw):
    return {"url": url, "title": title, "snippet": snippet, "date": NOW - dt.timedelta(days=age) if age is not None else None, "handle": handle, **kw}

def test_profile_is_derived_only_from_the_campaign():
    assert PROF["cities"] == ["nagpur"] and PROF["country"] == "IN" and PROF["budget"][:2] == (15.0, 35.0)
    assert {"wardha", "mihan", "besa", "pipla", "hingna", "jamtha", "koradi", "kanholi", "samruddhi"} <= set(PROF["corridors"])
    assert "plot" in PROF["assets"] and "nmrda" in PROF["legal"]
    p = profile.build(PUNE)
    assert p["cities"] == ["pune"] and p["budget"][:2] == (36.0, 84.0) and {"baner", "wakad"} <= set(p["corridors"]) and "nagpur" not in str(p)

def test_first_person_buyer_post_is_hot_with_full_outreach_payload():
    why, lead = classify.judge(PROF, post(), NOW)
    assert why == "ok" and lead["tier"] == "HOT" and lead["score"] >= 75
    assert lead["platform"] == "Reddit" and lead["public_handle"] == "u/sample_buyer" and lead["freshness_badge"] == "Last 7d"
    assert lead["source_url"] == REDDIT and lead["signal_reason_type"] == "Budget Match (20–30L)"
    assert {"plot", "nagpur", "wardha", "25 lakh"} <= set(lead["matched_terms"]) and 0 < len(lead["evidence_snippet"]) <= 240
    assert "Wardha" in lead["pain_or_achievement"] and 0 < len(lead["outreach_hook"]) <= 320 and "http" not in lead["outreach_hook"]
    assert lead["post_date"] == (NOW - dt.timedelta(days=3)).date().isoformat()

def test_reason_types_follow_the_buyers_own_words():
    legal = post(title="Is it safe to buy NMRDA RL plot near Besa Nagpur?", snippet="Need help verifying title and registry before I book.")
    assert classify.judge(PROF, legal, NOW)[1]["signal_reason_type"] == "NMRDA / Legal Verification Doubt"
    cmp_ = post(title="Wardha Road vs Besa for a plot in Nagpur, which area is better?", snippet="Comparing layouts, want to buy this year.")
    assert classify.judge(PROF, cmp_, NOW)[1]["signal_reason_type"] == "Area Comparison"
    inv = post(title="Want to invest in a plot near Hingna Nagpur", snippet="Looking for appreciation in 3 years, any suggestions?")
    assert classify.judge(PROF, inv, NOW)[1]["signal_reason_type"] in ("Investment Intent", "Budget Match (20–30L)", "Active Plot Search")

def test_broker_spam_and_listing_portals_are_hard_rejected():
    spam = post(url="https://www.reddit.com/r/nagpur/comments/zz1/spam/", title="Booking open! NMRDA plots for sale near MIHAN call now", snippet="Limited plots left. Free site visit. Starting from just 9 lakh.")
    assert classify.judge(PROF, spam, NOW) == ("seller", None)
    for host in ("99acres.com", "magicbricks.com", "housing.com", "nobroker.in", "squareyards.com", "commonfloor.com", "olx.in", "makaan.com",
                 "roofandfloor.com", "propertywala.com", "justdial.com", "sulekha.com", "indiamart.com"):
        assert classify.judge(PROF, post(url=f"https://www.{host}/nagpur/plots-for-sale-1"), NOW) == ("portal", None), host
    both = post(title="Looking for buyers! Plots for sale near MIHAN Nagpur, booking open", snippet="Which one do you want? book your plot today")
    assert classify.judge(PROF, both, NOW)[0] == "seller"

def test_no_buyer_intent_or_other_city_or_stale_is_rejected():
    news = post(title="Nagpur plot prices rise as MIHAN expands", snippet="Real estate market report on residential plots in Nagpur.")
    assert classify.judge(PROF, news, NOW)[0] == "no_intent"
    us = post(url="https://www.reddit.com/r/realestate/comments/q/x/", title="Looking to buy a plot of land in Austin Texas under $50k", snippet="Any suggestions on which county?")
    assert classify.judge(PROF, us, NOW)[0] == "offgeo"
    pune = post(title="Looking for a plot in Pune under 25 lakhs", snippet="Which area is best?")
    assert classify.judge(PROF, pune, NOW)[0] == "offgeo"
    assert classify.judge(PROF, post(age=20 * 30), NOW)[0] == "stale"
    assert classify.judge(PROF, post(age=400), NOW)[0] in ("ok", "low_score")          # 13 months is old but inside 18 months

def test_unknown_date_uses_the_search_freshness_tier_not_a_made_up_date():
    why, lead = classify.judge(PROF, post(age=None, cap_days=30), NOW)
    assert why == "ok" and lead["post_date"] is None and lead["freshness_badge"] in ("Last 30d", "Last 7d")
    assert lead["date_confidence"] == "tier" and lead["occurred_at"] <= NOW

def test_dates_parse_relative_and_absolute():
    assert dates.parse("3 days ago", NOW).date().isoformat() == "2026-12-09" and dates.parse("2 years ago", NOW).year == 2024
    assert dates.parse("Mar 12, 2026", NOW).date().isoformat() == "2026-03-12" and dates.parse("2026-11-02T10:00:00Z", NOW).day == 2
    assert dates.parse("", NOW) is None and dates.parse("soon", NOW) is None

def test_platforms_and_handles():
    assert platforms.name("https://www.reddit.com/r/x/comments/1/a") == "Reddit" and platforms.name("https://www.indianrealestateforum.com/threads/a.1/") == "IREF"
    assert platforms.name("https://www.quora.com/Q") == "Quora" and platforms.name("https://x.com/abc/status/1") == "X" and platforms.name("https://youtu.be/1") == "YouTube"
    assert platforms.name("https://someforum.example/t/1") == "Forum"
    assert platforms.handle("https://x.com/some_user/status/99") == "some_user" and platforms.handle(REDDIT) is None
    assert platforms.canon("https://www.youtube.com/watch?v=A1") != platforms.canon("https://www.youtube.com/watch?v=B2")
    assert platforms.canon("https://www.reddit.com/r/a/comments/1/x/?utm=1") == platforms.canon("https://reddit.com/r/a/comments/1/x")

def test_ssrf_private_addresses_are_never_used():
    pub = lambda h, p, *a: [(2, 1, 6, "", ("93.184.216.34", p))]
    priv = lambda h, p, *a: [(2, 1, 6, "", ("10.0.0.5", p))]
    for bad in ("http://127.0.0.1/x", "http://10.1.2.3/p", "http://169.254.169.254/latest", "http://[::1]/", "http://localhost/", "file:///etc/passwd", "ftp://a.test/x"):
        assert not guard.public_url(bad, pub), bad
    assert not guard.public_url("https://rebind.test/p", priv) and guard.public_url("https://www.reddit.com/r/a", pub)

def test_queries_are_dynamic_first_person_and_hold_no_hardcoded_urls():
    q = [x[0] for x in queries.build(PROF, 0, 80)]
    low = " ".join(q).lower()
    for must in ("site:reddit.com", "site:indianrealestateforum.com", "site:quora.com", "site:x.com", "site:youtube.com", "nagpur", "25 lakh", "looking for",
                 "want to buy", "planning to buy", "nmrda", "which area", "wardha"):
        assert must in low, must
    assert "http" not in low and len(set(q)) == len(q) and q != [x[0] for x in queries.build(PROF, 1, 80)]
    pq = " ".join(x[0] for x in queries.build(profile.build(PUNE), 0, 60)).lower()
    assert "pune" in pq and "60 lakh" in pq and "nagpur" not in pq and "baner" in pq

ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><author><name>/u/sample_buyer</name></author>
<title>Looking for plot near Besa Nagpur under 25 lakhs</title><link href="https://www.reddit.com/r/nagpur/comments/r1/looking/"/>
<updated>2026-12-10T05:00:00+00:00</updated><content type="html">&lt;p&gt;Which area is best for a residential plot? I am planning to buy.&lt;/p&gt;</content></entry></feed>"""

def test_reddit_rss_is_parsed_with_public_handle_and_date():
    p = reddit.parse(ATOM)
    assert len(p) == 1 and p[0]["handle"] == "u/sample_buyer" and p[0]["date"].day == 10 and "residential plot" in p[0]["snippet"] and "<p>" not in p[0]["snippet"]
    assert reddit.parse("not xml") == [] and reddit.parse("") == []

def _org(n, title, snippet, date, host="www.reddit.com/r/nagpur/comments"):
    return {"title": title, "link": f"https://{host}/{n}/x/", "snippet": snippet, "date": date}

class Serper:
    def __init__(self, month, year): self.month, self.year, self.bodies = month, year, []
    def __call__(self, s, url, **kw):
        body = json.loads(kw["data"]); self.bodies.append(body); self.last_headers = kw.get("headers", {})
        return json.dumps({"organic": {"qdr:m": self.month, "qdr:y": self.year}.get(body.get("tbs"), [])})

MONTH = [_org("m1", "Looking for plot near Besa Nagpur under 25 lakhs", "Planning to buy a residential plot, which area is best?", "5 days ago"),
         _org("m2", "Booking open! NMRDA plots near MIHAN", "Free site visit. Call now. Limited plots left.", "1 day ago"),
         {"title": "Plots in Nagpur", "link": "https://www.99acres.com/plots-in-nagpur", "snippet": "Looking for plots? 100 listings", "date": "2 days ago"},
         _org("m3", "Want to buy plot Wardha Road Nagpur 25 lakh budget", "Anyone bought NMRDA sanctioned land recently? Suggest layouts.", "2 weeks ago"),
         {"title": "Looking for plot near MIHAN", "link": "http://10.0.0.5/internal", "snippet": "Nagpur plot 25 lakh want to buy", "date": "1 day ago"}]
YEAR = [_org("y1", "Which area to buy plot in Nagpur around 25 lakh?", "Looking for suggestions on Hingna vs Jamtha.", "8 months ago"),
        _org("y2", "Looking for plot in Nagpur", "I want to buy a plot, any suggestion? Nagpur 25 lakh", "3 years ago"),
        _org("y3", "Looking to buy a plot of land in Austin Texas", "Under $50k, suggestions?", "1 month ago", host="www.reddit.com/r/austin/comments"),
        _org("m1", "Looking for plot near Besa Nagpur under 25 lakhs", "Planning to buy a residential plot, which area is best?", "5 days ago")]

def fake_http(monkeypatch, month=MONTH, year=YEAR):
    monkeypatch.setenv("SERPER_API_KEY", "t" + "k" * 20)
    monkeypatch.setattr(http, "POLITE_SEC", 0)
    monkeypatch.setattr(http, "RESOLVER", lambda h, p, *a: [(2, 1, 6, "", ("93.184.216.34", p))])
    fake = Serper(month, year); calls = []
    monkeypatch.setattr(http, "post_status", lambda s, url, **kw: (200, fake(s, url, **kw)))
    monkeypatch.setattr(http, "get_text", lambda s, url, **kw: (calls.append(url), "")[1])
    monkeypatch.setattr(http, "request_status", lambda s, m, url, **kw: (calls.append(url), (404, ""))[1])   # status-aware feeds (M25)
    return fake, calls

def test_fetch_keeps_only_real_nagpur_buyers_freshest_first(monkeypatch):
    fake, calls = fake_http(monkeypatch)
    from signal_platform.adapters import b2b_discovery as bd
    feed = bd.Feed(); sigs = b2c.fetch(ICP, time.time() + 30, sink=feed)
    urls = [s["source_url"] for s in sigs]
    assert len(sigs) == len(set(urls)) == 3 and feed.stats["accepted"] == 3 and feed.q.qsize() == 3
    assert all("99acres" not in u and "10.0.0.5" not in u and "austin" not in u.lower() for u in urls)
    assert sigs[0]["outreach"]["freshness_badge"] == "Last 7d" and sigs[-1]["outreach"]["freshness_badge"] == "< 1 yr"      # freshest first
    bodies = fake.bodies
    assert all(b["gl"] == "in" and b["hl"] == "en" for b in bodies)
    tiers = [b.get("tbs") for b in bodies]; assert tiers.index("qdr:m") < tiers.index("qdr:y") and set(tiers) == {"qdr:m", "qdr:y"}
    assert feed.stats["candidates"] >= 7 and feed.stats["filtered_out"] >= 4
    for s in sigs:
        o = s["outreach"]; assert s["contact"].get("email") is None and s["contact"].get("phone") is None and s["contact"]["profile_url"]
        assert o["platform"] == "Reddit" and o["tier"] in ("HOT", "WARM") and o["source_url"] == s["source_url"] and o["outreach_hook"]

def test_fetch_without_serper_key_falls_back_cleanly(monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setattr(http, "get_text", lambda s, url, **kw: "")
    monkeypatch.setattr(http, "request_status", lambda s, m, url, **kw: (0, ""))
    assert b2c.fetch(ICP, time.time() + 5) == []

def test_b2b_contact_gate_is_unchanged_and_b2c_needs_no_private_data():
    b2b = ls.to_item({"source_platform": "b2b_business_discovery", "source_url": "https://x.test", "company": "X", "signal": "s", "country": "INDIA",
                      "contact": {"email": "", "phone": "", "website": "https://x.test"}})
    assert ls._contact_candidates(b2b) == []                                    # B2B: no email and no phone -> nothing to save
    sig = b2c.signal.build(PROF, classify.judge(PROF, post(), NOW)[1], ICP)
    item = ls.to_item(sig); cand = ls.enrich(item)
    assert len(cand) == 1 and cand[0]["email"] is None and cand[0]["phone"] is None and cand[0]["profile_url"] and cand[0]["origin_class"] == "PUBLIC_SIGNAL"
    assert cand[0]["country_code"] == "IN" and item["signal_occurred_at"] == NOW - dt.timedelta(days=3)
    assert "@" not in json.dumps(sig["outreach"]).replace("u/sample_buyer", "")

def test_runner_saves_b2c_leads_with_outreach_and_no_private_contact(db, monkeypatch):
    fake_http(monkeypatch)
    from test_sig_m11_outreach_runner import queued
    icp = {**ICP, "target_lead_count": 3}
    tid, ind = db.new_tenant("real_estate", credits_amount=50)
    cid, tok, _h = K.campaign(db, tid, ind, reserve=5, running=False, recipe=json.dumps({"connectors": [b2c.NAME]}), icp=json.dumps(icp),
                              campaign_mode="B2C", max_signal_age_days=365)
    with db.app() as c, session.tenant_tx(c, tid) as t:
        tok = sm.transition(t, cid, tok, "RESERVED", "QUEUED"); reg.set_permission(t, tid, b2c.NAME, True)
    with db.app() as c: end = runner.run_campaign(c, tid, str(cid), tok, redis=FakeRedis())
    assert end in ("SUCCEEDED", "PARTIAL_SUCCESS")
    with db.app() as c, session.tenant_tx(c, tid) as t:
        rows = t.execute("SELECT email_norm, phone_e164, profile_url, outreach FROM contacts").fetchall()
    assert len(rows) == 3 and all(r["email_norm"] is None and r["phone_e164"] is None and r["profile_url"] for r in rows)
    need = {"platform", "public_handle", "post_date", "freshness_badge", "score", "tier", "signal_reason_type", "pain_or_achievement", "matched_terms",
            "evidence_snippet", "source_url", "outreach_hook"}
    assert all(need <= set(r["outreach"]) for r in rows)

def test_registry_exposes_connector_default_on_and_needs_only_the_serper_key(monkeypatch):
    assert reg.REGISTRY[b2c.NAME][1] == () and b2c.NAME in reg.DEFAULT_ON          # keyless since F8: Serper optional (M15 fallback)
