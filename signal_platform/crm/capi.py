"""Reverse Meta Conversions API (SIG-08). Field-specific hashing: ONLY personal fields (em, ph, fn, ln, ct, st, zp, country,
external_id) are normalised + SHA-256 hashed. fbc, fbp, lead_id and event_id are sent unhashed, exactly as Meta requires.
event_id is unique per tenant (DB), so a stage change is queued and sent at most once; receipts are stored."""
import hashlib, json, os, re, time
from signal_platform.db import session

HASHED = ("em", "ph", "fn", "ln", "ct", "st", "zp", "country", "external_id")
UNHASHED = ("fbc", "fbp", "lead_id", "client_ip_address", "client_user_agent")
GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v21.0")

def sha(v):
    return hashlib.sha256(v.encode()).hexdigest()

def normalise(field, value):
    v = str(value).strip().lower()
    if field == "ph": v = re.sub(r"\D", "", v)
    elif field in ("fn", "ln", "ct", "st"): v = re.sub(r"[^a-z]", "", v)
    elif field == "zp": v = re.sub(r"\s", "", v)
    return v

def user_data(fields):
    out = {}
    for k, v in fields.items():
        if v in (None, ""): continue
        if k in HASHED: out[k] = [sha(normalise(k, v))]
        elif k in UNHASHED: out[k] = v                       # never hashed
        else: raise ValueError(f"unsupported user_data field {k}")
    return out

def build_event(event_name, event_id, fields, event_time=None):
    return {"event_name": event_name, "event_time": int(event_time or time.time()), "event_id": event_id,
            "action_source": "system_generated", "user_data": user_data(fields),
            "custom_data": {"event_source": "crm", "lead_event_source": "The Signal"}}

def queue(conn, tid, contact_id, event_name, event_id, fields):
    """Returns True if queued, False if this event_id was already queued/sent (dedup)."""
    ev = build_event(event_name, event_id, fields)
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        r = c.execute("""INSERT INTO capi_events (tenant_id, contact_id, event_name, event_id, payload) VALUES (%s, %s, %s, %s, %s::jsonb)
                         ON CONFLICT (tenant_id, event_id) DO NOTHING RETURNING id""",
                      (tid, contact_id, event_name, event_id, json.dumps(ev))).fetchone()
    return r is not None

def send_pending(conn, tid, post, pixel_id=None, limit=500):
    """post(url, json) -> dict receipt. Real URL needs META_PIXEL_ID + META_CAPI_TOKEN (HITL). Returns events sent."""
    pixel = pixel_id or os.environ.get("META_PIXEL_ID")
    if not pixel: raise RuntimeError("META_PIXEL_ID not configured")
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        rows = c.execute("SELECT id, payload FROM capi_events WHERE status = 'PENDING' ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED", (limit,)).fetchall()
        if not rows: return 0
        try:
            receipt = post(f"https://graph.facebook.com/{GRAPH_VERSION}/{pixel}/events", {"data": [r["payload"] for r in rows]})
            status = "SENT"
        except Exception as e:                                       # keep for retry; receipt records the error class only
            receipt, status = {"error": type(e).__name__}, "PENDING"
        c.execute("""UPDATE capi_events SET status = %s, attempts = attempts + 1, receipt = %s::jsonb,
                     sent_at = CASE WHEN %s = 'SENT' THEN now() END WHERE id = ANY(%s)""",
                  (status, json.dumps(receipt), status, [r["id"] for r in rows]))
    return len(rows) if status == "SENT" else 0
