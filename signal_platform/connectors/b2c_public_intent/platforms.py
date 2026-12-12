"""Platform label, public handle and a stable identity URL for a public thread. Handles come ONLY from what the post itself shows publicly
(a feed author or an X profile path); when none is shown the lead stays 'Public Thread Author'. Nothing private is ever looked up."""
import hashlib
from urllib.parse import parse_qsl, urlsplit

HOSTS = (("reddit.com", "Reddit"), ("indianrealestateforum.com", "IREF"), ("quora.com", "Quora"), ("x.com", "X"), ("twitter.com", "X"),
         ("youtube.com", "YouTube"), ("youtu.be", "YouTube"), ("t.me", "Telegram"), ("mouthshut.com", "MouthShut"))
KEEP = frozenset({"v", "lc", "t", "p", "id", "tid", "threadid", "topic", "q", "showtopic", "thread"})
ANON = "Public Thread Author"

def host(url):
    return urlsplit(url).netloc.lower().split(":")[0].removeprefix("www.").removeprefix("m.").removeprefix("old.").removeprefix("np.")

def name(url):
    h = host(url)
    return next((label for d, label in HOSTS if h == d or h.endswith("." + d)), "Forum")

def handle(url):
    """X/Twitter post URLs carry the author's public handle in the path; other platforms do not, so None."""
    u = urlsplit(url); parts = [p for p in u.path.split("/") if p]
    if name(url) == "X" and len(parts) >= 3 and parts[1] == "status" and parts[0].lower() not in ("i", "home", "search"): return parts[0]
    return None

def canon(url):
    """One URL per thread: tracking params dropped, identity params (video / topic id) kept in the path so hashing cannot merge two threads."""
    u = urlsplit(url.strip())
    kept = sorted((k.lower(), v) for k, v in parse_qsl(u.query) if k.lower() in KEEP)
    tail = "/~" + hashlib.sha1("&".join(f"{k}={v}" for k, v in kept).encode()).hexdigest()[:10] if kept else ""
    return f"https://{host(url)}{u.path.rstrip('/')}{tail}"

def video_page(url):
    """True for a YouTube video / shorts / channel page itself (the uploader's own content, never a buyer). A buyer comment permalink carries `lc=`."""
    if name(url) != "YouTube": return False
    return "lc" not in {k.lower() for k, _ in parse_qsl(urlsplit(url).query)}

def comment_permalink(video_id, comment_id):
    return f"https://www.youtube.com/watch?v={video_id}&lc={comment_id}"
