"""Explicit transaction wrapper on the runtime role. Tenant context is ALWAYS transaction-local (SET LOCAL),
so a pooled connection can never carry one tenant's context into the next transaction (SIG-04)."""
import contextlib, uuid
import psycopg
from psycopg.rows import dict_row

ROLES = {"SUPER_ADMIN", "TENANT_ADMIN", "MEMBER", "SYSTEM"}

def connect(dsn):
    return psycopg.connect(dsn, autocommit=True, row_factory=dict_row)

def _tenant(tenant_id):
    return str(uuid.UUID(str(tenant_id)))     # raises on anything that is not a UUID (no injection)

@contextlib.contextmanager
def tenant_tx(conn, tenant_id, actor_role="MEMBER"):
    """Open a transaction scoped to one tenant. Values are validated, then set with SET LOCAL."""
    t = _tenant(tenant_id)
    if actor_role not in ROLES: raise ValueError("unknown actor role")
    with conn.transaction():
        conn.execute(f"SET LOCAL app.current_tenant_id = '{t}'")
        conn.execute(f"SET LOCAL app.actor_role = '{actor_role}'")
        yield conn

@contextlib.contextmanager
def platform_tx(conn):
    """Transaction with NO tenant context (RLS returns 0 tenant rows). For platform tables/definer functions only."""
    with conn.transaction():
        yield conn

def current_tenant(conn):
    return conn.execute("SELECT NULLIF(current_setting('app.current_tenant_id', true), '') AS t").fetchone()["t"]
