"""Extra free buyer sources for one burst of the b2c_public_intent connector (the narrow interface it calls). collect(...) ->
{provider: (status, posts)} for: reddit_deep (busiest community threads, deeper pages) and forum_threads (every reply of the forum / Q&A threads
this burst's search found). YouTube replies ride inside the YouTube client itself (yt_threads). Every post then goes through the connector's own
buyer judge; nothing here decides what is kept. Status None = the source did not run (not allowed by the wave plan, or nothing to read)."""
from signal_platform.adapters import b2b_http as http
from signal_platform.connectors.b2c_buyer import forum_threads, reddit_tree

UA = "SignalPublicIntent/1.0 (public posts only; read-only)"

def forums(s, posts, ok, limit=forum_threads.THREADS):
    """(status, reply posts) from the forum / Q&A threads among `posts`; status 200 when any thread answered, else the last code."""
    out, last, answered = [], None, False
    for url in forum_threads.targets(posts, limit):
        if not ok(): break
        last, txt = http.request_status(s, "GET", forum_threads.fetch_url(url), headers={"User-Agent": UA}, timeout=8)
        if last == 200: answered = True; out += forum_threads.parse(url, txt)
    return (200 if answered else last), out

def collect(s, prof, rnd, posts, ok, use=lambda p: True):
    """{provider: (status, posts)} for this burst. `use(name)` is the wave plan's provider check ('reddit' for Reddit, 'ddg' / 'serper' for the
    search-fed forum threads)."""
    out = {}
    if ok() and use("reddit"): out["reddit_deep"] = reddit_tree.deep_search(s, prof, rnd, ok)
    if ok() and (use("ddg") or use("serper")): out["forum_threads"] = forums(s, posts, ok)
    return out
