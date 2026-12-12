"""Buyer comments on public YouTube videos, through the OFFICIAL YouTube Data API v3 only (no page scraping, no login). Used only when
YOUTUBE_API_KEY exists in the environment; the key is never logged. A video is the uploader's content, so a video URL is NEVER a lead: only a
comment permalink (watch?v=VIDEO&lc=COMMENT) is returned, each tagged with its video's title as parent context. Comments by the video's own
channel are flagged as uploader comments (rejected by classify). Quota: search.list costs 100 units and commentThreads.list 1 unit, so a burst
makes at most `videos` searches' worth of calls (default 1 search + up to 8 comment pages)."""
import json, os
from urllib.parse import urlencode
from signal_platform.adapters import b2b_http as http
from signal_platform.connectors.b2c_public_intent import dates, outreach as ou, platforms

API = "https://www.googleapis.com/youtube/v3/"

def key():
    return os.environ.get("YOUTUBE_API_KEY", "").strip()

def _get(s, path, **params):
    code, txt = http.request_status(s, "GET", API + path + "?" + urlencode({**params, "key": key()}), timeout=8)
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

def collect(s, prof, rnd, ok, videos=4, pages=2):
    """(status, posts): comments from the newest relevant videos for the campaign's asset + place. Status 0 / 403 / 429 lets the waterfall move on."""
    if not key(): return None, []
    asset, places = (prof["assets"] or [""])[0], (prof["cities"][:1] + prof["corridors"]) or [""]
    place = places[rnd % len(places)]
    code, data = _get(s, "search", part="snippet", type="video", order="date", maxResults=videos, q=f"{asset} {place}".strip(),
                      relevanceLanguage="en", **({"regionCode": prof["country"]} if prof["country"] else {}))
    if code != 200: return code, []
    out = []
    for v in parse_videos(data)[:videos]:
        tok = None
        for _ in range(pages):
            if not ok(): break
            c, d = _get(s, "commentThreads", part="snippet", videoId=v["id"], maxResults=50, order="time", textFormat="plainText", **({"pageToken": tok} if tok else {}))
            if c != 200: break
            out += parse_comments(d, v); tok = d.get("nextPageToken")
            if not tok: break
    return 200, out
