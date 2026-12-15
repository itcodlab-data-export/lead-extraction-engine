"""Public buyer Q&A / forum threads (no login, public pages only, SSRF-pinned polite requests). A forum thread found by search is read once and
every REPLY becomes its own comment post with its own permalink, so a buyer who asks under someone else's question is found too. Formats:
Discourse (`/t/<slug>/<id>.json`, permalink `/t/<slug>/<id>/<n>`), schema.org JSON-LD QAPage / DiscussionForumPosting (answers / comments that
carry their own url) and XenForo pages (`article.message`, permalink `/posts/<id>/`). The thread's opening post is left to the connector's own
judge (it already read it as a search result). Unknown pages give no posts."""
import json, re
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from signal_platform.connectors.b2c_public_intent import dates, guard, outreach as ou, platforms

THREADS, MAX_POSTS = 4, 60
FORUMS = ("Forum", "IREF", "Quora", "MouthShut")
DISCOURSE = re.compile(r"^/t/([^/]+)/(\d+)")

def _post(url, title, text, author, when):
    text = ou.clean(text)
    if len(text) < 4 or not guard.listing_url(url): return None
    return {"url": url, "kind": "comment", "parent_context": title[:300], "title": title[:140], "snippet": text[:600], "date": dates.parse(when),
            "cap_days": None, "handle": ou.clean(author)[:80] or None, "uploader": False, "pinned": False, "via": "forum_threads"}

def discourse(url, txt):
    """Discourse topic JSON -> reply posts (post 2 onwards)."""
    try:
        d = json.loads(txt or ""); posts = d["post_stream"]["posts"]
    except (ValueError, KeyError, TypeError):
        return []
    m = DISCOURSE.match(urlsplit(url).path)
    if not m or not isinstance(posts, list): return []
    base, title = f"https://{urlsplit(url).netloc}/t/{m.group(1)}/{m.group(2)}", ou.clean(d.get("title"))
    out = [_post(f"{base}/{p.get('post_number')}", title, p.get("cooked"), p.get("username"), p.get("created_at"))
           for p in posts if isinstance(p, dict) and int(p.get("post_number") or 0) > 1]
    return [p for p in out if p]

def _name(a):
    a = a[0] if isinstance(a, list) and a else a
    return (a or {}).get("name") if isinstance(a, dict) else (a if isinstance(a, str) else None)

def _items(node):
    """(title, [reply dicts]) from one JSON-LD QAPage / Question / DiscussionForumPosting node."""
    t = node.get("@type")
    t = t if isinstance(t, list) else [t]
    if "QAPage" in t: return _items(node.get("mainEntity") or {}) if isinstance(node.get("mainEntity"), dict) else ("", [])
    if not ({"Question", "DiscussionForumPosting", "SocialMediaPosting"} & set(t)): return "", []
    kids = []
    for k in ("acceptedAnswer", "suggestedAnswer", "comment"):
        v = node.get(k)
        kids += v if isinstance(v, list) else [v] if isinstance(v, dict) else []
    return ou.clean(node.get("name") or node.get("headline") or ""), [k for k in kids if isinstance(k, dict)]

def jsonld(url, html):
    """Replies with their own url from the page's JSON-LD (QAPage / DiscussionForumPosting)."""
    out, host = [], platforms.host(url)
    for tag in BeautifulSoup(html or "", "html.parser").find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, TypeError):
            continue
        for node in (data if isinstance(data, list) else data.get("@graph") or [data] if isinstance(data, dict) else []):
            title, kids = _items(node) if isinstance(node, dict) else ("", [])
            for k in kids:
                u = str(k.get("url") or "")
                if u.startswith("https://") and platforms.host(u) == host and u != url:
                    out.append(_post(u, title, k.get("text"), _name(k.get("author")), k.get("dateCreated") or k.get("datePublished")))
    return [p for p in out if p]

def xenforo(url, html):
    """XenForo thread page -> reply posts (`article.message`, permalink /posts/<id>/), the first message (the question) skipped."""
    soup = BeautifulSoup(html or "", "html.parser")
    h1 = soup.find("h1")
    title, host, out = ou.clean(h1.get_text(" ") if h1 else ""), urlsplit(url).netloc, []
    for i, art in enumerate(soup.select("article.message[data-author]")):
        pid = re.sub(r"\D", "", str(art.get("data-content") or art.get("id") or ""))
        body, when = art.select_one(".bbWrapper"), art.find("time")
        if i == 0 or not pid or body is None: continue
        out.append(_post(f"https://{host}/posts/{pid}/", title, body.get_text(" "), art.get("data-author"), when.get("datetime") if when else None))
    return [p for p in out if p]

def parse(url, txt):
    """Any supported thread page / JSON -> reply posts (at most MAX_POSTS)."""
    if DISCOURSE.match(urlsplit(url).path) and (txt or "").lstrip().startswith("{"): return discourse(url, txt)[:MAX_POSTS]
    return (jsonld(url, txt) or xenforo(url, txt))[:MAX_POSTS]

def targets(posts, limit=THREADS):
    """Forum / Q&A thread URLs among this burst's search results (not comments, https only), at most `limit`."""
    out = []
    for p in posts or ():
        u = str(p.get("url") or "")
        if p.get("kind") != "comment" and u.startswith("https://") and platforms.name(u) in FORUMS and u not in out: out.append(u)
    return out[:limit]

def fetch_url(url):
    """The URL to request: a Discourse topic is read through its public JSON."""
    m = DISCOURSE.match(urlsplit(url).path)
    return f"https://{urlsplit(url).netloc}/t/{m.group(1)}/{m.group(2)}.json" if m else url
