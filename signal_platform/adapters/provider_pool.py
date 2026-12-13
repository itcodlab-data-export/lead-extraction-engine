"""Free-tier API key pools for search / data providers (Rs 0 core rule: several free keys, never a paid plan). Each provider reads a
comma-separated list (e.g. TAVILY_API_KEYS=k1,k2,k3) plus the older single-key variable (TAVILY_API_KEY), deduplicated, from the environment only.
Keys are handed out round-robin; a key that answers with a quota / auth / rate error (401, 402, 403, 429, Tavily 432 / 433, or 400 "credits") cools down on its own
while the other keys keep working. Keys are NEVER logged or returned in stats: stats carry counts only (keys, cooling). Thread-safe."""
import os, threading, time

ENV = {"serper": ("SERPER_API_KEYS", "SERPER_API_KEY"), "brave": ("BRAVE_API_KEYS", "BRAVE_API_KEY"),
       "tavily": ("TAVILY_API_KEYS", "TAVILY_API_KEY"), "youtube": ("YOUTUBE_API_KEYS", "YOUTUBE_API_KEY")}
COOLDOWN = {401: 6 * 3600, 402: 6 * 3600, 403: 1800, 429: 120, 432: 6 * 3600, 433: 6 * 3600}   # seconds a key rests; 432 / 433 = Tavily plan limit
MAX_KEYS = 20

NOT_QUOTA = ("commentsDisabled", "forbiddenByOwner")                   # a 403 about one item (YouTube comments off), not about the key

def cooldown_for(code, text=""):
    if code == 400 and "credit" in (text or "").lower(): return COOLDOWN[402]
    if code == 403 and any(w in (text or "") for w in NOT_QUOTA): return 0
    return COOLDOWN.get(code, 0)

class Pool:
    def __init__(self, name):
        self.name, self._i, self._until, self._lock = name, 0, {}, threading.Lock()

    def keys(self):
        many, one = ENV[self.name]
        raw = os.environ.get(many, "") + "," + os.environ.get(one, "")
        return list(dict.fromkeys(k.strip() for k in raw.split(",") if k.strip()))[:MAX_KEYS]

    def get(self):
        """Next key that is not cooling down, round-robin; "" when none is configured or every key rests."""
        ks, now = self.keys(), time.time()
        with self._lock:
            for _ in range(len(ks)):
                k = ks[self._i % len(ks)]; self._i += 1
                if self._until.get(k, 0) <= now: return k
        return ""

    def report(self, key, code, text=""):
        """Record one answer for `key`. Returns True when that key now cools down (the caller should try the next key)."""
        cool = cooldown_for(code, text)
        if not key or not cool: return False
        with self._lock: self._until[key] = time.time() + cool
        return True

    def configured(self): return bool(self.keys())
    def available(self):
        now = time.time()
        return any(self._until.get(k, 0) <= now for k in self.keys())

    def stats(self):
        now, ks = time.time(), self.keys()
        return {"keys": len(ks), "cooling": sum(self._until.get(k, 0) > now for k in ks)}

_POOLS, _LOCK = {}, threading.Lock()

def pool(name):
    with _LOCK:
        if name not in _POOLS: _POOLS[name] = Pool(name)
        return _POOLS[name]

def call(name, fn, tries=None):
    """Run fn(key) -> (status, text_or_data, extra...) with the next live key, moving to the next key on a quota answer.
    Returns fn's result, or (402, None) when no key is configured / every key rests."""
    p, last = pool(name), None
    for _ in range(tries or max(1, len(p.keys()))):
        k = p.get()
        if not k: break
        last = fn(k)
        if not p.report(k, last[0], last[1] if isinstance(last[1], str) else ""): return last
    return last or (402, None)

def stats():
    return {n: pool(n).stats() for n in ENV}

def reset():
    with _LOCK: _POOLS.clear()
