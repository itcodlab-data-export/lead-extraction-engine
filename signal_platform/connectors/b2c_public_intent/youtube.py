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
from signal_platform.connectors.b2c_public_intent import dates, outreach as ou, platforms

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
    """search.list JSON -> [{id, title, channel}] (videos only)."""
    out = []
    for it in (data or {}).get("items") or []:
        vid = ((it or {}).get("id") or {}).get("videoId")
        sn = (it or {}).get("snippet") or {}
        if vid and isinstance(vid, str) and vid.replace("-", "").replace("_", "").isalnum():
            out.append({"id": vid, "title": ou.clean(sn.get("title"))[:140], "channel": sn.get("channelId") or ""})
    return out

def parse_comments(data, video):
    """commentThreads.list JSON -> comment posts. Only top-level comments; replies are skipped (their parent is another comment)."""
    out = []
    for it in (data or {}).get("items") or []:
        top = (((it or {}).get("snippet") or {}).get("topLevelComment") or {})
        sn, cid = top.get("snippet") or {}, top.get("id")
        if not cid or not isinstance(cid, str): continue
        author = (sn.get("authorChannelId") or {}).get("value") or ""
        out.append({"url": platforms.comment_permalink(video["id"], cid), "kind": "comment", "parent_context": video["title"], "title": video["title"],
                    "snippet": ou.clean(sn.get("textOriginal") or sn.get("textDisplay"))[:600], "date": dates.parse(sn.get("publishedAt")),
                    "cap_days": None, "handle": ou.clean(sn.get("authorDisplayName"))[:80] or None,
                    "uploader": bool(author) and author == video["channel"], "pinned": False})
    return out

def search_queries(prof, rnd, n=2):
    """`n` searches for this burst, rotating over (asset + place) and (place + local-development phrase) pairs."""
    asset, places = (prof["assets"] or [""])[0], (prof["cities"][:1] + prof["corridors"]) or [""]
    city = (prof["cities"] or [""])[0]
    dev = list(dict.fromkeys(list(prof.get("dev") or ()) + list(DEV)))
    pool = [f"{asset} {p}".strip() for p in places] + [" ".join(dict.fromkeys(f"{city} {p} {d}".split())) for p in places for d in dev]
    return [pool[(rnd * n + i) % len(pool)] for i in range(min(n, len(pool)))]

def collect(s, prof, rnd, ok, videos=6, pages=2, searches=2):
    """(status, posts): comments from relevant recent videos for the campaign's asset + places. Status 0 / 403 / 429 lets the waterfall move on."""
    if not key(): return None, []
    after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    vids, code = {}, None
    for i, q in enumerate(search_queries(prof, rnd, searches)):
        if not ok(): break
        code, data = _get(s, "search", part="snippet", type="video", order="date" if i % 2 == 0 else "relevance", maxResults=videos, q=q,
                          publishedAfter=after, relevanceLanguage="en", **({"regionCode": prof["country"]} if prof["country"] else {}))
        if code != 200: break
        for v in parse_videos(data): vids.setdefault(v["id"], v)
    if not vids: return code, []
    out = []
    for v in list(vids.values())[:videos * searches]:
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
    v = {"id": vid, "title": ou.clean(sn.get("title"))[:140], "channel": sn.get("channelId") or ""}
    out, tok = [], None
    for _ in range(pages):
        if not ok(): break
        c, d = _get(s, "commentThreads", part="snippet", videoId=vid, maxResults=100, order="time", textFormat="plainText", **({"pageToken": tok} if tok else {}))
        if c != 200: break
        out += parse_comments(d, v); tok = d.get("nextPageToken")
        if not tok: break
    return 200, out
