"""Public Reddit threads read deeper (no login, public JSON only, same polite User-Agent and SSRF-pinned requests as the reddit client).
parse(txt): EVERY comment of a thread's `<permalink>.json`, replies included (down to MAX_DEPTH), each with its own permalink; a buyer often
asks in a reply ("same budget, which layout?"). The thread author's own replies are kept (a buyer asking a follow-up), AutoModerator / deleted /
stickied / moderator comments are dropped or flagged exactly as before. deep_search(...): extra community search pages sorted by most comments
(active discussions) in the campaign's city communities and the national ones, following Reddit's `after` cursor for PAGES pages."""
import datetime as dt, json
from urllib.parse import quote
from signal_platform.adapters import b2b_http as http
from signal_platform.connectors.b2c_public_intent import dates, guard, outreach as ou, profile, reddit

MAX_DEPTH, MAX_COMMENTS = 4, 200
PAGES, SUBS = 2, 3
DEEP = "https://www.reddit.com/r/{sub}/search.json?q={q}&restrict_sr=on&sort=comments&t=year&limit=25&raw_json=1{after}"

def _when(d):
    try:
        return dt.datetime.fromtimestamp(float(d.get("created_utc")), dates.UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return None

def _node(d, title, ctx):
    author, link = str(d.get("author") or ""), str(d.get("permalink") or "")
    if not link or author in ("", "[deleted]", "AutoModerator"): return None
    url = "https://www.reddit.com" + link
    if not guard.listing_url(url): return None
    return {"url": url, "kind": "comment", "parent_context": ctx[:300], "title": title, "snippet": ou.clean(d.get("body"))[:600], "date": _when(d),
            "cap_days": None, "handle": f"u/{author}", "uploader": False,
            "pinned": bool(d.get("stickied")) or d.get("distinguished") in ("moderator", "admin")}

def _walk(kids, title, ctx, depth, out):
    for k in kids if isinstance(kids, list) else []:
        if len(out) >= MAX_COMMENTS: return
        d = k.get("data") if isinstance(k, dict) and k.get("kind") == "t1" else None
        if not isinstance(d, dict): continue
        p = _node(d, title, ctx)
        if p: out.append(p)
        rep = d.get("replies")
        if depth < MAX_DEPTH and isinstance(rep, dict):
            parent = ou.clean(d.get("body"))[:120]
            _walk(((rep.get("data") or {}).get("children")), title, f"{title} | {parent}" if parent else title, depth + 1, out)

def parse(txt, post_title=""):
    """A thread's public JSON -> every comment post (top-level first in page order, each followed by its replies); [] if malformed."""
    try:
        data = json.loads(txt or "")
        op = data[0]["data"]["children"][0]["data"]; kids = data[1]["data"]["children"]
    except (ValueError, KeyError, TypeError, IndexError):
        return []
    title, out = ou.clean(op.get("title") or post_title)[:140], []
    _walk(kids, title, title, 1, out)
    return out

def after(txt):
    """The listing's `after` cursor, or None."""
    try:
        a = json.loads(txt or "")["data"]["after"]
    except (ValueError, KeyError, TypeError):
        return None
    return a if isinstance(a, str) and a.startswith("t3_") and a[3:].isalnum() else None

def subs(prof):
    """City communities first (the campaign's own cities, spaces removed), then the national ones; at most SUBS."""
    city = [c.replace(" ", "") for c in prof.get("cities") or ()][:2]
    return list(dict.fromkeys(city + (list(reddit.NATIONAL) if prof.get("country") == "IN" else [])))[:SUBS]

def deep_search(s, prof, rnd, ok, pages=PAGES):
    """(status, posts): the busiest matching threads, PAGES pages per community. Status 200 when any page answered, else the last refusal."""
    places = list(dict.fromkeys(profile.query_places(prof, rnd) + list(prof.get("corridors") or ()))) or [""]
    asset = (prof.get("assets") or [""])[0]
    out, last, answered, refused = [], None, False, 0
    for i, sub in enumerate(subs(prof)):
        cur, q = None, f"{asset} {places[(i + rnd) % len(places)]}".strip()
        for _ in range(pages):
            if not ok() or refused >= reddit.GIVE_UP: return (200 if answered else last), out
            url = DEEP.format(sub=quote(sub), q=quote(q), after=f"&after={cur}" if cur else "")
            last, txt = http.request_status(s, "GET", url, headers={"User-Agent": reddit.UA, "Accept": "application/json"}, timeout=6)
            refused = refused + 1 if last in reddit.BLOCKED else 0
            if last != 200: break
            answered = True; out += reddit.parse_json(txt); cur = after(txt)
            if not cur: break
    return (200 if answered else last), out
