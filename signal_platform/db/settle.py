"""Atomic per-item terminal settlements (SIG-09, SIG-35..39). Each call is ONE tenant transaction:
fencing check -> gates -> (savepoint: lock claim + contact + unique delivery + 1 credit) -> item status + cursor + zero-PII event + outbox.
Any gate rejection = REJECTED at 0 credits / 0 locks. Any unexpected error rolls everything back together."""
import datetime as dt
from signal_platform.db import session, state_machine as sm, gates, hmac_keys, credits, journal

QUALITY = ("email_verification_status", "icp_fit_score", "intent_freshness_score", "contactability_score", "lead_score", "lead_tier")

class _Reject(Exception):
    def __init__(self, code): super().__init__(code); self.code = code

def _item_done(c, tid, cid, connector, item_id):
    r = c.execute("""SELECT status FROM source_items WHERE tenant_id = %s AND campaign_id = %s AND connector_name = %s
                     AND source_item_id = %s AND status IN ('ACCEPTED','REJECTED','DLQ')""", (tid, cid, connector, item_id)).fetchone()
    return r is not None

def _finish(c, tid, cid, connector, item_id, cursor, status, reason):
    c.execute("""INSERT INTO source_items (tenant_id, campaign_id, connector_name, source_item_id, status, reason_code)
                 VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id, campaign_id, connector_name, source_item_id)
                 DO UPDATE SET status = EXCLUDED.status, reason_code = EXCLUDED.reason_code, updated_at = now()""",
              (tid, cid, connector, item_id, status, reason))
    c.execute("""INSERT INTO cursor_checkpoints (tenant_id, campaign_id, connector_name, cursor, items_done) VALUES (%s, %s, %s, %s, 1)
                 ON CONFLICT (tenant_id, campaign_id, connector_name) DO UPDATE SET cursor = EXCLUDED.cursor,
                 items_done = cursor_checkpoints.items_done + 1, updated_at = now()""", (tid, cid, connector, str(cursor)))

def _company(c, tid, cand):
    d = hmac_keys.norm_domain(cand.get("company_domain"))
    if not d: return None, None
    row = c.execute("""INSERT INTO companies (tenant_id, root_domain, name) VALUES (%s, %s, %s) ON CONFLICT (tenant_id, root_domain)
                       DO UPDATE SET name = COALESCE(companies.name, EXCLUDED.name) RETURNING id""",
                    (tid, d, cand.get("company_name"))).fetchone()
    return row["id"], d

def _contact(c, tid, camp, cand, ids, company_id):
    v = dict(ids)
    row = c.execute("""SELECT id FROM contacts WHERE tenant_id = %s AND NOT is_erased AND
                       (email_norm = %s OR phone_e164 = %s OR profile_url = %s) ORDER BY created_at LIMIT 1""",
                    (tid, v.get("EMAIL"), v.get("PHONE"), v.get("PROFILE"))).fetchone()
    if row: return row["id"]
    q = cand.get("quality") or {}
    return c.execute(f"""INSERT INTO contacts (tenant_id, company_id, full_name, role_title, email_norm, phone_e164, profile_url, origin_class,
                        industry_id, country_code, state_slug, city_slug, outreach, {', '.join(QUALITY)}, last_seen_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, {', '.join(['%s'] * len(QUALITY))}, now()) RETURNING id""",
                     (tid, company_id, cand.get("full_name"), cand.get("role_title"), v.get("EMAIL"), v.get("PHONE"),
                      cand.get("profile_url") and v.get("PROFILE"), cand["origin_class"], camp["industry_id"],
                      cand.get("country_code"), cand.get("state_slug"), cand.get("city_slug"),
                      _json(cand["outreach"]) if cand.get("outreach") else None, *(q.get(k) for k in QUALITY))).fetchone()["id"]

REFRESH = ("DUPLICATE_SIGNAL", "RESIGNAL_DISABLED", "STALE_SIGNAL", "RESIGNAL_TOO_SOON")

def _refresh(c, tid, cand, ids):
    """A lead this tenant already has was found again: update its evidence / score / last_seen_at in place (no new row, no credit)."""
    v, q = dict(ids), cand.get("quality") or {}
    sets = ["last_seen_at = now()", "outreach = COALESCE(%s::jsonb, outreach)"] + [f"{k} = COALESCE(%s, {k})" for k in QUALITY]
    c.execute(f"""UPDATE contacts SET {', '.join(sets)} WHERE tenant_id = %s AND NOT is_erased AND
                  (email_norm = %s OR phone_e164 = %s OR profile_url = %s)""",
              (_json(cand["outreach"]) if cand.get("outreach") else None, *(q.get(k) for k in QUALITY), tid, v.get("EMAIL"), v.get("PHONE"), v.get("PROFILE")))

def _resignal(c, tid, camp, contact_id, occurred, fingerprint):
    if c.execute("SELECT 1 FROM campaign_deliveries WHERE tenant_id = %s AND contact_id = %s AND signal_fingerprint = %s",
                 (tid, contact_id, fingerprint)).fetchone(): return "DUPLICATE_SIGNAL"     # exact old signal: blocked forever
    last = c.execute("SELECT max(delivered_at) AS m FROM campaign_deliveries WHERE tenant_id = %s AND contact_id = %s",
                     (tid, contact_id)).fetchone()["m"]
    if last is None: return None
    if not camp["allow_resignal"]: return "RESIGNAL_DISABLED"
    if occurred <= last: return "STALE_SIGNAL"
    if dt.datetime.now(dt.timezone.utc) < last + dt.timedelta(days=camp["exclusivity_days"]): return "RESIGNAL_TOO_SOON"
    return None

def _claim_and_deliver(c, tid, camp, cid, hold_id, cand, ids):
    company_id, dom = _company(c, tid, cand)
    mode = "B2C" if cand.get("lead_mode") == "B2C" else camp["campaign_mode"]   # hybrid run: a public-intent lead locks as B2C
    comp_h = hmac_keys.lock_hmac("DOMAIN", dom) if dom and mode == "B2B" else None
    r = c.execute("SELECT claim_industry_lead_locks(%s, %s::smallint, %s, %s, %s, %s, %s) AS r",
                  (tid, camp["industry_id"], hmac_keys.lock_hmacs(ids), comp_h, mode, camp["exclusivity_days"],
                   camp["b2b_company_lock_days"])).fetchone()["r"]
    if r != "OK": raise _Reject(r)
    contact_id = _contact(c, tid, camp, cand, ids, company_id)
    why = _resignal(c, tid, camp, contact_id, cand["signal_occurred_at"], cand["signal_fingerprint"])
    if why: raise _Reject(why)
    d = c.execute("""INSERT INTO campaign_deliveries (tenant_id, campaign_id, contact_id, signal_fingerprint, signal_occurred_at)
                     VALUES (%s, %s, %s, %s, %s) ON CONFLICT (tenant_id, contact_id, signal_fingerprint) DO NOTHING RETURNING id""",
                  (tid, cid, contact_id, cand["signal_fingerprint"], cand["signal_occurred_at"])).fetchone()
    if d is None: raise _Reject("DUPLICATE_SIGNAL")
    try: ledger_id = credits.consume_one(c, tid, hold_id, d["id"])
    except credits.HoldUnavailable: raise _Reject("NO_CREDIT") from None
    return {"contact_id": contact_id, "delivery_id": d["id"], "ledger_id": ledger_id}

def settle_accepted_item_atomic(conn, tid, cid, token, hold_id, connector, item_id, cursor, cand):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        camp = sm.touch(c, cid, token)
        if _item_done(c, tid, cid, connector, item_id): return {"status": "DUPLICATE_ITEM", "credits": 0}
        ids = hmac_keys.identity(cand.get("email"), cand.get("phone"), cand.get("profile_url"))
        reason, out = gates.pre_lock(c, tid, camp, cand, ids), None
        if reason is None:
            try:
                with c.transaction():                       # savepoint: lock + contact + delivery + credit together
                    out = _claim_and_deliver(c, tid, camp, cid, hold_id, cand, ids)
            except _Reject as rj:
                reason = rj.code
            if reason in REFRESH: _refresh(c, tid, cand, ids)
        if reason:
            _finish(c, tid, cid, connector, item_id, cursor, "REJECTED", reason)
            journal.emit_event(c, tid, "item.rejected", {"connector": connector, "reason": reason, "credits": 0}, cid)
            return {"status": "REJECTED", "reason": reason, "credits": 0}
        _finish(c, tid, cid, connector, item_id, cursor, "ACCEPTED", None)
        journal.emit_event(c, tid, "item.accepted", {"connector": connector, "credits": 1}, cid)
        journal.enqueue(c, tid, "lead.delivered", {"contact_id": str(out["contact_id"]), "campaign_id": str(cid)})
        return {"status": "ACCEPTED", "credits": 1, **out}

def settle_rejected_item_atomic(conn, tid, cid, token, connector, item_id, cursor, reason):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        sm.touch(c, cid, token)
        _finish(c, tid, cid, connector, item_id, cursor, "REJECTED", reason)
        journal.emit_event(c, tid, "item.rejected", {"connector": connector, "reason": reason, "credits": 0}, cid)
        return {"status": "REJECTED", "reason": reason, "credits": 0}

def settle_dlq_item_atomic(conn, tid, cid, token, connector, item_id, cursor, error_code, payload):
    with session.tenant_tx(conn, tid, "SYSTEM") as c:
        sm.touch(c, cid, token)
        c.execute("""INSERT INTO dlq_items (tenant_id, campaign_id, connector_name, source_item_id, error_code, payload)
                     VALUES (%s, %s, %s, %s, %s, %s::jsonb)""", (tid, cid, connector, item_id, error_code, _json(payload)))
        _finish(c, tid, cid, connector, item_id, cursor, "DLQ", error_code)
        journal.emit_event(c, tid, "item.dlq", {"connector": connector, "error": error_code, "credits": 0}, cid)
        return {"status": "DLQ", "credits": 0}

def _json(v):
    import json
    return json.dumps(v, default=str)
