"""M32 gate: b2c_public_intent is keyless by design (Serper optional, public-feed fallback), so a worker without
SERPER_API_KEY (GitHub bulk shard) still runs it instead of failing the campaign in seconds with providers {}."""
import pathlib
from signal_platform.security import source_registry as reg

def test_b2c_runs_without_serper_key(monkeypatch):
    for k in ("SERPER_API_KEY", "SERPER_API_KEYS"): monkeypatch.delenv(k, raising=False)
    assert reg.missing_credentials("b2c_public_intent") == []
    assert reg.missing_credentials("b2b_business_discovery") == []

def test_keyed_connectors_still_need_their_key(monkeypatch):
    for k in ("YOUTUBE_API_KEY", "YOUTUBE_API_KEYS"): monkeypatch.delenv(k, raising=False)
    assert reg.missing_credentials("youtube") == ["YOUTUBE_API_KEY"]

def test_bulk_worker_maps_secrets_by_name_only():
    wf = (pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/signal_bulk_worker.yml").read_text()
    for name in ("DATABASE_URL", "REDIS_URL", "TAVILY_API_KEY", "YOUTUBE_API_KEY", "SERPER_API_KEY"):
        assert "${{ secrets." + name + " }}" in wf

# ---------- B2B Tavily fallback (free tier, capped) ----------
import json
from signal_platform.adapters import b2b_tavily as tav, b2b_http as http, provider_pool as kp, search_quota as quota

ICP = {"country_code": "IN", "target_locations": ["Pune"], "target_buyer_segments": ["builders"], "target_keywords": ["builders"]}
FAKE = "tvly-test-not-a-real-key"

def _env(monkeypatch, key=True):
    for k in ("SERPER_API_KEY", "SERPER_API_KEYS", "TAVILY_API_KEY", "TAVILY_API_KEYS"): monkeypatch.delenv(k, raising=False)
    if key: monkeypatch.setenv("TAVILY_API_KEY", FAKE)
    kp.reset(); quota.reset()

def test_tavily_absent_without_key(monkeypatch):
    _env(monkeypatch, key=False)
    monkeypatch.setattr(http, "post_status", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call without a key")))
    assert tav.candidates(ICP, None, "IN", lambda: True) == []

def test_tavily_candidates_capped_deduped_and_key_never_in_results(monkeypatch):
    _env(monkeypatch)
    calls = []
    def post(s, url, **kw):
        calls.append(json.loads(kw["data"]))
        return 200, json.dumps({"results": [{"url": "https://acme-builders.in/contact", "content": "Pune builders"},
                                            {"url": "https://acme-builders.in/about", "content": "dup"},
                                            {"url": "https://www.justdial.com/Pune/builders", "content": "directory"}]})
    monkeypatch.setattr(http, "post_status", post)
    out = tav.candidates(ICP, None, "IN", lambda: True, limit=3)
    assert len(calls) <= 3 and all(c["search_depth"] == "basic" and c["country"] == "india" for c in calls)
    assert [c["root"] for c in out] == ["https://acme-builders.in"]
    assert FAKE not in json.dumps(out)

def test_tavily_stops_when_every_key_is_spent(monkeypatch):
    _env(monkeypatch)
    n = []
    monkeypatch.setattr(http, "post_status", lambda s, url, **kw: n.append(1) or (432, "usage limit exceeded"))
    assert tav.candidates(ICP, None, "IN", lambda: True, limit=10) == [] and len(n) <= 2

def test_discovery_uses_tavily_only_when_serper_gives_nothing(monkeypatch):
    from signal_platform.adapters import b2b_discovery as d
    seen = []
    monkeypatch.setattr(d.serper, "candidates", lambda *a, **k: [])
    monkeypatch.setattr(d.tavily, "candidates", lambda *a, **k: seen.append("tavily") or [])
    monkeypatch.setattr(d, "_engines", lambda *a, **k: seen.append("ddg") or [])
    monkeypatch.setattr(d.news, "candidates", lambda *a, **k: [])
    monkeypatch.setattr(d, "_osm", lambda *a, **k: [])
    import time
    d.fetch({**ICP, "_providers": ["serper", "ddg"]}, time.time() + 5)
    assert seen == ["tavily", "ddg"]
    seen.clear(); monkeypatch.setattr(d.serper, "candidates", lambda *a, **k: [{"root": "https://acme-builders.in"}])
    monkeypatch.setattr(d, "_judge", lambda *a, **k: [])
    d.fetch({**ICP, "_providers": ["serper", "ddg"]}, time.time() + 5)
    assert seen == []

# ---------- bulk worker HMAC preflight ----------
def test_shard_without_hmac_keys_reports_code_and_claims_nothing(monkeypatch, capsys):
    import logging
    from signal_platform.runtime import bulk_shard as bs
    monkeypatch.setenv("SIGNAL_APP_DSN", "postgresql://db.example.com/x?sslmode=require")
    monkeypatch.setenv("SIGNAL_REDIS_URL", "rediss://r.example.com:6379")
    for k in bs.HMAC_KEYS: monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(bs, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not claim a campaign")))
    try:
        assert bs.main(["--shard", "1", "--of", "2"]) == 0
    finally:
        for h in list(logging.getLogger().handlers): logging.getLogger().removeHandler(h)
    assert capsys.readouterr().out.strip() == "shard=1/2 status=no_hmac_keys"
    for k in bs.HMAC_KEYS: monkeypatch.setenv(k, "t" * 32)
    assert bs.hmac_ready()
    monkeypatch.setenv(bs.HMAC_KEYS[1], "short")
    assert not bs.hmac_ready()

def test_bulk_worker_maps_hmac_keys_by_name():
    wf = (pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/signal_bulk_worker.yml").read_text()
    for name in ("CONTACT_LOCK_HMAC_KEY", "ERASURE_HMAC_KEY"):
        assert name + ": ${{ secrets." + name + " }}" in wf

# ---------- B2B state / city proof (F9) ----------
def test_b2b_geo_stamps_only_what_the_site_shows():
    from signal_platform.runtime import runner
    geo = {"state_slug": "maharashtra", "city_slug": None}
    locs = ["Nagpur, Maharashtra", "Pune, Maharashtra", "Maharashtra, India"]
    assert runner.b2b_geo({"place_text": "office: baner road, pune 411045"}, geo, locs) == {"state_slug": "maharashtra"}
    assert runner.b2b_geo({"place_text": "registered office mumbai, maharashtra"}, geo, locs) == {"state_slug": "maharashtra"}
    assert runner.b2b_geo({"place_text": "showroom in indore, madhya pradesh"}, geo, locs) == {}
    assert runner.b2b_geo({"place_text": "punekar"}, geo, locs) == {}              # whole words only
    assert runner.b2b_geo({}, geo, locs) == {}
    city = {"state_slug": "maharashtra", "city_slug": "nagpur"}
    assert runner.b2b_geo({"place_text": "wardha road, nagpur"}, city, locs) == {"state_slug": "maharashtra", "city_slug": "nagpur"}
    assert runner.b2b_geo({"place_text": "pune"}, city, locs) == {"state_slug": "maharashtra"}
    assert runner.b2b_geo({"place_text": "anything"}, {"state_slug": None, "city_slug": None}, locs) == {}

def test_b2b_signal_carries_first_party_place_text():
    from signal_platform.adapters import b2b_discovery as d
    sig = d._signal("Acme", {"city": "Pune, Maharashtra", "addr": "Baner, Pune"}, {"website": "https://acme-builders.in"},
                    {"segment": "builders", "type": "launch", "snippet": "s", "score": 5, "email": None, "phone": None, "icp": {}, "text": "About us PUNE"})
    assert "baner, pune" in sig["place_text"] and "about us pune" in sig["place_text"]

# ---------- B2C: a property site's own article is never a buyer (B3 live leak) ----------
def test_unknown_site_article_is_seller_but_first_person_question_counts():
    from signal_platform.connectors.b2c_public_intent import classify, profile
    prof = profile.build({"country_code": "IN", "target_locations": ["Nagpur, Maharashtra"], "target_keywords": ["plot in Nagpur under 24 lakh", "flat in Nagpur"],
                          "sub_niche": "land_plots_flats", "industry_pack": "in_home_construction"})
    blog = {"url": "https://acme-realty.example.in/blog/post-1", "title": "# Future of Property Investment in Nagpur",
            "snippet": "## Why Besa and Manish Nagar are the best areas to invest in Nagpur. Plot prices range from 20 lakh.", "date": None, "cap_days": 365}
    assert classify.judge(prof, blog)[0] == "seller"
    guide = {**blog, "title": "Manish Nagar property prices", "snippet": "When comparing a flat in Nagpur, buyers should inspect the property."}
    assert classify.judge(prof, guide)[0] == "seller"
    ask = {**blog, "title": "Plot in Nagpur", "snippet": "I am looking for a plot in Nagpur near Besa, budget 24 lakh. Which area is better?"}
    assert classify.judge(prof, ask)[0] == "ok"
