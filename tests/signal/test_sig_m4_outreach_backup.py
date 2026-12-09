"""M4 gate: write-only mail vault + DNS checks, WhatsApp opt-in gate + wa.me fallback, cross-channel STOP/DNC propagation,
and the full AES-256-GCM backup -> fresh-DB restore -> tombstone replay drill on real PostgreSQL 16."""
import base64, os, secrets, tempfile, uuid
import psycopg, pytest
from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet
from psycopg.conninfo import make_conninfo
from signal_platform.db import session, settle, retention
from signal_platform.outreach import mail_vault, whatsapp, dnc
import backup_restore as BR
import harness
import sigkit as K

TXT = {"acme.example.com": ["v=spf1 include:_spf.example.com ~all"], "_dmarc.acme.example.com": ["v=DMARC1; p=quarantine"],
       "selector1._domainkey.acme.example.com": ["v=DKIM1; k=rsa; p=MIIB"]}

def test_mail_vault_write_only_and_dns(db, monkeypatch):
    tid, _ = db.new_tenant()
    with db.app() as c, pytest.raises(mail_vault.VaultKeyMissing):
        mail_vault.store(c, tid, "smtp.example.com", 587, "u", "pw", "acme.example.com", txt=lambda n: TXT.get(n, []))
    monkeypatch.setenv("SIGNAL_VAULT_KEY", Fernet.generate_key().decode())
    secret = "app-password-" + secrets.token_hex(8)
    with db.app() as c:
        pub = mail_vault.store(c, tid, "smtp.example.com", 587, "sales@acme.example.com", secret, "https://www.acme.example.com", txt=lambda n: TXT.get(n, []))
    assert secret not in str(pub) and pub["dns_check"] == {"spf": True, "dmarc": True, "dkim": True, "dkim_selector": "selector1"}
    with db.app() as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        with session.tenant_tx(c, tid) as t: t.execute("SELECT secret_ciphertext FROM mail_vault")
    with db.admin() as a:
        blob = bytes(a.execute("SELECT secret_ciphertext FROM mail_vault WHERE tenant_id = %s", (tid,)).fetchone()[0])
    assert secret.encode() not in blob and Fernet(os.environ["SIGNAL_VAULT_KEY"].encode()).decrypt(blob).decode() == secret

def _contact(db, tid, ind, phone):
    cid, tok, hold = K.campaign(db, tid, ind, reserve=2)
    with db.app() as c:
        return settle.settle_accepted_item_atomic(c, tid, cid, tok, hold, "hiring", "w1", "c", K.cand(phone=phone))["contact_id"]

def test_whatsapp_opt_in_gate_fallback_and_cross_channel_stop(db):
    tid, ind = db.new_tenant("hospitality", credits_amount=5)
    phone = "+1555555" + str(uuid.uuid4().int)[:4]
    contact = _contact(db, tid, ind, phone)
    with db.app() as c:
        with pytest.raises(whatsapp.NotAllowed): whatsapp.wa_me_link(c, tid, contact, "Hi")             # no opt-in yet
        with session.tenant_tx(c, tid) as t:
            t.execute("INSERT INTO consent_records (tenant_id, contact_id, channel, status, source) VALUES (%s, %s, 'WHATSAPP', 'OPT_IN', 'form')", (tid, contact))
        link = whatsapp.wa_me_link(c, tid, contact, "Hi there")
        assert link == f"https://wa.me/{phone[1:]}?text=Hi%20there"
        with pytest.raises(whatsapp.NotAllowed): whatsapp.send_template(c, tid, contact, "intro", post=lambda u, p: {})   # not connected
        whatsapp.complete_embedded_signup(c, tid, "oauth-code", lambda code: {"phone_number_id": "1015550000", "waba_id": "2025550000"})
        sent = []
        whatsapp.send_template(c, tid, contact, "intro", post=lambda u, p: sent.append((u, p)) or {"messages": [{"id": "wamid.1"}]})
        assert "/1015550000/messages" in sent[0][0] and sent[0][1]["to"] == phone[1:]
        assert dnc.is_stop("STOP") and dnc.is_stop(" unsubscribe ") and not dnc.is_stop("stop by tomorrow?")
        assert dnc.record_stop(c, tid, "EMAIL", phone=phone) == 1                                        # STOP arrives by email reply
        with pytest.raises(whatsapp.NotAllowed): whatsapp.wa_me_link(c, tid, contact, "Hi")              # ...and blocks WhatsApp too
        with pytest.raises(whatsapp.NotAllowed): whatsapp.send_template(c, tid, contact, "intro", post=lambda u, p: sent.append(p))
        with session.tenant_tx(c, tid) as t: assert dnc.blocked(t, tid, phone=phone)
    assert len(sent) == 1
    assert K.count(db, tid, "SELECT count(*) AS n FROM consent_records WHERE contact_id = %s AND status = 'OPT_OUT'", contact) == 2

def test_backup_cipher_rejects_tamper_and_wrong_key():
    key = os.urandom(32)
    blob = BR.encrypt(b"payload", key)
    assert BR.decrypt(blob, key) == b"payload" and b"payload" not in blob
    with pytest.raises(InvalidTag): BR.decrypt(blob[:-1] + bytes([blob[-1] ^ 1]), key)
    with pytest.raises(InvalidTag): BR.decrypt(blob, os.urandom(32))

def test_backup_restore_tombstone_replay_drill(db, monkeypatch):
    monkeypatch.setenv("SIGNAL_BACKUP_KEY", base64.b64encode(os.urandom(32)).decode())
    tid, ind = db.new_tenant("real_estate", credits_amount=5)
    contact = _contact(db, tid, ind, "+1555555" + str(uuid.uuid4().int)[:4])
    out = tempfile.mktemp(suffix=".sigbak"); status = tempfile.mktemp(suffix=".json")
    st = BR.backup(db.admin_db_dsn, out, status_file=status)                    # backup taken BEFORE the erasure
    assert st["cipher"] == "AES-256-GCM" and b"PGDMP" not in open(out, "rb").read()[:64]
    with db.app() as c: retention.erase_contact_pii(c, tid, contact)            # person asks to be erased after the backup
    with db.admin() as a: stones = BR.export_tombstones(a)
    fresh = "signal_restore_" + secrets.token_hex(4)
    with psycopg.connect(harness.ADMIN_DSN, autocommit=True) as a: a.execute(f'CREATE DATABASE "{fresh}"')
    try:
        fresh_admin = make_conninfo(harness.ADMIN_DSN, dbname=fresh)
        BR.restore(fresh_admin, out)
        with psycopg.connect(fresh_admin, autocommit=True) as a:
            assert a.execute("SELECT is_erased FROM contacts WHERE id = %s", (contact,)).fetchone()[0] is False     # old backup = not erased
            assert BR.import_tombstones(a, stones) >= 3
            assert a.execute("SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE proname = 'claim_industry_lead_locks'").fetchone()[0] == "signal_lock_mgr"
        with session.connect(db.app_dsn.replace(db.dbname, fresh)) as c:
            assert retention.replay_erasure_tombstones(c, tid) == 1
            with session.tenant_tx(c, tid) as t:
                row = t.execute("SELECT is_erased, email_norm, full_name FROM contacts WHERE id = %s", (contact,)).fetchone()
        assert row == {"is_erased": True, "email_norm": None, "full_name": None}
    finally:
        with psycopg.connect(harness.ADMIN_DSN, autocommit=True) as a: a.execute(f'DROP DATABASE IF EXISTS "{fresh}" WITH (FORCE)')
        for f in (out, status):
            if os.path.exists(f): os.remove(f)
