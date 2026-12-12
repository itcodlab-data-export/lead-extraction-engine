"""Paid-search (Serper) quota state for this worker process. A credit / quota / auth answer (400 "Not enough credits", 401, 402, 403, 429)
logs SERPER_QUOTA_EXHAUSTED once and pauses every Serper call for a cool-down, so a spent key costs one request per cool-down instead of one per
query; discovery then runs on the Rs 0 public feeds. A 200 answer clears the state. The key itself is never logged."""
import logging, threading, time

log = logging.getLogger("signal.search")
COOLDOWN_SEC = 1800
CODES = frozenset({401, 402, 403, 429})
_lock = threading.Lock()
_until = 0.0

def is_quota_error(code, text=""):
    return code in CODES or (code == 400 and "credit" in (text or "").lower())

def note(code, text=""):
    """Record one Serper answer. Returns True when it was a quota error."""
    global _until
    with _lock:
        if code == 200: _until = 0.0; return False
        if not is_quota_error(code, text): return False
        if time.time() >= _until: log.warning("SERPER_QUOTA_EXHAUSTED: http %s; paid search paused, using free public feeds", code)
        _until = time.time() + COOLDOWN_SEC
        return True

def exhausted():
    return time.time() < _until

def state():
    return "QUOTA_EXHAUSTED" if exhausted() else "OK"

def reset():
    """Fresh paid-search state: the global pause and every key-pool cool-down (used by tests and by an operator after a top-up)."""
    global _until
    with _lock: _until = 0.0
    from signal_platform.adapters import provider_pool as kp
    kp.reset()

def provider():
    """Which discovery path a run uses right now: 'serper' (paid key with credits) or 'direct_free_feeds' (no key / quota spent)."""
    from signal_platform.adapters import provider_pool as kp
    return "serper" if kp.pool("serper").available() and not exhausted() else "direct_free_feeds"
