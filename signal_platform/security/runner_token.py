"""Headless runner access (Slice W1). A machine on the owner's side (scripts/signal_runner.py) swaps a long random secret for a
short-lived tenant JWT at POST /v1/auth/runner; every other route still reads identity ONLY from that Bearer JWT (SIG-01).
Server env: SIGNAL_RUNNER_TOKEN (>= 32 chars), SIGNAL_RUNNER_TENANT_ID (the one tenant it maps to), SIGNAL_RUNNER_LOGIN (the user the
runner acts as inside that tenant) or SIGNAL_RUNNER_USER_ID (that user's id, as /v1/me shows it; F16d, because a login is not
readable from any route). A login, when set, wins. Anything missing, malformed or short = feature off (fails closed). The secret is compared in constant
time on SHA-256 digests (no length leak) and is never logged or returned."""
import hashlib, hmac, os, uuid

MIN_LEN = 32
TTL_MIN = 60

def config():
    """(tenant_id, (kind, value)) with kind "login" or "id" when the runner is configured, else None."""
    tok, tid, login, uid = (os.environ.get(k, "").strip() for k in
                            ("SIGNAL_RUNNER_TOKEN", "SIGNAL_RUNNER_TENANT_ID", "SIGNAL_RUNNER_LOGIN", "SIGNAL_RUNNER_USER_ID"))
    if len(tok) < MIN_LEN: return None
    try: tid = str(uuid.UUID(tid))
    except ValueError: return None
    if login: return tid, ("login", login)
    try: return tid, ("id", str(uuid.UUID(uid)))
    except ValueError: return None

def matches(presented):
    want = os.environ.get("SIGNAL_RUNNER_TOKEN", "").strip()
    if len(want) < MIN_LEN or not presented: return False
    return hmac.compare_digest(hashlib.sha256(presented.encode()).digest(), hashlib.sha256(want.encode()).digest())
