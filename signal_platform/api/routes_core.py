"""Auth token, overview/credits, industries, connector permissions."""
from fastapi import APIRouter, Depends, Header, HTTPException
from signal_platform.api import deps, schemas
from signal_platform.db import session
from signal_platform.runtime import search_status
from signal_platform.security import jwt_auth, runner_token, source_registry

router = APIRouter(prefix="/v1")
SKIP_REASONS = ["INDUSTRY_LOCKED", "COMPANY_LOCKED", "DUPLICATE_SIGNAL", "RESIGNAL_TOO_SOON"]

@router.post("/auth/token")
def token(body: schemas.TokenRequest, c=Depends(deps.conn)):
    try:
        with session.tenant_tx(c, body.tenant_id, "SYSTEM") as t:
            u = t.execute("SELECT id, role, password_hash FROM users WHERE login = %s", (body.login,)).fetchone()
    except ValueError:
        raise HTTPException(401, "invalid credentials") from None
    if not u or not u["password_hash"] or not jwt_auth.check_password(body.password, u["password_hash"]):
        raise HTTPException(401, "invalid credentials")
    return {"access_token": jwt_auth.issue(u["id"], body.tenant_id, u["role"]), "token_type": "bearer", "role": u["role"],
            "expires_in": jwt_auth.session_minutes() * 60}

@router.post("/auth/runner")
def runner_auth(x_signal_runner_token: str | None = Header(default=None), c=Depends(deps.conn)):
    """Headless runner: X-Signal-Runner-Token -> 60-minute JWT for the one configured tenant. Same 401 for every failure."""
    cfg = runner_token.config()
    if cfg is None or not runner_token.matches(x_signal_runner_token): raise HTTPException(401, "invalid runner token")
    tid, (kind, who) = cfg
    with session.tenant_tx(c, tid, "SYSTEM") as t:
        if kind == "login": u = t.execute("SELECT id, role FROM users WHERE login = %s AND tenant_id = %s", (who, tid)).fetchone()
        else: u = t.execute("SELECT id, role FROM users WHERE id = %s AND tenant_id = %s", (who, tid)).fetchone()
    if not u: raise HTTPException(401, "invalid runner token")
    return {"access_token": jwt_auth.issue(u["id"], tid, u["role"], ttl_minutes=runner_token.TTL_MIN, kind="runner"),
            "token_type": "bearer", "role": u["role"], "tenant_id": tid, "expires_in": runner_token.TTL_MIN * 60}

@router.post("/auth/refresh")
def refresh(cred=Depends(deps._bearer), p=Depends(deps.ANY_ROLE)):
    """Swap a valid token for a fresh one so an active dashboard stays signed in (capped at 30 days from the real sign-in)."""
    try:
        tok = jwt_auth.refresh(cred.credentials)
    except jwt_auth.AuthError:
        raise HTTPException(401, "invalid token") from None
    return {"access_token": tok, "token_type": "bearer", "role": p.role, "expires_in": jwt_auth.session_minutes() * 60}

@router.get("/me")
def me(p=Depends(deps.ANY_ROLE)):
    return {"user_id": p.user_id, "tenant_id": p.tenant_id, "role": p.role}

@router.get("/overview")
def overview(p=Depends(deps.ANY_ROLE), c=Depends(deps.conn), r=Depends(deps.redis_client)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        b = t.execute("SELECT balance, reserved_credits FROM tenant_credit_balances WHERE tenant_id = %s", (p.tenant_id,)).fetchone()
        q = t.execute("SELECT * FROM tenant_quotas WHERE tenant_id = %s", (p.tenant_id,)).fetchone()
        ten = t.execute("""SELECT t.name, i.slug AS industry FROM tenants t JOIN industries i ON i.id = t.primary_industry_id
                           WHERE t.id = %s""", (p.tenant_id,)).fetchone()
        act = t.execute("""SELECT count(*) AS n FROM campaigns WHERE state NOT IN ('SUCCEEDED','PARTIAL_SUCCESS','FAILED','CANCELLED')""").fetchone()
        used = t.execute("""SELECT COALESCE(sum(amount), 0) AS s FROM credit_ledger WHERE entry_type = 'CONSUME'
                            AND created_at >= date_trunc('day', now(), 'UTC')""").fetchone()
        skips = t.execute("""SELECT count(*) AS n FROM campaign_events WHERE event_type = 'item.rejected'
                             AND metadata_json->>'reason' = ANY(%s) AND created_at > now() - interval '30 days'""", (SKIP_REASONS,)).fetchone()
    if not b: raise HTTPException(404, "workspace not provisioned")
    return {"workspace": ten["name"] if ten else None, "industry": ten["industry"] if ten else None,
            "credits": {"balance": b["balance"], "reserved": b["reserved_credits"], "available": b["balance"] - b["reserved_credits"]},
            "active_campaigns": act["n"], "zero_credit_skips_30d": skips["n"],
            "quota": {"daily_credit_cap": q["daily_credit_cap"], "consumed_today": used["s"], "daily_lock_quota": q["daily_lock_quota"],
                      "max_concurrent_campaigns": q["max_concurrent_campaigns"], "tier": q["tier"]},
            "search": {"serper": search_status.read(r)}}

@router.get("/industries")
def industries(p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        return t.execute("SELECT id, slug, name FROM industries ORDER BY id").fetchall()

@router.get("/connectors")
def connectors(p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        on = {r["connector_name"]: r["enabled"] for r in t.execute("SELECT connector_name, enabled FROM source_permissions")}
    return [{"name": n, "pool": v[0], "signal": v[2], "enabled": on.get(n, n in source_registry.DEFAULT_ON),
             "missing_credentials": source_registry.missing_credentials(n), "free": n in source_registry.DEFAULT_ON} for n, v in source_registry.REGISTRY.items()]

@router.put("/connectors/{name}")
def toggle(name: str, body: schemas.ConnectorToggle, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    try:
        with session.tenant_tx(c, p.tenant_id, p.role) as t: source_registry.set_permission(t, p.tenant_id, name, body.enabled)
    except source_registry.SourceNotAllowed:
        raise HTTPException(404, "unknown connector") from None
    return {"name": name, "enabled": body.enabled}
