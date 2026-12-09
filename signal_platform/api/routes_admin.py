"""Super Admin (SIG-27): tenants, manual credits, admin-locked industry cluster, quotas, 24h connector health.
Every write runs in the TARGET tenant's context with actor SUPER_ADMIN and is written to admin_audit_log."""
import json, uuid
from fastapi import APIRouter, Depends, HTTPException
from signal_platform.api import deps, schemas
from signal_platform.db import session, credits
from signal_platform.security import jwt_auth, source_registry

router = APIRouter(prefix="/v1/admin")

def _audit(t, tid, actor, action, detail):
    t.execute("INSERT INTO admin_audit_log (tenant_id, actor_user_id, action, detail) VALUES (%s, %s, %s, %s::jsonb)",
              (tid, actor, action, json.dumps(detail)))

def _industry(t, slug):
    r = t.execute("SELECT id FROM industries WHERE slug = %s", (slug,)).fetchone()
    if not r: raise HTTPException(422, "unknown industry cluster")
    return r["id"]

@router.get("/tenants")
def tenants(p=Depends(deps.SUPER), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, "SUPER_ADMIN") as t:
        return t.execute("""SELECT t.id, t.name, t.status, i.slug AS industry, q.tier, q.daily_credit_cap, q.daily_lock_quota,
                                   q.max_concurrent_campaigns, q.max_won_shields_per_30d, t.created_at
                            FROM tenants t JOIN industries i ON i.id = t.primary_industry_id LEFT JOIN tenant_quotas q ON q.tenant_id = t.id
                            ORDER BY t.created_at""").fetchall()

@router.post("/tenants", status_code=201)
def create_tenant(body: schemas.TenantCreate, p=Depends(deps.SUPER), c=Depends(deps.conn)):
    tid = str(uuid.uuid4())
    with session.tenant_tx(c, tid, "SUPER_ADMIN") as t:
        ind = _industry(t, body.industry_slug)
        t.execute("INSERT INTO tenants (id, name, primary_industry_id) VALUES (%s, %s, %s)", (tid, body.name, ind))
        t.execute("INSERT INTO tenant_quotas (tenant_id) VALUES (%s)", (tid,))
        t.execute("INSERT INTO tenant_credit_balances (tenant_id) VALUES (%s)", (tid,))
        t.execute("INSERT INTO users (tenant_id, login, role, password_hash) VALUES (%s, %s, 'TENANT_ADMIN', %s)",
                  (tid, body.admin_login, jwt_auth.hash_password(body.admin_password)))
        if body.credits: credits.grant_manual_credits(t, tid, body.credits, p.user_id, "initial grant")
        _audit(t, tid, p.user_id, "tenant.create", {"industry": body.industry_slug})
    return {"id": tid}

@router.post("/tenants/{tid}/credits")
def grant(tid: str, body: schemas.CreditGrant, p=Depends(deps.SUPER), c=Depends(deps.conn)):
    with session.tenant_tx(c, tid, "SUPER_ADMIN") as t:
        if not t.execute("SELECT 1 FROM tenants WHERE id = %s", (tid,)).fetchone(): raise HTTPException(404, "tenant not found")
        bal = credits.grant_manual_credits(t, tid, body.amount, p.user_id, body.reason)
    return {"tenant_id": tid, "balance": bal["balance"], "reserved": bal["reserved_credits"]}

@router.put("/tenants/{tid}/industry")
def set_industry(tid: str, body: schemas.IndustrySet, p=Depends(deps.SUPER), c=Depends(deps.conn)):
    with session.tenant_tx(c, tid, "SUPER_ADMIN") as t:
        ind = _industry(t, body.industry_slug)
        if not t.execute("UPDATE tenants SET primary_industry_id = %s WHERE id = %s", (ind, tid)).rowcount:
            raise HTTPException(404, "tenant not found")
        _audit(t, tid, p.user_id, "tenant.industry", {"industry": body.industry_slug})
    return {"tenant_id": tid, "industry": body.industry_slug}

@router.put("/tenants/{tid}/quotas")
def set_quotas(tid: str, body: schemas.QuotaSet, p=Depends(deps.SUPER), c=Depends(deps.conn)):
    vals = {k: v for k, v in body.model_dump().items() if v is not None}
    if not vals: raise HTTPException(422, "nothing to change")
    with session.tenant_tx(c, tid, "SUPER_ADMIN") as t:
        n = t.execute(f"UPDATE tenant_quotas SET {', '.join(f'{k} = %s' for k in vals)} WHERE tenant_id = %s", (*vals.values(), tid)).rowcount
        if not n: raise HTTPException(404, "tenant not found")
        _audit(t, tid, p.user_id, "tenant.quotas", vals)
    return {"tenant_id": tid, **vals}

@router.get("/connectors")
def connector_health(p=Depends(deps.SUPER), c=Depends(deps.conn)):
    with session.platform_tx(c) as t:
        h = {r["connector_name"]: r for r in t.execute("SELECT * FROM connector_health_24h()")}
    return [{"name": n, "pool": v[0], "missing_credentials": source_registry.missing_credentials(n),
             **{k: int(h.get(n, {}).get(k, 0)) for k in ("runs", "done", "failed", "blocked", "rate_limited")}}
            for n, v in source_registry.REGISTRY.items()]
