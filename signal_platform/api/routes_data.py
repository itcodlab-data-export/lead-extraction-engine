"""Exports (CSV / Excel / Sheets sync), the tenant blocklist (SIG-19, SIG-20) and suppressed domains (M18)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from signal_platform.api import deps, schemas
from signal_platform.api.routes_leads import Filters
from signal_platform.adapters import exporter
from signal_platform.db import session, hmac_keys, journal
from signal_platform.runtime import outbox

router = APIRouter(prefix="/v1")

def _export_rows(t, f):
    where, args = f.sql()
    return exporter.rows(t, where=where, args=args)

@router.get("/exports/leads.csv")
def export_csv(f: Filters = Depends(), p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t: data = _export_rows(t, f)
    return Response(exporter.to_csv(data), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=leads.csv"})

@router.get("/exports/leads.xlsx")
def export_xlsx(f: Filters = Depends(), p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t: data = _export_rows(t, f)
    return Response(exporter.to_xlsx(data), headers={"Content-Disposition": "attachment; filename=leads.xlsx"},
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@router.post("/exports/sheets", status_code=202)
def export_sheets(request: Request, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        oid = journal.enqueue(t, p.tenant_id, "sheets.sync", {"requested_by": p.user_id})
    r = getattr(request.app.state, "redis", None)
    if r is not None: outbox.wake(r)
    return {"queued": oid}

@router.get("/blocklist")
def blocklist(p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        return t.execute("SELECT id, category, match_type, CASE WHEN match_type = 'DOMAIN' THEN value ELSE 'hashed' END AS value, "
                         "created_at FROM tenant_blocklist ORDER BY created_at DESC").fetchall()

@router.post("/blocklist", status_code=201)
def block(body: schemas.BlockCreate, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    if body.kind == "DOMAIN":
        mt, val = "DOMAIN", hmac_keys.norm_domain(body.value)
    elif body.kind == "EMAIL":
        mt, val = "EMAIL_HMAC", hmac_keys.norm_email(body.value) and hmac_keys.lock_hmac("EMAIL", hmac_keys.norm_email(body.value))
    else:
        mt, val = "PHONE_HMAC", hmac_keys.norm_phone(body.value) and hmac_keys.lock_hmac("PHONE", hmac_keys.norm_phone(body.value))
    if not val: raise HTTPException(422, "value is not a valid domain / email / E.164 phone")
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        row = t.execute("""INSERT INTO tenant_blocklist (tenant_id, category, match_type, value) VALUES (%s, %s, %s, %s)
                           ON CONFLICT (tenant_id, match_type, value) DO UPDATE SET category = EXCLUDED.category RETURNING id""",
                        (p.tenant_id, body.category, mt, val)).fetchone()
    return {"id": row["id"], "match_type": mt}

@router.delete("/blocklist/{bid}")
def unblock(bid: int, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        n = t.execute("DELETE FROM tenant_blocklist WHERE id = %s", (bid,)).rowcount
    if not n: raise HTTPException(404, "not found")
    return {"deleted": bid}

# ---- M18: suppressed domains (tenant-marked junk; discovery skips them, settlement rejects them as SUPPRESSED_DOMAIN) ----
DOMAIN_RE = __import__("re").compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")

@router.get("/suppressions")
def suppressions(p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        return t.execute("SELECT id, domain, reason, created_at FROM suppressed_domains ORDER BY created_at DESC, id DESC").fetchall()

@router.post("/suppressions", status_code=201)
def suppress(body: schemas.SuppressionCreate, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    d = hmac_keys.norm_domain(body.domain)
    if not d or "." not in d or not DOMAIN_RE.match(d): raise HTTPException(422, "domain is not a valid domain")
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        row = t.execute("""INSERT INTO suppressed_domains (tenant_id, domain, reason) VALUES (%s, %s, %s)
                           ON CONFLICT (tenant_id, domain) DO UPDATE SET reason = EXCLUDED.reason RETURNING id, domain, reason, created_at""",
                        (p.tenant_id, d, body.reason)).fetchone()
    return row

@router.delete("/suppressions/{sid}")
def unsuppress(sid: int, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        n = t.execute("DELETE FROM suppressed_domains WHERE id = %s", (sid,)).rowcount
    if not n: raise HTTPException(404, "not found")
    return {"deleted": sid}
