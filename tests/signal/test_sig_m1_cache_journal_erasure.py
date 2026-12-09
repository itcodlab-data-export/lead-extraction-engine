"""M1 gate: cache-first TTL (SIG-29), DB-level zero-PII journal (SIG-25), multi-surface erasure + tombstones (SIG-26)."""
import os, uuid
import psycopg, pytest
from signal_platform.db import session, cache_vault, journal, retention, hmac_keys, settle
import sigkit as K

def test_mx_cache_first_and_7_day_ttl(db):
    calls = []
    def fetch(d): calls.append(d); return {"has_mx": True, "mx_provider": "google", "spf": True, "dmarc": False}
    dom = f"mx-{uuid.uuid4().hex[:6]}.example.com"
    with db.app() as c, session.platform_tx(c) as t:
        assert cache_vault.mx_get(t, dom, fetch)[1] is False
        assert cache_vault.mx_get(t, "WWW." + dom.upper(), fetch)[1] is True
    with db.admin() as a:
        ttl = a.execute("SELECT expires_at - fetched_at FROM domain_mx_cache WHERE domain = %s", (dom,)).fetchone()[0]
        assert ttl.days == 7
        a.execute("UPDATE domain_mx_cache SET expires_at = now() - interval '1 second' WHERE domain = %s", (dom,))
    with db.app() as c, session.platform_tx(c) as t: assert cache_vault.mx_get(t, dom, fetch)[1] is False
    assert len(calls) == 2

def test_vault_cache_first_14_day_ttl_and_private_block(db):
    ids, calls = hmac_keys.identity(f"v{uuid.uuid4().hex[:6]}@example.com"), []
    with db.app() as c, session.platform_tx(c) as t:
        assert cache_vault.vault_get(t, ids, lambda: calls.append(1) or {"title": "CMO"})[1] is False
        assert cache_vault.vault_get(t, ids, lambda: calls.append(1) or {})[1] is True
        with pytest.raises(cache_vault.PrivateOriginRejected): cache_vault.vault_put(t, ids, {}, "PRIVATE_PAID_AD")
    assert calls == [1]
    with db.app() as c, pytest.raises(psycopg.errors.CheckViolation):      # DB trigger is the final wall
        with session.platform_tx(c) as t:
            t.execute("INSERT INTO master_public_vault (id_hmac, origin_class, payload) VALUES (%s, 'PRIVATE_PAID_AD', '{}')", ("a" * 64,))
    with db.admin() as a:
        assert a.execute("SELECT (expires_at - fetched_at) FROM master_public_vault LIMIT 1").fetchone()[0].days == 14

@pytest.mark.parametrize("meta", ['{"email": "x"}', '{"note": "reach jane@example.com"}', '{"p": "+15555550123"}',
                                  '"not-an-object"', '{"blob": "' + "a" * 3000 + '"}', '{"full_name": "A B"}'])
def test_direct_sql_pii_insert_into_campaign_events_fails(db, meta):
    tid, _ = db.new_tenant()
    with db.app() as c, pytest.raises(psycopg.errors.CheckViolation):
        with session.tenant_tx(c, tid) as t:
            t.execute("INSERT INTO campaign_events (tenant_id, event_type, metadata_json) VALUES (%s, 'x', %s::jsonb)", (tid, meta))

def test_app_level_pii_blocker(db):
    tid, _ = db.new_tenant()
    with db.app() as c, session.tenant_tx(c, tid) as t:
        with pytest.raises(journal.PIIBlocked): journal.emit_event(t, tid, "x", {"Email": "a"})
        assert journal.emit_event(t, tid, "ok.event", {"count": 3}) > 0

def _accept_one(db):
    tid, ind = db.new_tenant("healthcare", credits_amount=10)
    cid, tok, hold = K.campaign(db, tid, ind, reserve=5)
    p = K.cand(phone="+1555555" + str(uuid.uuid4().int)[:4])
    with db.app() as c:
        r = settle.settle_accepted_item_atomic(c, tid, cid, tok, hold, "hiring", "i1", "c", p)
        settle.settle_dlq_item_atomic(c, tid, cid, tok, "hiring", "i2", "c", "PARSE", {"raw": p["email"]})
        with session.platform_tx(c) as t: cache_vault.vault_put(t, hmac_keys.identity(p["email"]), {"t": "x"}, "PUBLIC_SIGNAL")
    return tid, ind, cid, tok, hold, p, r["contact_id"]

def test_multi_surface_erasure_and_reingest_blocked(db):
    tid, ind, cid, tok, hold, p, contact = _accept_one(db)
    with db.app() as c: n = retention.erase_contact_pii(c, tid, contact)
    assert n == {"contacts": 1, "dlq_items": 1, "event_outbox": 1, "master_public_vault": 1}
    assert K.count(db, tid, "SELECT count(*) AS n FROM contacts WHERE id = %s AND email_norm IS NULL AND full_name IS NULL AND is_erased", contact) == 1
    assert K.count(db, tid, "SELECT count(*) AS n FROM dlq_items WHERE payload::text ILIKE %s", "%" + p["email"] + "%") == 0
    assert K.count(db, tid, "SELECT count(*) AS n FROM erasure_tombstones") == 3            # email, phone, contact id
    assert K.admin_count(db, "SELECT count(*) FROM master_public_vault WHERE payload::text LIKE '%%\"t\"%%'") == 0
    with db.app() as c:
        r = settle.settle_accepted_item_atomic(c, tid, cid, tok, hold, "hiring", "i9", "c", dict(p, signal_fingerprint="fp-z"))
    assert r["reason"] == "ERASED"
    digests = [r[0] for r in psycopg.connect(db.admin_db_dsn).execute("SELECT hmac_digest FROM erasure_tombstones WHERE tenant_id = %s", (tid,))]
    assert hmac_keys.erasure_hmac("EMAIL", hmac_keys.norm_email(p["email"])) in digests      # deterministic keyed digest

def test_erasure_fails_closed_without_keys(db, monkeypatch):
    tid, ind, cid, tok, hold, p, contact = _accept_one(db)
    for key in ("ERASURE_HMAC_KEY", "CONTACT_LOCK_HMAC_KEY"):
        saved = os.environ[key]; monkeypatch.delenv(key)
        with db.app() as c, pytest.raises(hmac_keys.MissingKeyError): retention.erase_contact_pii(c, tid, contact)
        monkeypatch.setenv(key, saved)
    assert K.count(db, tid, "SELECT count(*) AS n FROM contacts WHERE id = %s AND NOT is_erased", contact) == 1

def test_replay_tombstones_reerases_restored_contact(db):
    tid, ind, cid, tok, hold, p, contact = _accept_one(db)
    with db.app() as c: retention.erase_contact_pii(c, tid, contact)
    with db.admin() as a:     # simulate a restore from an older backup that still holds the person
        a.execute("UPDATE contacts SET email_norm = %s, full_name = 'Restored', is_erased = false WHERE id = %s",
                  (hmac_keys.norm_email(p["email"]), contact))
    with db.app() as c: assert retention.replay_erasure_tombstones(c, tid) == 1
    assert K.count(db, tid, "SELECT count(*) AS n FROM contacts WHERE id = %s AND is_erased AND email_norm IS NULL", contact) == 1
