"""Unified Mail + WhatsApp DNC (SIG-28). A STOP on any channel blocks EVERY channel for that person in that workspace:
a keyed-HMAC DNC row (zero PII) + OPT_OUT consent on both channels + a zero-PII event."""
import re
from signal_platform.db import session, hmac_keys, journal

STOP_WORDS = re.compile(r"^\s*(stop|unsubscribe|opt[ -]?out|cancel|end|quit|band karo|बंद)\s*[.!]*\s*$", re.I)

def is_stop(text):
    return bool(STOP_WORDS.match(text or ""))

def _ids(email=None, phone=None):
    ids = hmac_keys.identity(email, phone)
    if not ids: raise ValueError("email or E.164 phone required")
    return ids

def record_stop(conn, tid, channel, email=None, phone=None, reason="STOP"):
    ids = _ids(email, phone)
    v = dict(ids)
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        for k, val in ids:
            c.execute("""INSERT INTO dnc_entries (tenant_id, id_hmac, channel, reason) VALUES (%s, %s, 'ALL', %s)
                         ON CONFLICT (tenant_id, id_hmac) DO NOTHING""", (tid, hmac_keys.lock_hmac(k, val), f"{channel}:{reason}"[:60]))
        contacts = c.execute("""SELECT id FROM contacts WHERE NOT is_erased AND (email_norm = %s OR phone_e164 = %s)""",
                             (v.get("EMAIL"), v.get("PHONE"))).fetchall()
        for ct in contacts:
            for ch in ("EMAIL", "WHATSAPP"):
                c.execute("INSERT INTO consent_records (tenant_id, contact_id, channel, status, source) VALUES (%s, %s, %s, 'OPT_OUT', %s)",
                          (tid, ct["id"], ch, f"{channel.lower()}_stop"))
        journal.emit_event(c, tid, "outreach.stop", {"channel": channel, "contacts": len(contacts)})
        return len(contacts)

def blocked(c, tid, email=None, phone=None):
    """Inside a tenant transaction: True if any identifier of the person is on the DNC list (any channel)."""
    hs = [hmac_keys.lock_hmac(k, v) for k, v in hmac_keys.identity(email, phone)]
    return bool(hs) and c.execute("SELECT 1 FROM dnc_entries WHERE id_hmac = ANY(%s) LIMIT 1", (hs,)).fetchone() is not None
