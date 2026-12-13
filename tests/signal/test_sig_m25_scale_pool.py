"""M25 gate (scale S1): regression tests for the root causes of the 1-lead / 0-lead runs, then the scale pieces.
1. A blocked provider (DuckDuckGo timeout, Reddit 403 / 429 from a cloud IP) is recorded with its REAL status, never as '200, 0 posts'.
2. B2B sites the burst deadline cut off are NOT marked seen: they are carried to the next burst (pending queue) instead of being lost.
3. Free-tier key pools rotate round-robin and rest a spent key (402 / 429 / 403 quota) while the next key answers; keys never leak into stats.
4. SearXNG is called only on its configured host (SSRF allowlist), never on a result host, with a <= 6 s timeout.
5. When Serper is spent, the free search tier (SearXNG / Tavily / Brave before DuckDuckGo) still finds Reddit threads through site: queries.
6. Targets 500 / 1000 are accepted and get a longer budget and more bursts. YouTube search rotates over the campaign's own places.
All HTTP is mocked; every key, id, handle and URL is synthetic."""
import json
import threading
import time

from test_sig_m12_b2c_public_intent import ICP, PROF

from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import b2b_http as http
from signal_platform.adapters import b2b_web as web
from signal_platform.adapters import provider_pool as kp
from signal_platform.adapters import search_quota as quota
from signal_platform.adapters import searxng_provider as sx
from signal_platform.adapters.b2b_discovery import Feed
from signal_platform.api import schemas
from signal_platform.connectors import b2c_public_intent as b2c
from signal_platform.connectors.b2c_public_intent import engines, extra_search, news, reddit, youtube
from signal_platform.runtime import waves

PUBLIC = lambda h, p, *a: [(2, 1, 6, "", ("93.184.216.34", p))]
K1, K2, K3 = "test-key-" + "a" * 12, "test-key-" + "b" * 12, "test-key-" + "c" * 12

def _http(monkeypatch, fn):
    monkeypatch.setattr(http, "POLITE_SEC", 0)
    monkeypatch.setattr(http, "RESOLVER", PUBLIC)
    monkeypatch.setattr(http, "request_status", fn)
    monkeypatch.setattr(http, "post_status", lambda s, url, **kw: fn(s, "POST", url, **kw))

def _clean_env(monkeypatch):
    for k in ("SERPER", "BRAVE", "TAVILY", "YOUTUBE"):
        monkeypatch.delenv(f"{k}_API_KEY", raising=False); monkeypatch.delenv(f"{k}_API_KEYS", raising=False)
    monkeypatch.delenv("SEARXNG_BASE_URL", raising=False); monkeypatch.delenv("SEARXNG_TOKEN", raising=False)
    kp.reset(); quota.reset()

# ---------- 1. real statuses ----------
def test_ddg_timeout_is_status_0_not_200(monkeypatch):
    _http(monkeypatch, lambda s, m, url, **kw: (0, ""))
    assert engines.search_status(None, "plot nagpur", "IN") == (0, [])

def test_reddit_403_and_429_are_reported_and_stop_early(monkeypatch):
    calls = []
    def fn(s, m, url, **kw):
        calls.append(url); return (403, "blocked") if len(calls) % 2 else (429, "")
    _http(monkeypatch, fn)
    code, posts = reddit.collect_status(None, PROF, 0, lambda: True)
    assert code in (403, 429) and posts == [] and len(calls) == reddit.GIVE_UP        # gives up after 2 refusals, not 12 requests
    posts_in = [{"url": "https://www.reddit.com/r/nagpur/comments/x1/plot/", "title": "t"}]
    assert reddit.comments_status(None, posts_in, lambda: True)[0] in (403, 429)

def test_news_status_is_real(monkeypatch):
    _http(monkeypatch, lambda s, m, url, **kw: (0, ""))
    assert news.collect_status(None, PROF, lambda: True) == (0, [])

def test_blocked_providers_show_their_code_in_the_waterfall(monkeypatch):
    _clean_env(monkeypatch)
    def fn(s, m, url, **kw):
        if "duckduckgo" in url: return 0, ""
        if "reddit.com" in url: return 403, "blocked"
        return 404, ""
    _http(monkeypatch, fn)
    feed = Feed()
    b2c.fetch({**ICP, "_providers": ["serper", "ddg", "reddit", "news_rss"]}, time.time() + 20, sink=feed)
    st = feed.stats["waterfall"]
    assert st["ddg"]["last"] == 0 and st["ddg"]["fails"] == 1                       # marked down after the first timeout
    assert st["reddit"]["last"] == 403 and st["reddit"]["fails"] == 1               # regression: was recorded as 200 with 0 posts
    assert st["news_rss"]["last"] == 404

# ---------- 2. B2B pending queue ----------
def test_b2b_sites_cut_off_by_the_deadline_are_not_seen_and_are_carried(monkeypatch):
    budget = {"n": 4}
    lock = threading.Lock()
    def contacts(s, root, max_pages=4):
        return {"email": "", "phone": "", "website": root, "title": "", "name": "", "text": "", "body": "", "pages": 1}
    def ok():
        with lock:
            budget["n"] -= 1
            return budget["n"] >= 0
    monkeypatch.setattr(web, "contacts", contacts)
    cands = [{"root": f"https://shop{i}.example.in", "city": "Pune", "seg": "", "snippet": ""} for i in range(40)]
    seen, left = set(), []
    bd._judge(ICP, "IN", cands, None, ok, seen, 100, 2, Feed(), left)
    assert seen and len(seen) < 40                                                  # only sites really read are seen
    assert len(seen) + len(left) == 40 and not ({web.domain(c["root"]) for c in left} & seen)

def test_b2b_pending_is_read_first_next_burst_and_kept_in_the_checkpoint(monkeypatch):
    read = []
    monkeypatch.setattr(web, "contacts", lambda s, root, max_pages=4: read.append(root) or {"email": "", "phone": "", "website": root, "title": "",
                                                                                         "name": "", "text": "", "body": "", "pages": 1})
    monkeypatch.setattr(bd.serper, "candidates", lambda *a, **k: [])
    monkeypatch.setattr(bd, "_engines", lambda *a, **k: [])
    monkeypatch.setattr(bd.news, "candidates", lambda *a, **k: [])
    monkeypatch.setattr(bd, "_osm", lambda *a, **k: [])
    carry = [{"root": "https://left1.example.in", "city": "Pune", "link": "https://left1.example.in"}]
    feed = Feed()
    bd.fetch({**ICP, "_pending": carry}, 10 ** 12, s=http.session(), sink=feed)
    assert read == ["https://left1.example.in"] and feed.stats["pending"] == []
    cp = waves.fresh(4)
    waves.set_pending(cp, "b2b_business_discovery", carry * 2 + [{"root": ""}, "bad"])
    assert waves.pending_for(cp, "b2b_business_discovery") == carry * 2
    assert set(cp["cursor_state"]["pending"]["b2b_business_discovery"][0]) == {"root", "city", "link"}

# ---------- 3. key pools ----------
def test_pool_round_robin_and_cooldown(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("TAVILY_API_KEYS", f"{K1}, {K2},{K1}")
    monkeypatch.setenv("TAVILY_API_KEY", K3)
    p = kp.pool("tavily")
    assert p.keys() == [K1, K2, K3] and [p.get() for _ in range(4)] == [K1, K2, K3, K1]
    assert p.report(K2, 429) and not p.report(K3, 200) and not p.report(K3, 500)
    assert K2 not in {p.get() for _ in range(6)}
    assert p.stats() == {"keys": 3, "cooling": 1} and K1 not in json.dumps(kp.stats())
    assert not p.report(K1, 403, '{"reason": "commentsDisabled"}')                  # one video's comments off is not a spent key

def test_pool_call_moves_to_the_next_key_on_402(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("SERPER_API_KEYS", f"{K1},{K2}")
    used = []
    res = kp.call("serper", lambda k: used.append(k) or ((402, "Not enough credits") if k == K1 else (200, "{}")))
    assert res == (200, "{}") and used == [K1, K2]
    assert kp.call("serper", lambda k: (200, "ok")) == (200, "ok")                  # K1 rests, K2 keeps answering
    monkeypatch.delenv("SERPER_API_KEYS"); kp.reset()
    assert kp.call("serper", lambda k: (200, "x")) == (402, None)                   # no key: same as a spent key

def test_serper_global_pause_only_when_every_key_is_spent(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("SERPER_API_KEYS", f"{K1},{K2}")
    _http(monkeypatch, lambda s, m, url, **kw: (402, "Not enough credits") if K1 in json.dumps(kw.get("headers")) else (200, '{"organic": []}'))
    from signal_platform.connectors.b2c_public_intent import serper
    assert serper.search_status(None, "q", "IN", "qdr:m")[0] == 200 and not quota.exhausted()
    _http(monkeypatch, lambda s, m, url, **kw: (402, "Not enough credits"))
    kp.reset()
    assert serper.search_status(None, "q", "IN", "qdr:m")[0] == 402 and quota.exhausted()
    quota.reset()

def test_registry_accepts_the_plural_key_variable(monkeypatch):
    from signal_platform.security import source_registry as reg
    _clean_env(monkeypatch)
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False); monkeypatch.delenv("YOUTUBE_API_KEYS", raising=False)
    assert reg.missing_credentials("youtube") == ["YOUTUBE_API_KEY"]
    monkeypatch.setenv("YOUTUBE_API_KEYS", K1)
    assert reg.missing_credentials("youtube") == []

# ---------- 4. SearXNG SSRF allowlist ----------
def test_searxng_only_calls_its_configured_host(monkeypatch):
    _clean_env(monkeypatch)
    assert sx.base() == "" and sx.search_status(None, "q") == (None, []) and extra_search.searxng(None) is None
    for bad in ("ftp://x.example", "https://user:pw@x.example", "https://x.example/?a=1", "https://x.example#f", "notaurl"):
        monkeypatch.setenv("SEARXNG_BASE_URL", bad); assert sx.base() == ""
    monkeypatch.setenv("SEARXNG_BASE_URL", "http://search.example.net:8088/")
    monkeypatch.setenv("SEARXNG_TOKEN", "tok-" + "z" * 20)
    assert sx.allowed(sx.url_for("q")) and not sx.allowed("http://evil.example/search?q=1") and not sx.allowed("http://search.example.net:9999/search")
    seen = []
    def fn(s, m, url, **kw):
        seen.append((url, kw)); return 200, json.dumps({"results": [{"url": "https://www.reddit.com/r/nagpur/comments/a1/plot/", "title": "t", "content": "c"},
                                                                    {"url": "file:///etc/passwd"}, {"url": "http://10.0.0.1/x"}]})
    _http(monkeypatch, fn)
    code, posts = extra_search.searxng(None)("site:reddit.com plot nagpur")
    assert code == 200 and [p["url"] for p in posts] == ["https://www.reddit.com/r/nagpur/comments/a1/plot/"]
    url, kw = seen[0]
    assert url.startswith("http://search.example.net:8088/search?") and "format=json" in url and kw["timeout"] <= 6
    assert kw["headers"]["X-Signal-Token"].startswith("tok-")

# ---------- 5. free search tier finds Reddit threads while Serper is spent ----------
def test_serper_spent_tavily_still_finds_reddit_threads(monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.setenv("SERPER_API_KEY", K1); monkeypatch.setenv("TAVILY_API_KEY", K2)
    bodies = []
    hit = json.dumps({"results": [{"url": "https://www.reddit.com/r/nagpur/comments/t1/plot_near_besa/", "title": "Looking for plot near Besa Nagpur 25 lakh",
                                   "content": "2 days ago. I am planning to buy a plot near Besa, budget 25 lakh. Suggest a good layout?"}]})
    def fn(s, m, url, **kw):
        if "serper.dev" in url: return 402, "Not enough credits"
        if "tavily.com" in url: bodies.append(json.loads(kw["data"])); return 200, hit
        return 0, ""
    _http(monkeypatch, fn)
    feed = Feed()
    b2c.fetch({**ICP, "_providers": ["serper", "ddg"]}, time.time() + 20, sink=feed)
    st = feed.stats["waterfall"]
    assert st["serper"]["fails"] == 1 and st["tavily"]["posts"] >= 1 and "tavily" in feed.stats["provider"]
    assert "ddg" not in st or st["ddg"]["calls"] == 0                                # keyed tier answers first
    assert any(b.get("include_domains") == ["reddit.com"] for b in bodies) and all("site:" not in b["query"] for b in bodies)
    assert all(K2 not in json.dumps(v) for v in st.values())
    quota.reset()

def test_tavily_site_scope_split():
    assert extra_search.split_site("site:reddit.com/r/nagpur plot 25 lakh") == ("reddit.com", "nagpur plot 25 lakh")
    assert extra_search.split_site("site:quora.com plot") == ("quora.com", "plot")
    assert extra_search.split_site("plot nagpur") == (None, "plot nagpur")

# ---------- 6. targets 500 / 1000, YouTube rotation ----------
def test_big_targets_get_more_bursts_and_time():
    assert 1000 in waves.TARGETS and 500 in waves.TARGETS
    assert schemas.PlanRequest(target_lead_count=1000).target_lead_count == 1000
    assert waves.bursts(1000) >= waves.bursts(200) and waves.bursts(1000) <= 6
    assert waves.run_seconds(200, 1500) == 1500 and waves.run_seconds(500, 1500) == 3000 and waves.run_seconds(1000, 1500) == 3600

def test_youtube_queries_rotate_over_campaign_places_and_use_the_pool(monkeypatch):
    _clean_env(monkeypatch)
    a, b = youtube.search_queries(PROF, 0), youtube.search_queries(PROF, 1)
    assert len(a) == 3 and set(a).isdisjoint(b) and all("plot" in q or "nagpur" in q for q in a + b)
    assert youtube.collect(None, PROF, 0, lambda: True) == (None, [])
    monkeypatch.setenv("YOUTUBE_API_KEYS", f"{K1},{K2}")
    keys = []
    def fn(s, m, url, **kw):
        keys.append(K1 if K1 in url else K2)
        if "/search?" in url: return (403, '{"error": {"errors": [{"reason": "quotaExceeded"}]}}') if K1 in url else (200, json.dumps(
            {"items": [{"id": {"videoId": "vidBBB22222"}, "snippet": {"title": "Nagpur metro plots", "channelId": "UCx"}}]}))
        return 200, json.dumps({"items": []})
    _http(monkeypatch, fn)
    code, posts = youtube.collect(None, PROF, 0, lambda: True)
    assert code == 200 and {K1, K2} <= set(keys) and kp.pool("youtube").stats()["cooling"] == 1        # K1 over quota rests, K2 answers
