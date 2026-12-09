"""Credit ledger operations (SIG-09). All functions run INSIDE an open tenant transaction (session.tenant_tx).
The DB CHECKs (balance >= reserved >= 0) are the final guard; these functions fail early with clear errors."""
import datetime as dt

class CreditError(RuntimeError): """Base credit error."""
class InsufficientCredits(CreditError): """Not enough unreserved balance."""
class QuotaExceeded(CreditError): """A tenant quota would be exceeded."""
class HoldUnavailable(CreditError): """No ACTIVE, unexpired hold with remaining credit."""

def _ledger(c, tid, kind, amount, bal, ref_type, ref_id, actor=None):
    return c.execute("""INSERT INTO credit_ledger (tenant_id, entry_type, amount, balance_after, reserved_after, ref_type, ref_id, actor_user_id)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                     (tid, kind, amount, bal["balance"], bal["reserved_credits"], ref_type, str(ref_id), actor)).fetchone()["id"]

def _lock_balance(c, tid):
    row = c.execute("SELECT balance, reserved_credits FROM tenant_credit_balances WHERE tenant_id = %s FOR UPDATE", (tid,)).fetchone()
    if row is None: raise CreditError("no balance row for tenant")
    return row

def grant_manual_credits(c, tid, amount, actor_user_id, reason):
    """Audited manual grant (SUPER_ADMIN only; the API enforces the role, the audit row records it)."""
    if amount <= 0: raise ValueError("amount must be positive")
    _lock_balance(c, tid)
    bal = c.execute("""UPDATE tenant_credit_balances SET balance = balance + %s, updated_at = now() WHERE tenant_id = %s
                       RETURNING balance, reserved_credits""", (amount, tid)).fetchone()
    lid = _ledger(c, tid, "GRANT", amount, bal, "manual_grant", reason[:100], actor_user_id)
    c.execute("INSERT INTO admin_audit_log (tenant_id, actor_user_id, action, detail) VALUES (%s, %s, 'credits.grant', %s::jsonb)",
              (tid, actor_user_id, f'{{"amount": {int(amount)}, "ledger_id": {lid}}}'))
    return bal

def reserve_credits(c, tid, campaign_id, amount, ttl_minutes=240):
    """Reserve `amount` for a campaign: row lock, quota checks, new hold version. Returns the hold id."""
    if amount <= 0: raise ValueError("amount must be positive")
    bal = _lock_balance(c, tid)
    if bal["balance"] - bal["reserved_credits"] < amount: raise InsufficientCredits("insufficient unreserved balance")
    q = c.execute("SELECT daily_credit_cap, max_concurrent_campaigns FROM tenant_quotas WHERE tenant_id = %s", (tid,)).fetchone()
    if q is None: raise QuotaExceeded("no quota row (fail closed)")
    today = c.execute("""SELECT COALESCE(sum(amount), 0) AS s FROM credit_ledger WHERE tenant_id = %s AND entry_type = 'RESERVE'
                         AND created_at >= date_trunc('day', now(), 'UTC')""", (tid,)).fetchone()["s"]
    if today + amount > q["daily_credit_cap"]: raise QuotaExceeded("daily credit cap")
    active = c.execute("""SELECT count(DISTINCT campaign_id) AS n FROM credit_holds WHERE tenant_id = %s AND status = 'ACTIVE'
                          AND campaign_id <> %s""", (tid, campaign_id)).fetchone()["n"]
    if active >= q["max_concurrent_campaigns"]: raise QuotaExceeded("max concurrent campaigns")
    ver = c.execute("""UPDATE campaigns SET active_hold_version = COALESCE(active_hold_version, 0) + 1, updated_at = now()
                       WHERE id = %s RETURNING active_hold_version""", (campaign_id,)).fetchone()
    if ver is None: raise CreditError("campaign not found")
    hold = c.execute("""INSERT INTO credit_holds (tenant_id, campaign_id, hold_version, reserved_amount, expires_at)
                        VALUES (%s, %s, %s, %s, now() + make_interval(mins => %s)) RETURNING id""",
                     (tid, campaign_id, ver["active_hold_version"], amount, ttl_minutes)).fetchone()["id"]
    bal = c.execute("""UPDATE tenant_credit_balances SET reserved_credits = reserved_credits + %s, updated_at = now()
                       WHERE tenant_id = %s RETURNING balance, reserved_credits""", (amount, tid)).fetchone()
    _ledger(c, tid, "RESERVE", amount, bal, "hold", hold)
    return hold

def consume_one(c, tid, hold_id, ref_id):
    """Charge exactly 1 credit against an ACTIVE hold (accepted item). Returns the ledger id."""
    _lock_balance(c, tid)
    h = c.execute("""UPDATE credit_holds SET consumed_amount = consumed_amount + 1 WHERE id = %s AND status = 'ACTIVE'
                     AND expires_at > now() AND consumed_amount < reserved_amount RETURNING id""", (hold_id,)).fetchone()
    if h is None: raise HoldUnavailable("hold exhausted, expired or closed")
    bal = c.execute("""UPDATE tenant_credit_balances SET balance = balance - 1, reserved_credits = reserved_credits - 1, updated_at = now()
                       WHERE tenant_id = %s RETURNING balance, reserved_credits""", (tid,)).fetchone()
    return _ledger(c, tid, "CONSUME", 1, bal, "delivery", ref_id)

def _close(c, tid, hold_id, status, kind):
    _lock_balance(c, tid)
    h = c.execute("""UPDATE credit_holds SET status = %s, closed_at = now() WHERE id = %s AND status = 'ACTIVE'
                     RETURNING reserved_amount - consumed_amount AS unused""", (status, hold_id)).fetchone()
    if h is None: return 0
    if h["unused"]:
        bal = c.execute("""UPDATE tenant_credit_balances SET reserved_credits = reserved_credits - %s, updated_at = now()
                           WHERE tenant_id = %s RETURNING balance, reserved_credits""", (h["unused"], tid)).fetchone()
        _ledger(c, tid, kind, h["unused"], bal, "hold", hold_id)
    return h["unused"]

def release_unused_hold(c, tid, hold_id, settled=True):
    """Close a hold (SETTLED when the campaign finished, RELEASED on cancel) and return unused credits."""
    return _close(c, tid, hold_id, "SETTLED" if settled else "RELEASED", "RELEASE")

def reap_expired_holds(c, tid, now=None):
    """Expire this tenant's ACTIVE holds past expires_at; returns credits returned to the available balance."""
    ids = c.execute("SELECT id FROM credit_holds WHERE tenant_id = %s AND status = 'ACTIVE' AND expires_at <= COALESCE(%s, now())",
                    (tid, now or dt.datetime.now(dt.timezone.utc))).fetchall()
    return sum(_close(c, tid, r["id"], "EXPIRED", "EXPIRE") for r in ids)
