"""Container ingestion: public places the campaign owner already knows buyers gather (a YouTube video, a Reddit thread, a public Telegram preview)
plus comment rows the owner pasted from such public pages. Every item goes through the SAME buyer filter (classify.judge) as discovered posts,
and is tagged discovery=CONTAINER (found posts are DIRECT). Only public pages are read, never with a login; YouTube only through the official API."""
import re
from urllib.parse import parse_qs, urlsplit
from signal_platform.connectors.b2c_public_intent import dates, guard, outreach as ou, platforms, reddit, telegram, youtube

MAX_URLS, MAX_ROWS = 20, 200
VID = re.compile(r"^[A-Za-z0-9_-]{11}$")

def kind(url):
    """'youtube' | 'reddit' | 'telegram' | None for one container URL (https, public, supported host only)."""
    u = (url or "").strip()
    if not u.startswith("https://") or not guard.listing_url(u): return None
    h = platforms.host(u)
    if h in ("youtube.com", "youtu.be") and video_id(u): return "youtube"
    if (h == "reddit.com" or h.endswith(".reddit.com")) and "/comments/" in urlsplit(u).path: return "reddit"
    if h == "t.me" and telegram.channel(u): return "telegram"
    return None

def video_id(url):
    u = urlsplit(url); h = platforms.host(url); parts = [p for p in u.path.split("/") if p]
    vid = parse_qs(u.query).get("v", [""])[0] if parts[:1] == ["watch"] else parts[1] if parts[:1] == ["shorts"] and len(parts) > 1 else parts[0] if h == "youtu.be" and parts else ""
    return vid if VID.match(vid or "") else None

def clean_urls(urls):
    out = []
    for u in urls or []:
        u = str(u).strip()
        if kind(u) and u not in out: out.append(u)
    return out[:MAX_URLS]

def clean_rows(rows):
    """Pasted rows -> [{url, text, handle, date, context}] with a public http(s) URL (where the buyer wrote it) and some text; others dropped."""
    out = []
    for r in rows or []:
        if not isinstance(r, dict): continue
        url, text = str(r.get("url") or "").strip(), ou.clean(r.get("text"))[:600]
        if not url.startswith(("https://", "http://")) or not guard.listing_url(url) or len(text) < 8: continue
        out.append({"url": url[:500], "text": text, "handle": ou.clean(r.get("handle"))[:80] or None, "date": str(r.get("date") or "")[:40] or None,
                    "context": ou.clean(r.get("context"))[:140]})
    return out[:MAX_ROWS]

def _row_post(r):
    return {"url": r["url"], "kind": "comment", "parent_context": r.get("context") or "", "title": r.get("context") or "", "snippet": r["text"],
            "date": dates.parse(r.get("date")) if r.get("date") else None, "cap_days": None, "handle": r.get("handle"), "uploader": False,
            "pinned": False, "discovery": "CONTAINER"}

def collect(s, prof, icp, ok):
    """(stats, posts): stats = {kind: {calls, posts, last}} counts only."""
    stats, posts = {}, []
    def note(k, code, n):
        st = stats.setdefault(k, {"calls": 0, "posts": 0, "last": None}); st["calls"] += 1; st["posts"] += n; st["last"] = code
    for u in clean_urls(icp.get("container_urls")):
        if not ok(): break
        k = kind(u)
        if k == "youtube":
            code, got = youtube.video_comments(s, video_id(u), ok)
        elif k == "reddit":
            code, got = reddit.comments_status(s, [{"url": u, "title": ""}], ok, limit=1)
        else:
            code, got = telegram.collect(s, u, ok)
        got = [{**p, "discovery": "CONTAINER"} for p in got]
        note(k, code, len(got)); posts += got
    rows = [_row_post(r) for r in clean_rows(icp.get("container_rows"))]
    if rows: note("pasted", 200, len(rows)); posts += rows
    return stats, posts
