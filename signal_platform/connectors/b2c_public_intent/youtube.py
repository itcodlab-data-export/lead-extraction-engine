"""Buyer comments on public YouTube videos, through the OFFICIAL YouTube Data API v3 only (no page scraping, no login). Used only when
YOUTUBE_API_KEY exists in the environment; the key is never logged. A video is the uploader's content, so a video URL is NEVER a lead: only a
comment permalink (watch?v=VIDEO&lc=COMMENT) is returned, each tagged with its video's title as parent context. Comments by the video's own
channel are flagged as uploader comments (rejected by classify). Quota: search.list costs 100 units and commentThreads.list 1 unit, so a burst
makes at most `searches` search calls (default 2 = 200 units) + up to videos x pages comment pages. Keys come from the key pool (YOUTUBE_API_KEYS
comma list + YOUTUBE_API_KEY): a key over its daily quota rests and the next key answers. Search queries rotate per burst over the campaign's own
places (city + corridors from the ICP) and generic local-development phrases (metro, expressway, ring road, rates, new projects), where buyers ask
questions in the comments; no city or channel list is hard-coded."""
import datetime as dt, json
from urllib.parse import urlencode
from signal_platform.adapters import b2b_http as http, provider_pool as kp
from signal_platform.connectors.b2c_public_intent import dates, outreach as ou, platforms, score as sc

API = "https://www.googleapis.com/youtube/v3/"

DEV = ("metro", "expressway", "ring road", "new projects", "plot rates", "property rates", "development", "review")

def key():
    return kp.pool("youtube").get()

def _get(s, path, **params):
    code, txt = kp.call("youtube", lambda k: http.request_status(s, "GET", API + path + "?" + urlencode({**params, "key": k}), timeout=8))
    try:
        return code, (json.loads(txt) if code == 200 and txt else {})
    except ValueError:
        return code, {}

def parse_videos(data):
    """search.list JSON -> [{id, title, channel, desc}] (videos only)."""
    out = []
    for it in (data or {}).get("items") or []:
        vid = ((it or {}).get("id") or {}).get("videoId")
        sn = (it or {}).get("snippet") or {}
        if vid and isinstance(vid, str) and vid.replace("-", "").replace("_", "").isalnum():
            out.append({"id": vid, "title": ou.clean(sn.get("title"))[:140], "channel": sn.get("channelId") or "",
                        "desc": ou.clean(sn.get("description"))[:300]})
    return out

def _ctx(v):
    """Parent-container context a viewer comment inherits: the video's title plus the start of its description."""
    return f"{v['title']} | {v['desc']}"[:300] if v.get("desc") else v["title"]

def parse_comments(data, video):
    """commentThreads.list JSON -> comment posts. Only top-level comments; replies are skipped (their parent is another comment)."""
    out = []
    for it in (data or {}).get("items") or []:
        top = (((it or {}).get("snippet") or {}).get("topLevelComment") or {})
        sn, cid = top.get("snippet") or {}, top.get("id")
        if not cid or not isinstance(cid, str): continue
        author = (sn.get("authorChannelId") or {}).get("value") or ""
        out.append({"url": platforms.comment_permalink(video["id"], cid), "kind": "comment", "parent_context": _ctx(video), "title": video["title"],
                    "snippet": ou.clean(sn.get("textOriginal") or sn.get("textDisplay"))[:600], "date": dates.parse(sn.get("publishedAt")),
                    "cap_days": None, "handle": ou.clean(sn.get("authorDisplayName"))[:80] or None,
                    "uploader": bool(author) and author == video["channel"], "pinned": False, "via": "youtube"})
    return out

def _amounts(prof):
    """Budget words for search: the campaign's own amount and the round 5-lakh steps around it (24 -> 24, 20, 25)."""
    if not prof.get("budget"): return []
    c = prof["budget"][2]
    return list(dict.fromkeys(f"{x:g} lakh" for x in (c, 5 * int(c // 5), 5 * int(c // 5) + 5) if x > 0))

def search_queries(prof, rnd, n=3):
    """`n` searches for this burst. Buyer-heavy property / tour videos first (city + asset + budget, corridor + city + asset, the pack's tour
    phrases), local-development videos (metro, ring road) last: their comments are about traffic and news, rarely about buying."""
    city, assets = (prof["cities"] or [""])[0], prof["assets"] or [""]
    corr = list(prof.get("corridors") or ())
    pool = [f"{city} {a} {b}" for a in assets[:2] for b in _amounts(prof)] + [f"{c} {city} {assets[0]}" for c in corr]
    pool += [f"{city} {t}" for t in prof.get("tours") or ()] + [f"{city} {assets[0]}"]
    pool += [f"{city} {d}" for d in dict.fromkeys(list(prof.get("dev") or ()) + list(DEV))]
    pool = [" ".join(dict.fromkeys(q.split())) for q in dict.fromkeys(pool) if q.strip()]
    return [pool[(rnd * n + i) % len(pool)] for i in range(min(n, len(pool)))]

def container_ok(prof, v):
    """A video is a buyer container only when its title / description names the campaign's place AND its asset; otherwise its comments
    cannot inherit geo + topic and are not worth the quota."""
    t = f"{v.get('title', '')} {v.get('desc', '')}".lower()
    place = sc.words(t, prof["cities"]) or sc.words(t, prof["corridors"])
    return bool(place and sc.words(t, prof["core"]))

def _stats(s, vids):
    """videos.list (1 unit per 50 ids): {id: commentCount}; {} when the call fails (then every video is tried)."""
    code, data = _get(s, "videos", part="statistics", id=",".join(list(vids)[:50]))
    if code != 200: return {}
    return {it.get("id"): int(((it or {}).get("statistics") or {}).get("commentCount") or 0) for it in (data or {}).get("items") or []}

def collect(s, prof, rnd, ok, videos=8, pages=2, searches=3):
    """(status, posts): viewer comments from the campaign's own property videos. Status 0 / 403 / 429 lets the waterfall move on."""
    if not key(): return None, []
    after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    vids, code = {}, None
    for i, q in enumerate(search_queries(prof, rnd, searches)):
        if not ok(): break
        code, data = _get(s, "search", part="snippet", type="video", order="relevance" if i % 2 == 0 else "date", maxResults=videos, q=q,
                          publishedAfter=after, **({"regionCode": prof["country"]} if prof["country"] else {}))
        if code != 200: break
        for v in parse_videos(data):
            if container_ok(prof, v): vids.setdefault(v["id"], v)
    if not vids: return code, []
    counts = _stats(s, vids)
    out = []
    for v in [v for v in vids.values() if counts.get(v["id"], 1) > 0][:videos * searches]:
        tok = None
        for _ in range(pages):
            if not ok(): break
            c, d = _get(s, "commentThreads", part="snippet", videoId=v["id"], maxResults=50, order="time", textFormat="plainText", **({"pageToken": tok} if tok else {}))
            if c != 200: break
            out += parse_comments(d, v); tok = d.get("nextPageToken")
            if not tok: break
    return 200, out

def video_comments(s, vid, ok, pages=4):
    """(status, posts) for ONE public video the campaign owner named (container ingestion): its title as parent context, then up to `pages`
    comment pages. (None, []) without a key or a valid id."""
    if not key() or not vid: return None, []
    code, data = _get(s, "videos", part="snippet", id=vid)
    items = (data or {}).get("items") or []
    if code != 200 or not items: return code or 0, []
    sn = (items[0] or {}).get("snippet") or {}
    v = {"id": vid, "title": ou.clean(sn.get("title"))[:140], "channel": sn.get("channelId") or "", "desc": ou.clean(sn.get("description"))[:300]}
    out, tok = [], None
    for _ in range(pages):
        if not ok(): break
        c, d = _get(s, "commentThreads", part="snippet", videoId=vid, maxResults=100, order="time", textFormat="plainText", **({"pageToken": tok} if tok else {}))
        if c != 200: break
        out += parse_comments(d, v); tok = d.get("nextPageToken")
        if not tok: break
    return 200, out
