"""Shared paid-search state for the UI badge (/campaigns, /settings), kept in Upstash Redis by the worker after each connector run and read by
GET /v1/overview. One tiny key, expires after 24h (idle = zero writes). Redis down / absent => 'UNKNOWN'; never breaks a run or a page."""
KEY = "sig:search:serper"
TTL = 24 * 3600
STATES = ("OK", "QUOTA_EXHAUSTED", "NO_KEY")

def mark(redis, state):
    if redis is None or state not in STATES: return
    try: redis.set(KEY, state, ex=TTL)
    except Exception: pass

def read(redis):
    try: v = redis.get(KEY) if redis is not None else None
    except Exception: return "UNKNOWN"
    v = v.decode() if isinstance(v, bytes) else v
    return v if v in STATES else "UNKNOWN"
