"""DPDP erasure (SIG-26). One tenant transaction scrubs every surface: contacts, linked DLQ payloads, pending outbox,
public vault; then writes keyed HMAC-SHA256 tombstones so the person is never re-ingested, and so a restored backup can be
re-erased by replay_erasure_tombstones(). Missing ERASURE_HMAC_KEY or CONTACT_LOCK_HMAC_KEY fails closed before any change."""
from signal_platform.db import hmac_keys, journal, session

def _like(values):
    return ["%" + v.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for v in values]

def _scrub(c, tid, contact):
    cid = str(contact["id"])
    ids = hmac_keys.identity(contact["email_norm"], contact["phone_e164"], contact["profile_url"])
    raw = [v for _, v in ids] + ([contact["full_name"]] if contact["full_name"] else [])
    ver = hmac_keys.erasure_key_version()
    digests = [(hmac_keys.erasure_hmac(k, v), k) for k, v in ids] + [(hmac_keys.erasure_hmac("CONTACT", cid), "CONTACT")]
    vault_keys = [hmac_keys.lock_hmac(k, v) for k, v in ids]
    for d, kind in digests:
        c.execute("""INSERT INTO erasure_tombstones (tenant_id, hmac_digest, key_version, entity_type) VALUES (%s, %s, %s, %s)
                     ON CONFLICT (tenant_id, hmac_digest, key_version) DO NOTHING""", (tid, d, ver, kind))
    n = {}
    n["contacts"] = c.execute("""UPDATE contacts SET full_name = NULL, role_title = NULL, email_norm = NULL, phone_e164 = NULL,
                                 profile_url = NULL, reaction_tag = NULL, is_erased = true, updated_at = now() WHERE id = %s""",
                              (cid,)).rowcount
    pats = _like(raw) or ["\x00never\x00"]
    n["dlq_items"] = c.execute("""UPDATE dlq_items SET payload = jsonb_build_object('erased', true)
                                  WHERE tenant_id = %s AND (contact_id = %s OR payload::text ILIKE ANY(%s))""", (tid, cid, pats)).rowcount
    n["event_outbox"] = c.execute("""UPDATE event_outbox SET payload = jsonb_build_object('contact_id', %s::text, 'erased', true)
                                     WHERE tenant_id = %s AND status = 'PENDING' AND (payload->>'contact_id' = %s OR payload::text ILIKE ANY(%s))""",
                                  (cid, tid, cid, pats)).rowcount
    n["master_public_vault"] = c.execute("DELETE FROM master_public_vault WHERE id_hmac = ANY(%s)", (vault_keys,)).rowcount
    return n

def erase_contact_pii(conn, tid, contact_id, actor_role="TENANT_ADMIN"):
    """Atomic multi-surface erasure. Returns per-surface row counts (no PII)."""
    hmac_keys._key("ERASURE_HMAC_KEY"); hmac_keys._key("CONTACT_LOCK_HMAC_KEY")     # fail closed before touching data
    with session.tenant_tx(conn, tid, actor_role) as c:
        row = c.execute("""SELECT id, full_name, email_norm, phone_e164, profile_url, is_erased FROM contacts WHERE id = %s FOR UPDATE""",
                        (contact_id,)).fetchone()
        if row is None: raise LookupError("contact not found for this tenant")
        if row["is_erased"]: return {"already_erased": 1}
        n = _scrub(c, tid, row)
        journal.emit_event(c, tid, "contact.erased", {"surfaces": sum(n.values())})
        return n

def replay_erasure_tombstones(conn, tid):
    """After a restore: re-erase any live contact whose identifiers match a tombstone. Returns re-erased count."""
    hmac_keys._key("ERASURE_HMAC_KEY")
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        stones = {r["hmac_digest"] for r in c.execute("SELECT hmac_digest FROM erasure_tombstones WHERE tenant_id = %s", (tid,))}
        if not stones: return 0
        hits = 0
        for ct in c.execute("""SELECT id, full_name, email_norm, phone_e164, profile_url FROM contacts
                               WHERE tenant_id = %s AND NOT is_erased""", (tid,)).fetchall():
            ids = hmac_keys.identity(ct["email_norm"], ct["phone_e164"], ct["profile_url"])
            mine = {hmac_keys.erasure_hmac(k, v) for k, v in ids} | {hmac_keys.erasure_hmac("CONTACT", str(ct["id"]))}
            if mine & stones:
                _scrub(c, tid, ct); hits += 1
        if hits: journal.emit_event(c, tid, "erasure.replayed", {"contacts": hits})
        return hits
