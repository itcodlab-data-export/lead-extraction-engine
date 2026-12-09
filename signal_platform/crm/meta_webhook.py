"""Official Meta Lead Ads webhook (SIG-07). Signature = X-Hub-Signature-256 (HMAC-SHA256 of the raw body with META_APP_SECRET).
Leads are PRIVATE_PAID_AD: stored only in the owning tenant's CRM and blocked from the shared public vault (DB trigger + code).
Idempotent per (tenant, leadgen_id). Lead fields are fetched from the Graph API by `fetch_lead` (needs a page token = HITL)."""
import hashlib, hmac, os
from signal_platform.db import session, hmac_keys, journal

ORIGIN = "PRIVATE_PAID_AD"

class BadSignature(PermissionError):
    """Webhook signature missing or wrong."""

def verify_signature(raw_body: bytes, header: str | None):
    secret = os.environ.get("META_APP_SECRET", "")
    if not secret: raise BadSignature("webhook secret not configured")
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    if not header or not hmac.compare_digest(expected, header): raise BadSignature("bad signature")

def verify_challenge(mode, token, challenge):
    want = os.environ.get("META_VERIFY_TOKEN", "")
    if mode == "subscribe" and want and hmac.compare_digest(want, token or ""): return challenge
    raise BadSignature("verify token mismatch")

def _fields(field_data):
    """Graph API field_data [{name, values[]}] -> dict of first values."""
    return {f.get("name"): (f.get("values") or [None])[0] for f in field_data or []}

def ingest(conn, payload, fetch_lead):
    """Process one webhook delivery. Returns [(tenant_id, leadgen_id, status)]."""
    out = []
    for entry in payload.get("entry", []):
        for ch in entry.get("changes", []):
            if ch.get("field") != "leadgen": continue
            v = ch.get("value", {})
            page, lead = str(v.get("page_id", "")), str(v.get("leadgen_id", ""))
            with session.platform_tx(conn) as c:
                tid = c.execute("SELECT tenant_for_meta_page(%s) AS t", (page,)).fetchone()["t"]
            if not tid or not lead: out.append((None, lead, "UNKNOWN_PAGE")); continue
            out.append((str(tid), lead, _store(conn, str(tid), page, lead, v.get("form_id"), fetch_lead)))
    return out

def _store(conn, tid, page, lead, form, fetch_lead):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        if c.execute("SELECT 1 FROM meta_lead_events WHERE leadgen_id = %s", (lead,)).fetchone(): return "DUPLICATE"
        f = _fields(fetch_lead(lead))
        email, phone = hmac_keys.norm_email(f.get("email")), hmac_keys.norm_phone(f.get("phone_number"))
        name = f.get("full_name") or " ".join(x for x in (f.get("first_name"), f.get("last_name")) if x) or None
        row = c.execute("""SELECT id FROM contacts WHERE NOT is_erased AND (email_norm = %s OR phone_e164 = %s) LIMIT 1""", (email, phone)).fetchone()
        if row:
            cid = row["id"]
        else:
            cid = c.execute("""INSERT INTO contacts (tenant_id, full_name, email_norm, phone_e164, origin_class, city_slug)
                               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""", (tid, name, email, phone, ORIGIN, f.get("city"))).fetchone()["id"]
        c.execute("INSERT INTO meta_lead_events (tenant_id, leadgen_id, page_id, form_id, contact_id) VALUES (%s, %s, %s, %s, %s)",
                  (tid, lead, page, form, cid))
        journal.emit_event(c, tid, "meta.lead_received", {"form_id": form})
        return "STORED"
