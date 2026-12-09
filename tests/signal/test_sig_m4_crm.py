"""M4 gate: Meta Lead Ads webhook (signature, idempotency, PRIVATE_PAID_AD vault isolation) + reverse CAPI hashing & dedup."""
import hashlib, hmac, json, os, uuid
import psycopg, pytest
from signal_platform.crm import capi
from signal_platform.db import session, cache_vault, hmac_keys
import sigkit as K

def _sign(body):
    return "sha256=" + hmac.new(os.environ["META_APP_SECRET"].encode(), body, hashlib.sha256).hexdigest()

@pytest.fixture
def meta_env(monkeypatch):
    monkeypatch.setenv("META_APP_SECRET", "test-app-secret-" + uuid.uuid4().hex)
    monkeypatch.setenv("META_VERIFY_TOKEN", "verify-" + uuid.uuid4().hex)

def _page(world, db, tid):
    page = str(uuid.uuid4().int)[:15]
    r = world["client"].post(f"/v1/admin/tenants/{tid}/meta-pages", json={"page_id": page}, headers=world["super"])
    assert r.status_code == 201
    return page

def test_webhook_signature_challenge_idempotency_and_private_origin(world, db, meta_env):
    c, tid = world["client"], world["A"]
    page = _page(world, db, tid)
    leads = {"L1": [{"name": "email", "values": ["ad.lead@example.com"]}, {"name": "full_name", "values": ["Ad Lead"]},
                    {"name": "phone_number", "values": ["+15555550199"]}]}
    c.app.state.meta_fetch_lead = lambda lid: leads[lid]
    q = {"hub.mode": "subscribe", "hub.verify_token": os.environ["META_VERIFY_TOKEN"], "hub.challenge": "12345"}
    assert c.get("/v1/webhooks/meta", params=q).text == "12345"
    assert c.get("/v1/webhooks/meta", params={**q, "hub.verify_token": "wrong"}).status_code == 403
    body = json.dumps({"entry": [{"changes": [{"field": "leadgen", "value": {"page_id": page, "leadgen_id": "L1", "form_id": "F9"}}]}]}).encode()
    assert c.post("/v1/webhooks/meta", content=body, headers={"X-Hub-Signature-256": "sha256=" + "0" * 64}).status_code == 401
    assert c.post("/v1/webhooks/meta", content=body).status_code == 401
    r1 = c.post("/v1/webhooks/meta", content=body, headers={"X-Hub-Signature-256": _sign(body)}).json()
    r2 = c.post("/v1/webhooks/meta", content=body, headers={"X-Hub-Signature-256": _sign(body)}).json()
    assert r1["processed"][0]["status"] == "STORED" and r2["processed"][0]["status"] == "DUPLICATE"
    assert K.count(db, tid, "SELECT count(*) AS n FROM contacts WHERE origin_class = 'PRIVATE_PAID_AD' AND email_norm = 'ad.lead@example.com'") == 1
    assert K.count(db, world["B"], "SELECT count(*) AS n FROM contacts WHERE email_norm = 'ad.lead@example.com'") == 0
    ids = hmac_keys.identity("ad.lead@example.com")
    with db.app() as conn, session.platform_tx(conn) as t:
        with pytest.raises(cache_vault.PrivateOriginRejected): cache_vault.vault_put(t, ids, {"x": 1}, "PRIVATE_PAID_AD")
    with db.app() as conn, pytest.raises(psycopg.errors.CheckViolation):
        with session.platform_tx(conn) as t:
            t.execute("INSERT INTO master_public_vault (id_hmac, origin_class, payload) VALUES (%s, 'PRIVATE_PAID_AD', '{}')", (cache_vault.vault_key(ids),))

def test_capi_field_specific_hashing():
    ev = capi.build_event("Lead", "evt-1", {"em": " Jane.Doe@Example.COM ", "ph": "+1 (555) 555-0100", "fn": "Jane", "ln": "Doe",
                                           "ct": "New York", "country": "US", "fbc": "fb.1.1700000000.AbCd", "fbp": "fb.1.1700000000.123",
                                           "lead_id": "1234567890"}, event_time=1700000000)
    ud = ev["user_data"]
    assert ud["em"] == [hashlib.sha256(b"jane.doe@example.com").hexdigest()]
    assert ud["ph"] == [hashlib.sha256(b"15555550100").hexdigest()]
    assert ud["ct"] == [hashlib.sha256(b"newyork").hexdigest()] and ud["country"] == [hashlib.sha256(b"us").hexdigest()]
    assert ud["fbc"] == "fb.1.1700000000.AbCd" and ud["fbp"] == "fb.1.1700000000.123" and ud["lead_id"] == "1234567890"
    assert ev["event_id"] == "evt-1" and ev["action_source"] == "system_generated"
    with pytest.raises(ValueError): capi.user_data({"password": "x"})

def test_capi_event_id_dedup_and_receipts(db):
    tid, ind = db.new_tenant()
    cid = str(uuid.uuid4())
    with db.app() as c:
        assert capi.queue(c, tid, cid, "Lead", "evt-dup", {"em": "a@example.com"}) is True
        assert capi.queue(c, tid, cid, "Lead", "evt-dup", {"em": "a@example.com"}) is False
        sent = []
        def boom(url, payload): raise ConnectionError("graph down")
        assert capi.send_pending(c, tid, boom, pixel_id="111") == 0
        assert capi.send_pending(c, tid, lambda url, p: sent.append((url, p)) or {"events_received": len(p["data"]), "fbtrace_id": "T1"},
                                 pixel_id="111") == 1
        assert capi.send_pending(c, tid, lambda url, p: sent.append(p), pixel_id="111") == 0        # nothing pending: never resent
    assert len(sent) == 1 and len(sent[0][1]["data"]) == 1 and "/111/events" in sent[0][0]
    assert K.count(db, tid, "SELECT count(*) AS n FROM capi_events WHERE status = 'SENT' AND attempts = 2 AND receipt->>'fbtrace_id' = 'T1'") == 1
