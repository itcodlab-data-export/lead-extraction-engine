"""YouTube comment REPLIES through the official YouTube Data API v3 (no scraping, no login). Buyers often ask inside a reply thread ("mujhe bhi
chahiye", "rate?" under another viewer's question). commentThreads.list with part=snippet,replies already carries up to 5 replies per thread
(no extra quota); a thread with more replies is read with comments.list?parentId= (1 unit per page of 100), at most MORE_THREADS threads per
comment page and REPLY_PAGES pages each. Every reply keeps its own permalink (watch?v=VIDEO&lc=REPLY_ID); a reply by the video's own channel is
flagged as the uploader's. The parent comment's text is added to the context so a short reply inherits its thread's topic."""
from signal_platform.connectors.b2c_public_intent import dates, outreach as ou, platforms

MORE_THREADS, REPLY_PAGES, INLINE = 3, 2, 5

def _post(c, video, ctx):
    sn, cid = (c or {}).get("snippet") or {}, (c or {}).get("id")
    if not cid or not isinstance(cid, str): return None
    author = (sn.get("authorChannelId") or {}).get("value") or ""
    return {"url": platforms.comment_permalink(video["id"], cid), "kind": "comment", "parent_context": ctx[:300], "title": video["title"],
            "snippet": ou.clean(sn.get("textOriginal") or sn.get("textDisplay"))[:600], "date": dates.parse(sn.get("publishedAt")), "cap_days": None,
            "handle": ou.clean(sn.get("authorDisplayName"))[:80] or None, "uploader": bool(author) and author == video.get("channel"),
            "pinned": False, "via": "youtube_replies", "reply": True}

def _thread_ctx(it, video, base):
    top = ((((it or {}).get("snippet") or {}).get("topLevelComment") or {}).get("snippet") or {})
    parent = ou.clean(top.get("textOriginal") or top.get("textDisplay"))[:120]
    return f"{base} | {parent}" if parent else base

def replies(data, video, base_ctx):
    """commentThreads.list JSON (part=snippet,replies) -> reply posts carried inline (no extra request)."""
    out = []
    for it in (data or {}).get("items") or []:
        ctx = _thread_ctx(it, video, base_ctx)
        for c in (((it or {}).get("replies") or {}).get("comments") or [])[:INLINE]:
            p = _post(c, video, ctx)
            if p: out.append(p)
    return out

def needs_more(data):
    """[(thread id, item)] whose totalReplyCount is larger than the replies carried inline, most replies first."""
    out = []
    for it in (data or {}).get("items") or []:
        n = int((((it or {}).get("snippet") or {}).get("totalReplyCount")) or 0)
        inline = len((((it or {}).get("replies") or {}).get("comments")) or [])
        if n > inline and isinstance((it or {}).get("id"), str): out.append((n, it["id"], it))
    return [(tid, it) for _, tid, it in sorted(out, key=lambda x: -x[0])]

def more(s, get, data, video, ok, base_ctx="", threads=MORE_THREADS, pages=REPLY_PAGES):
    """Reply posts beyond the inline ones for the busiest threads of one commentThreads page. `get(s, path, **params) -> (status, json)` is the
    YouTube client's own key-pool call (keys never seen here). Stops on any non-200 answer."""
    out, seen = [], {p["url"] for p in replies(data, video, base_ctx)}
    for tid, it in needs_more(data)[:threads]:
        ctx, tok = _thread_ctx(it, video, base_ctx or video.get("title", "")), None
        for _ in range(pages):
            if not ok(): return out
            code, d = get(s, "comments", part="snippet", parentId=tid, maxResults=100, textFormat="plainText", **({"pageToken": tok} if tok else {}))
            if code != 200: return out
            for c in (d or {}).get("items") or []:
                p = _post(c, video, ctx)
                if p and p["url"] not in seen: seen.add(p["url"]); out.append(p)
            tok = (d or {}).get("nextPageToken")
            if not tok: break
    return out
