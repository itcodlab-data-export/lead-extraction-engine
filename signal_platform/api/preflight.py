"""Pre-flight validator (SIG-05): credits, quotas, recipe (connectors) and credentials are checked BEFORE a campaign is
created, and every failure is reported together so the user can fix all of them at once."""
from signal_platform.security import source_registry
from signal_platform.packs import registry
from signal_platform.connectors.b2c_public_intent import containers

def check(c, tenant_id, body):
    """Inside a tenant transaction. Returns a list of problems (empty = ok). No writes."""
    problems = []
    bal = c.execute("SELECT balance, reserved_credits FROM tenant_credit_balances WHERE tenant_id = %s", (tenant_id,)).fetchone()
    q = c.execute("SELECT * FROM tenant_quotas WHERE tenant_id = %s", (tenant_id,)).fetchone()
    if not bal or not q: return ["tenant not provisioned"]
    if bal["balance"] - bal["reserved_credits"] < body.credits: problems.append("insufficient credits")
    used = c.execute("""SELECT COALESCE(sum(amount), 0) AS s FROM credit_ledger WHERE tenant_id = %s AND entry_type = 'RESERVE'
                        AND created_at >= date_trunc('day', now(), 'UTC')""", (tenant_id,)).fetchone()["s"]
    if used + body.credits > q["daily_credit_cap"]: problems.append("daily credit cap reached")
    active = c.execute("SELECT count(DISTINCT campaign_id) AS n FROM credit_holds WHERE tenant_id = %s AND status = 'ACTIVE'",
                       (tenant_id,)).fetchone()["n"]
    if active >= q["max_concurrent_campaigns"]: problems.append("max concurrent campaigns reached")
    if len(set(body.connectors)) != len(body.connectors): problems.append("duplicate connectors")
    if not registry.valid(getattr(body, "industry_pack", None), getattr(body, "sub_niche", None)): problems.append("unknown industry pack / sub-niche")
    bad = [u for u in getattr(body, "container_urls", None) or [] if not containers.kind(u)]
    if bad: problems.append(f"{len(bad)} container URL(s) are not a public YouTube video, Reddit thread or Telegram t.me link")
    for name in body.connectors:
        if name not in source_registry.REGISTRY:
            problems.append(f"unknown connector: {name}"); continue
        miss = source_registry.missing_credentials(name)
        if miss: problems.append(f"connector {name} needs credentials: {', '.join(miss)}")
        row = c.execute("SELECT enabled FROM source_permissions WHERE tenant_id = %s AND connector_name = %s", (tenant_id, name)).fetchone()
        if (row["enabled"] if row else name in source_registry.DEFAULT_ON) is not True: problems.append(f"connector {name} not enabled for this workspace")
    return problems
