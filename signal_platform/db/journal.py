"""Zero-PII event journal + transactional outbox (SIG-25, SIG-12). App-level blocker before the DB CHECK."""
import json, re

PII_KEYS = frozenset({"email", "phone", "full_name", "first_name", "last_name", "name", "address", "mobile", "whatsapp",
                      "email_norm", "phone_e164", "profile_url"})
_EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}", re.I)
_PHONE = re.compile(r"\+[1-9][0-9]{9,14}")

class PIIBlocked(ValueError):
    """Metadata contained a PII key or PII-looking value."""

def check_metadata(meta):
    if not isinstance(meta, dict): raise PIIBlocked("metadata must be an object")
    bad = [k for k in meta if str(k).lower() in PII_KEYS]
    if bad: raise PIIBlocked(f"PII keys not allowed: {sorted(bad)}")
    text = json.dumps(meta, default=str)
    if _EMAIL.search(text) or _PHONE.search(text): raise PIIBlocked("PII-looking value in metadata")
    if len(text.encode()) > 2048: raise PIIBlocked("metadata over 2048 bytes")
    return text

def emit_event(c, tenant_id, event_type, meta=None, campaign_id=None):
    """Append one zero-PII event (inside the caller's tenant transaction). Returns the event id."""
    text = check_metadata(meta or {})
    return c.execute("""INSERT INTO campaign_events (tenant_id, campaign_id, event_type, metadata_json)
                        VALUES (%s, %s, %s, %s::jsonb) RETURNING id""", (tenant_id, campaign_id, event_type, text)).fetchone()["id"]

def enqueue(c, tenant_id, topic, payload):
    """Transactional outbox row (same transaction as the business write). Published later by runtime/outbox.py."""
    return c.execute("INSERT INTO event_outbox (tenant_id, topic, payload) VALUES (%s, %s, %s::jsonb) RETURNING id",
                     (tenant_id, topic, json.dumps(payload, default=str))).fetchone()["id"]

def events_after(c, tenant_id, campaign_id, last_id, limit=200):
    """Postgres fallback/replay for SSE: events with id > last_id for one campaign."""
    return c.execute("""SELECT id, event_type, metadata_json, created_at FROM campaign_events
                        WHERE tenant_id = %s AND campaign_id = %s AND id > %s ORDER BY id LIMIT %s""",
                     (tenant_id, campaign_id, last_id, limit)).fetchall()
