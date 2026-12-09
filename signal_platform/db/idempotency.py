"""Idempotency keys (SIG-23): first call stores its response; replays with the same (tenant, scope, key) get it back."""
import json

def run_once(c, tenant_id, scope, key, fn):
    """Inside a tenant transaction: returns (response, replayed). Concurrent duplicates serialize on the unique key."""
    c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"idem:{tenant_id}:{scope}:{key}",))
    row = c.execute("SELECT response FROM idempotency_keys WHERE tenant_id = %s AND scope = %s AND key = %s",
                    (tenant_id, scope, key)).fetchone()
    if row: return row["response"], True
    resp = fn()
    c.execute("INSERT INTO idempotency_keys (tenant_id, scope, key, response) VALUES (%s, %s, %s, %s::jsonb)",
              (tenant_id, scope, key, json.dumps(resp, default=str)))
    return resp, False
