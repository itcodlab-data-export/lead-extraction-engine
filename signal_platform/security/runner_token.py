"""Headless runner access (Slice W1). A machine on the owner's side (scripts/signal_runner.py) swaps a long random secret for a
short-lived tenant JWT at POST /v1/auth/runner; every other route still reads identity ONLY from that Bearer JWT (SIG-01).
Server env: SIGNAL_RUNNER_TOKEN (>= 32 chars), SIGNAL_RUNNER_TENANT_ID (the one tenant it maps to), SIGNAL_RUNNER_LOGIN (the user the
runner acts as inside that tenant). Anything missing or short = feature off (fails closed). The secret is compared in constant
time on SHA-256 digests (no length leak) and is never logged or returned."""
import hashlib, hmac, os, uuid

MIN_LEN = 32
TTL_MIN = 60

def config():
    """(tenant_id, login) when the runner is configured, else None."""
    tok, tid, login = (os.environ.get(k, "").strip() for k in ("SIGNAL_RUNNER_TOKEN", "SIGNAL_RUNNER_TENANT_ID", "SIGNAL_RUNNER_LOGIN"))
    if len(tok) < MIN_LEN or not login: return None
    try: return str(uuid.UUID(tid)), login
    except ValueError: return None

def matches(presented):
    want = os.environ.get("SIGNAL_RUNNER_TOKEN", "").strip()
    if len(want) < MIN_LEN or not presented: return False
    return hmac.compare_digest(hashlib.sha256(presented.encode()).digest(), hashlib.sha256(want.encode()).digest())
