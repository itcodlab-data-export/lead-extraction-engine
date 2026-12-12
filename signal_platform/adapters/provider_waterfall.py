"""Provider waterfall for paid / keyless search: try providers in order. When one answers with a quota or rate error (402, 429, or any code
search_quota treats as quota), a timeout / network failure (status 0) or a 5xx, it is marked down for the rest of this burst and the next one is
tried. A 200 with no results moves on to the next provider for that query only. Per-provider counters (calls, posts, failures, last status) feed
the UI badge and the final report; they hold counts and status codes only, never queries, URLs, keys or results. Thread-safe."""
import threading
from signal_platform.adapters import search_quota as quota

FAIL_CODES = frozenset({0, 402, 429, 500, 502, 503, 504})

def failed(code, text=""):
    return code in FAIL_CODES or quota.is_quota_error(code, text)

class Waterfall:
    """`providers`: ordered [(name, fn)] where fn(query) -> (status, posts). Providers whose fn is None (no key configured) are left out."""
    def __init__(self, providers, stats=None):
        self.providers = [(n, f) for n, f in providers if f]
        self.down, self.lock = set(), threading.Lock()
        self.stats = stats if stats is not None else {}
        for n, _ in self.providers: self.stats.setdefault(n, {"calls": 0, "posts": 0, "fails": 0, "last": None})

    def record(self, name, code, n_posts):
        """Count one answer; returns True when the provider is now down."""
        with self.lock:
            st = self.stats.setdefault(name, {"calls": 0, "posts": 0, "fails": 0, "last": None})
            st["calls"] += 1; st["last"] = code
            if failed(code):
                st["fails"] += 1; self.down.add(name); return True
            st["posts"] += n_posts; return False

    def live(self):
        return [n for n, _ in self.providers if n not in self.down]

    def search(self, q):
        """(provider name, posts) from the first live provider with results; (None, []) when none has any."""
        for n, fn in self.providers:
            if n in self.down: continue
            try:
                code, posts = fn(q)
            except Exception:
                code, posts = 0, []
            if self.record(n, code, len(posts or [])) or not posts: continue
            return n, list(posts)
        return None, []

    def used(self):
        return [n for n, st in self.stats.items() if st["posts"]]
