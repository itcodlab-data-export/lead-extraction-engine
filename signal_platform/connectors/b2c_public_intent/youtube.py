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
from signal_platform.connectors.b2c_buyer import yt_threads
from signal_platform.connectors.b2c_public_intent import dates, outreach as ou, platforms, profile, score as sc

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
    """commentThreads.list JSON -> comment posts: top-level comments, then the replies carried inline (b2c_buyer.yt_threads, &lc= per reply)."""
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
    return out + yt_threads.replies(data, video, _ctx(video))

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
    pool = [f"{city} {a} {b}" for a in assets[:2] for b in _amounts(prof)]
    pool += [f"{c} {city} {a}" for a in assets[:2] for c in corr]   # F17: every locality with both main assets (was assets[0] only, so a Besa
    # FLAT tour was never searched); the second asset's pass comes after the first, so the old order is kept
    pool += [f"{city} {t}" for t in prof.get("tours") or ()] + [f"{city} {assets[0]}"]
    pool += [f"{city} {d}" for d in dict.fromkeys(list(prof.get("dev") or ()) + list(DEV))]
    pool = [" ".join(dict.fromkeys(q.split())) for q in dict.fromkeys(pool) if q.strip()]
    out = [pool[(rnd * n + i) % len(pool)] for i in range(min(n, len(pool)))]
    more = [f"{c} {assets[0]} {(_amounts(prof) or [''])[0]}".strip() for c in profile.query_places(prof, rnd)[1:]]
    return (out[:n - 1] + more)[:n] if more and n > 1 else out     # a state-wide brief: one search per burst for a rotated state city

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

ORDERS = ("relevance", "viewCount", "date")    # viewCount finds the busy containers, where most buyer questions are asked
BUSY = 50                                      # a container with this many comments or more is mined deeper
VIDEOS = 15                                    # results per search: a search costs 100 units whatever maxResults is, so deeper ranks are free containers
WINDOW_DAYS = 1095                             # F17: container videos up to 3 years old (was 1); each comment keeps its own freshness gate
PAGES, BUSY_EXTRA = 3, 5                       # F17: comment pages per container (1 unit each, was 2) and extra pages for a busy one (was 3)

def discover_containers(s, prof, rnd, ok, videos=VIDEOS, searches=3):
    """Auto-container discovery: (status, [video]) for the campaign's own place + property videos (container_ok), each with its `comments`
    count, most comments first; zero-comment videos are dropped. Searches rotate relevance / viewCount / date over the buyer-first queries;
    videos.list (1 unit per 50 ids) gives the counts. When it fails every container is kept with an unknown count."""
    after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    vids, code = {}, None
    for i, q in enumerate(search_queries(prof, rnd, searches)):
        if not ok(): break
        code, data = _get(s, "search", part="snippet", type="video", order=ORDERS[i % len(ORDERS)], maxResults=videos, q=q,
                          publishedAfter=after, **({"regionCode": prof["country"]} if prof["country"] else {}))
        if code != 200: break
        for v in parse_videos(data):
            if container_ok(prof, v): vids.setdefault(v["id"], v)
    if not vids: return code, []
    counts = _stats(s, vids)
    found = [{**v, "comments": counts.get(v["id"])} for v in vids.values() if counts.get(v["id"], 1) > 0]
    return 200, sorted(found, key=lambda v: -(v["comments"] if v["comments"] is not None else 1))

def collect(s, prof, rnd, ok, videos=VIDEOS, pages=PAGES, searches=3):
    """(status, posts): viewer comments (&lc= permalinks) from the discovered containers, busiest first; a busy container (BUSY+ comments)
    gets BUSY_EXTRA extra comment pages. Status 0 / 403 / 429 lets the waterfall move on."""
    if not key(): return None, []
    code, vids = discover_containers(s, prof, rnd, ok, videos, searches)
    if not vids: return code, []
    out = []
    for v in vids[:videos * searches]:
        tok = None
        for _ in range(pages + (BUSY_EXTRA if (v.get("comments") or 0) >= BUSY else 0)):
            if not ok(): break
            c, d = _get(s, "commentThreads", part="snippet,replies", videoId=v["id"], maxResults=100, order="time", textFormat="plainText", **({"pageToken": tok} if tok else {}))
            if c != 200: break
            out += parse_comments(d, v) + yt_threads.more(s, _get, d, v, ok, _ctx(v)); tok = d.get("nextPageToken")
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
        c, d = _get(s, "commentThreads", part="snippet,replies", videoId=vid, maxResults=100, order="time", textFormat="plainText", **({"pageToken": tok} if tok else {}))
        if c != 200: break
        out += parse_comments(d, v) + yt_threads.more(s, _get, d, v, ok, _ctx(v)); tok = d.get("nextPageToken")
        if not tok: break
    return 200, out
