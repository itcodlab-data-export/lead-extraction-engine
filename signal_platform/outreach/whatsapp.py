"""Official Meta WhatsApp Cloud API (SIG-28): Embedded Signup result storage, strict opt-in gate, unified DNC, and a Day-1
wa.me fallback link (user-initiated, still opt-in gated). Sending needs WHATSAPP_TOKEN + phone number id (HITL)."""
import os
from urllib.parse import quote
from signal_platform.db import session
from signal_platform.outreach import dnc

GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v21.0")

class NotAllowed(PermissionError):
    """No WhatsApp opt-in, or the person is on the DNC list."""

def complete_embedded_signup(conn, tid, code, exchange):
    """exchange(code) -> {phone_number_id, waba_id} via Meta OAuth (HITL credentials). Stores the account (no token stored here)."""
    acc = exchange(code)
    with session.tenant_tx(conn, tid, "TENANT_ADMIN") as c:
        c.execute("""INSERT INTO whatsapp_accounts (tenant_id, phone_number_id, waba_id) VALUES (%s, %s, %s)
                     ON CONFLICT (tenant_id) DO UPDATE SET phone_number_id = EXCLUDED.phone_number_id, waba_id = EXCLUDED.waba_id,
                     status = 'CONNECTED', connected_at = now()""", (tid, acc["phone_number_id"], acc["waba_id"]))
    return acc

def _gate(c, tid, contact_id):
    ct = c.execute("SELECT email_norm, phone_e164 FROM contacts WHERE id = %s AND NOT is_erased", (contact_id,)).fetchone()
    if not ct or not ct["phone_e164"]: raise NotAllowed("no phone on record")
    last = c.execute("""SELECT status FROM consent_records WHERE contact_id = %s AND channel = 'WHATSAPP'
                        ORDER BY recorded_at DESC, id DESC LIMIT 1""", (contact_id,)).fetchone()
    if not last or last["status"] != "OPT_IN": raise NotAllowed("no WhatsApp opt-in")
    if dnc.blocked(c, tid, ct["email_norm"], ct["phone_e164"]): raise NotAllowed("on DNC list")
    return ct["phone_e164"]

def wa_me_link(conn, tid, contact_id, text):
    with session.tenant_tx(conn, tid) as c:
        phone = _gate(c, tid, contact_id)
    return f"https://wa.me/{phone.lstrip('+')}?text={quote(text)}"

def send_template(conn, tid, contact_id, template, post, lang="en"):
    """post(url, json) -> receipt. Raises NotAllowed before any network call when the gate fails."""
    with session.tenant_tx(conn, tid) as c:
        phone = _gate(c, tid, contact_id)
        acc = c.execute("SELECT phone_number_id FROM whatsapp_accounts WHERE status = 'CONNECTED'").fetchone()
    if not acc: raise NotAllowed("WhatsApp not connected (use the wa.me fallback)")
    return post(f"https://graph.facebook.com/{GRAPH_VERSION}/{acc['phone_number_id']}/messages",
                {"messaging_product": "whatsapp", "to": phone.lstrip("+"), "type": "template",
                 "template": {"name": template, "language": {"code": lang}}})
