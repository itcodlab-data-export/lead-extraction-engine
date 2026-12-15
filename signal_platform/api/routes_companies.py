"""Client companies (012): the businesses campaigns work FOR. Tenant-scoped CRUD + per-company stats. A company is a hard dedup
scope: one lead is delivered to it at most once across all of its campaigns and waves; other companies are separate scopes."""
from fastapi import APIRouter, Depends, HTTPException
from signal_platform.api import deps, schemas
from signal_platform.db import session, journal

router = APIRouter(prefix="/v1/companies")
COLS = "cc.id, cc.name, cc.industry, cc.primary_city, cc.notes, cc.status, cc.created_at, cc.updated_at"
STATS = """(SELECT count(DISTINCT d.contact_id) FROM campaign_deliveries d JOIN contacts ct ON ct.id = d.contact_id
             WHERE d.client_company_id = cc.id AND NOT ct.is_erased AND ct.qa_status IS DISTINCT FROM 'scrap') AS net_new_verified_leads,
           (SELECT count(*) FROM campaigns k WHERE k.client_company_id = cc.id
             AND k.state IN ('CREATED','VALIDATING','RESERVED','QUEUED','RUNNING','PAUSE_REQUESTED','PAUSED','FINALIZING')) AS active_campaigns,
           (SELECT count(*) FROM campaigns k WHERE k.client_company_id = cc.id) AS campaigns_total,
           (SELECT COALESCE(sum(k.company_duplicates_blocked), 0)::int FROM campaigns k WHERE k.client_company_id = cc.id) AS duplicates_blocked"""

def _one(t, coid):
    row = t.execute(f"SELECT {COLS}, {STATS} FROM client_companies cc WHERE cc.id::text = %s", (coid.lower(),)).fetchone()
    if not row: raise HTTPException(404, "company not found")
    return row

@router.get("")
def list_(status: str = "active", p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    if status not in ("active", "archived", "all"): raise HTTPException(422, "bad status")
    where, args = ("", []) if status == "all" else (" WHERE cc.status = %s", [status])
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        return t.execute(f"SELECT {COLS}, {STATS} FROM client_companies cc{where} ORDER BY cc.name", args).fetchall()

@router.post("", status_code=201)
def create(body: schemas.CompanyCreate, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        if t.execute("SELECT 1 FROM client_companies WHERE name = %s", (body.name,)).fetchone():
            raise HTTPException(409, "a company with this name already exists")
        row = t.execute("""INSERT INTO client_companies (tenant_id, name, industry, primary_city, notes) VALUES (%s, %s, %s, %s, %s)
                           RETURNING id""", (p.tenant_id, body.name, body.industry, body.primary_city, body.notes)).fetchone()
        journal.emit_event(t, p.tenant_id, "company.created", {"has_notes": bool(body.notes)})
        return _one(t, str(row["id"]))

@router.get("/{coid}")
def get(coid: str, p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        return _one(t, coid)

@router.patch("/{coid}")
def patch(coid: str, body: schemas.CompanyPatch, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    sets = {k: v for k, v in body.model_dump(exclude_unset=True).items()}
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        _one(t, coid)
        if sets.get("name") and t.execute("SELECT 1 FROM client_companies WHERE name = %s AND id::text <> %s",
                                          (sets["name"], coid.lower())).fetchone():
            raise HTTPException(409, "a company with this name already exists")
        if sets:
            cols = ", ".join(f"{k} = %s" for k in sets)
            t.execute(f"UPDATE client_companies SET {cols}, updated_at = now() WHERE id::text = %s", (*sets.values(), coid.lower()))
            journal.emit_event(t, p.tenant_id, "company.updated", {"fields": sorted(sets)})
        return _one(t, coid)

@router.delete("/{coid}")
def archive(coid: str, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    """Archive, never delete: its dedup history must keep blocking repeats if it is restored."""
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        _one(t, coid)
        t.execute("UPDATE client_companies SET status = 'archived', updated_at = now() WHERE id::text = %s", (coid.lower(),))
        journal.emit_event(t, p.tenant_id, "company.archived", {})
        return _one(t, coid)
