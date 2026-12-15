"""M43 gate: free buyer sources of the b2c_buyer engine. YouTube Data API v3 replies (inline, then comments.list pages for busy threads) each
with their own &lc= permalink and the uploader flagged; every nested Reddit reply; deeper Reddit search pages via the `after` cursor; forum /
Q&A replies (Discourse JSON, JSON-LD QAPage, XenForo) with per-reply permalinks; the connector's waterfall records the new providers and the
replies reach the buyer judge. All HTTP is mocked; every handle, id and URL is synthetic."""
import json
import time

from test_sig_m12_b2c_public_intent import ICP, NOW, PROF

from signal_platform.adapters import b2b_http as http
from signal_platform.connectors import b2c_public_intent as b2c
from signal_platform.connectors.b2c_buyer import forum_threads, miners, reddit_tree, yt_threads
from signal_platform.connectors.b2c_public_intent import classify, reddit, youtube

VID = {"id": "vidCCC33333", "title": "Residential plots near Besa Nagpur", "channel": "UCowner", "desc": ""}
OK = lambda: True
TS = "2026-12-10T10:00:00Z"

def yc(cid, text, author="UCviewer", name="Viewer"):
    return {"id": cid, "snippet": {"textOriginal": text, "authorChannelId": {"value": author}, "authorDisplayName": name, "publishedAt": TS}}

def thread(tid, text, replies=(), total=None):
    return {"id": tid, "snippet": {"topLevelComment": yc(tid, text), "totalReplyCount": len(replies) if total is None else total},
            "replies": {"comments": list(replies)} if replies else {}}

PAGE = {"items": [thread("T1", "Rate kya hai?", [yc("T1.r1", "mujhe bhi plot chahiye, budget 25 lakh"), yc("T1.r2", "25 lakh", "UCowner", "Owner")], total=7),
                  thread("T2", "Nice video")]}

def test_inline_replies_keep_their_own_permalink_and_flag_the_uploader():
    posts = youtube.parse_comments(PAGE, VID)
    urls = [p["url"] for p in posts]
    assert "https://www.youtube.com/watch?v=vidCCC33333&lc=T1.r1" in urls and len(set(urls)) == len(urls) == 4
    r1, r2 = (p for p in posts if p.get("reply"))
    assert not r1["uploader"] and r2["uploader"] and "Rate kya hai" in r1["parent_context"]
    why, lead = classify.judge(PROF, {**r1, "date": NOW}, NOW)
    assert why == "ok" and lead["source_permalink"].endswith("&lc=T1.r1")
    assert classify.judge(PROF, {**r2, "date": NOW}, NOW)[0] == "uploader"

def test_busy_threads_read_more_replies_with_comments_list_pages():
    calls = []
    def get(s, path, **p):
        calls.append((path, p.get("parentId"), p.get("pageToken")))
        if p.get("pageToken"): return 200, {"items": [yc("T1.r9", "site visit kab?")]}
        return 200, {"items": [yc("T1.r1", "dup"), yc("T1.r3", "loan milega kya?")], "nextPageToken": "NEXT"}
    got = yt_threads.more(None, get, PAGE, VID, OK, VID["title"])
    assert [p["url"].split("lc=")[1] for p in got] == ["T1.r3", "T1.r9"]                 # inline reply not repeated, page 2 followed
    assert calls == [("comments", "T1", None), ("comments", "T1", "NEXT")]               # only the thread with more replies than inline
    assert yt_threads.more(None, lambda s, path, **p: (403, {}), PAGE, VID, OK) == []

def test_youtube_collect_asks_for_replies_and_reads_more(monkeypatch):
    seen = []
    def get(s, path, **p):
        seen.append((path, p.get("part")))
        if path == "search": return 200, {"items": [{"id": {"videoId": VID["id"]}, "snippet": {"title": VID["title"], "channelId": "UCowner"}}]}
        if path == "videos": return 200, {"items": [{"id": VID["id"], "statistics": {"commentCount": "9"}}]}
        if path == "commentThreads": return 200, PAGE
        return 200, {"items": [yc("T1.r3", "loan milega kya?")]}
    monkeypatch.setattr(youtube, "_get", get)
    monkeypatch.setattr(youtube, "key", lambda: "k")
    code, posts = youtube.collect(None, PROF, 0, OK, videos=1, pages=1, searches=1)
    assert code == 200 and ("commentThreads", "snippet,replies") in seen and ("comments", "snippet") in seen
    assert any(p["url"].endswith("lc=T1.r3") for p in posts)

def rc(cid, body, author="sample_user", replies=None):
    d = {"author": author, "permalink": f"/r/nagpur/comments/abc/t/{cid}/", "body": body, "created_utc": 1765000000}
    if replies: d["replies"] = {"data": {"children": replies}}
    return {"kind": "t1", "data": d}

THREAD = json.dumps([{"data": {"children": [{"data": {"title": "Plot near Besa Nagpur?"}}]}},
                     {"data": {"children": [rc("c1", "Which layout?", replies=[rc("c2", "Same budget 25 lakh, rate kya hai?", "buyer_two",
                                                                                  replies=[rc("c3", "AutoMod", "AutoModerator")])]),
                                            {"kind": "more", "data": {}}]}}])

def test_reddit_tree_reads_nested_replies_with_permalinks():
    posts = reddit_tree.parse(THREAD)
    assert [p["url"].rstrip("/").rsplit("/", 1)[1] for p in posts] == ["c1", "c2"]
    assert posts[1]["handle"] == "u/buyer_two" and "Which layout" in posts[1]["parent_context"]
    assert reddit_tree.parse("not json") == [] and reddit_tree.after('{"data": {"after": "t3_abc12"}}') == "t3_abc12"
    assert reddit_tree.after('{"data": {"after": "javascript:x"}}') is None

def test_reddit_comments_status_uses_the_tree(monkeypatch):
    monkeypatch.setattr(http, "request_status", lambda s, m, url, **kw: (200, THREAD))
    code, got = reddit.comments_status(None, [{"url": "https://www.reddit.com/r/nagpur/comments/abc/t/", "title": "x"}], OK)
    assert code == 200 and len(got) == 2

def listing(n, after=None):
    kids = [{"data": {"permalink": f"/r/nagpur/comments/p{n}{i}/t/", "title": "Looking for plot Besa", "selftext": "budget 25 lakh",
                      "created_utc": 1765000000, "author": "sample"}} for i in range(2)]
    return json.dumps({"data": {"children": kids, "after": after}})

def test_reddit_deep_search_follows_after_and_stops_on_refusal(monkeypatch):
    urls = []
    def fake(s, m, url, **kw):
        urls.append(url)
        return (200, listing(2)) if "after=t3_" in url else (200, listing(1, "t3_next1"))
    monkeypatch.setattr(http, "request_status", fake)
    code, posts = reddit_tree.deep_search(None, PROF, 0, OK)
    assert code == 200 and "sort=comments" in urls[0] and "&after=t3_next1" in urls[1] and len(posts) == 4 * len(reddit_tree.subs(PROF))
    monkeypatch.setattr(http, "request_status", lambda s, m, url, **kw: (403, ""))
    assert reddit_tree.deep_search(None, PROF, 0, OK) == (403, [])

DISC = json.dumps({"title": "Buying a plot in Nagpur", "post_stream": {"posts": [
    {"post_number": 1, "cooked": "<p>Question</p>", "username": "op", "created_at": TS},
    {"post_number": 2, "cooked": "<p>Same here, budget 25 lakh near Besa. Rate kya hai?</p>", "username": "buyer2", "created_at": TS}]}})
QA = ('<html><script type="application/ld+json">' + json.dumps({"@type": "QAPage", "mainEntity": {"@type": "Question", "name": "Plot in Besa?",
      "suggestedAnswer": [{"@type": "Answer", "text": "I also want a plot near Besa, my budget is 25 lakh", "author": {"name": "Asker"},
                           "dateCreated": TS, "url": "https://forum.example.com/q/1#a2"},
                          {"@type": "Answer", "text": "no url, skipped"}]}}) + "</script></html>")
XF = ('<h1>Plot near Besa</h1><article class="message" data-author="op" data-content="post-10"><div class="bbWrapper">Question</div></article>'
      '<article class="message" data-author="buyer3" data-content="post-11"><time datetime="2026-12-10T10:00:00+0000"></time>'
      '<div class="bbWrapper">Interested, rate kya hai near Besa?</div></article>')

def test_forum_threads_parse_three_formats_with_per_reply_permalinks():
    d = forum_threads.parse("https://forum.example.com/t/buying-plot/42", DISC)
    assert [p["url"] for p in d] == ["https://forum.example.com/t/buying-plot/42/2"] and d[0]["handle"] == "buyer2"
    q = forum_threads.parse("https://forum.example.com/q/1", QA)
    assert [p["url"] for p in q] == ["https://forum.example.com/q/1#a2"] and q[0]["title"] == "Plot in Besa?"
    x = forum_threads.parse("https://www.indianrealestateforum.com/threads/plot.9/", XF)
    assert [p["url"] for p in x] == ["https://www.indianrealestateforum.com/posts/11/"] and x[0]["handle"] == "buyer3"
    assert forum_threads.parse("https://forum.example.com/x", "<html>nothing</html>") == []
    assert forum_threads.fetch_url("https://forum.example.com/t/buying-plot/42") == "https://forum.example.com/t/buying-plot/42.json"

def test_miners_collect_reads_forum_threads_found_by_search(monkeypatch):
    monkeypatch.setattr(http, "request_status", lambda s, m, url, **kw: (200, DISC) if url.endswith(".json") and "/t/" in url else (403, ""))
    found = [{"url": "https://forum.example.com/t/buying-plot/42", "title": "Buying a plot"}, {"url": "https://www.reddit.com/r/x/comments/y/"}]
    got = miners.collect(None, PROF, 0, found, OK)
    assert got["forum_threads"][0] == 200 and len(got["forum_threads"][1]) == 1 and got["reddit_deep"][0] == 403
    assert miners.collect(None, PROF, 0, found, OK, use=lambda p: False) == {}

def test_connector_waterfall_records_new_providers(monkeypatch):
    reply = {"url": "https://forum.example.com/t/buying-plot/42/2", "kind": "comment", "parent_context": "Plot near Besa Nagpur",
             "title": "Plot near Besa Nagpur", "snippet": "Same here, I want a plot near Besa, budget 25 lakh. Rate kya hai?", "date": NOW,
             "cap_days": None, "handle": "buyer2", "uploader": False, "pinned": False}
    monkeypatch.setattr(miners, "collect", lambda s, prof, rnd, posts, ok, use: {"forum_threads": (200, [reply]), "reddit_deep": (None, [])})
    monkeypatch.setattr(http, "request_status", lambda s, m, url, **kw: (403, ""))
    monkeypatch.setattr(http, "post_status", lambda s, url, **kw: (402, ""))
    monkeypatch.setattr(http, "get_text", lambda s, url, **kw: "")
    sigs = b2c.fetch(ICP, time.time() + 20, s=http.session(), workers=2)
    assert any(s["source_url"] == reply["url"] for s in sigs)
    out = next(s for s in sigs if s["source_url"] == reply["url"])["outreach"]
    assert out["source_permalink"] == reply["url"] and out["buyer_handle"] == "buyer2" and out["platform"] == "Forum"
