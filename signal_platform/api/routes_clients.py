"""Clients (customer allocation for campaigns). Tenant-scoped CRUD/read only; no cross-tenant visibility (RLS, 007)."""
from fastapi import APIRouter, Depends, HTTPException
from signal_platform.api import deps, schemas
from signal_platform.db import session, journal

router = APIRouter(prefix="/v1/clients")

@router.get("")
def list_(p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        return t.execute("SELECT id, name, offering, created_at FROM clients ORDER BY name").fetchall()

@router.post("", status_code=201)
def create(body: schemas.ClientCreate, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        existing = t.execute("SELECT id, name, offering, created_at FROM clients WHERE name = %s", (body.name,)).fetchone()
        if existing:
            return existing
        row = t.execute("""INSERT INTO clients (tenant_id, name, offering) VALUES (%s, %s, %s)
                            RETURNING id, name, offering, created_at""", (p.tenant_id, body.name, body.offering)).fetchone()
        journal.emit_event(t, p.tenant_id, "client.created", {"has_offering": bool(body.offering)})
        return row

@router.get("/{client_id}")
def get(client_id: str, p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        row = t.execute("SELECT id, name, offering, created_at FROM clients WHERE id = %s", (client_id,)).fetchone()
        if not row: raise HTTPException(404, "client not found")
        return row
