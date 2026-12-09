"""Cache-first helpers (SIG-29): domain_mx_cache (7-day TTL, zero PII) and master_public_vault (14-day TTL,
PUBLIC_SIGNAL only - the DB trigger rejects PRIVATE_* origins, this module rejects them first)."""
import json
from signal_platform.db import hmac_keys

class PrivateOriginRejected(ValueError):
    """Only PUBLIC_SIGNAL data may enter the shared public vault."""

def mx_get(c, domain, fetch):
    """Return a fresh cached MX row for the domain, or call fetch(domain) -> dict and cache it for 7 days."""
    d = hmac_keys.norm_domain(domain)
    row = c.execute("SELECT has_mx, mx_provider, spf, dmarc FROM domain_mx_cache WHERE domain = %s AND expires_at > now()", (d,)).fetchone()
    if row: return dict(row), True
    v = fetch(d)
    c.execute("""INSERT INTO domain_mx_cache (domain, has_mx, mx_provider, spf, dmarc) VALUES (%s, %s, %s, %s, %s)
                 ON CONFLICT (domain) DO UPDATE SET has_mx = EXCLUDED.has_mx, mx_provider = EXCLUDED.mx_provider, spf = EXCLUDED.spf,
                 dmarc = EXCLUDED.dmarc, fetched_at = now(), expires_at = now() + interval '7 days'""",
              (d, bool(v.get("has_mx")), v.get("mx_provider"), v.get("spf"), v.get("dmarc")))
    return v, False

def vault_key(ids):
    """Vault key = lock HMAC of the strongest identifier (email > phone > profile)."""
    order = {"EMAIL": 0, "PHONE": 1, "PROFILE": 2}
    kind, val = sorted(ids, key=lambda kv: order[kv[0]])[0]
    return hmac_keys.lock_hmac(kind, val)

def vault_get(c, ids, fetch, origin_class="PUBLIC_SIGNAL"):
    """Cache-first public enrichment. Returns (payload, cache_hit)."""
    if origin_class != "PUBLIC_SIGNAL": raise PrivateOriginRejected(origin_class)
    key = vault_key(ids)
    row = c.execute("SELECT payload FROM master_public_vault WHERE id_hmac = %s AND expires_at > now()", (key,)).fetchone()
    if row: return row["payload"], True
    payload = fetch()
    vault_put(c, ids, payload, origin_class)
    return payload, False

def vault_put(c, ids, payload, origin_class):
    if origin_class != "PUBLIC_SIGNAL": raise PrivateOriginRejected(origin_class)
    c.execute("""INSERT INTO master_public_vault (id_hmac, origin_class, payload) VALUES (%s, %s, %s::jsonb)
                 ON CONFLICT (id_hmac) DO UPDATE SET payload = EXCLUDED.payload, origin_class = EXCLUDED.origin_class,
                 fetched_at = now(), expires_at = now() + interval '14 days'""", (vault_key(ids), origin_class, json.dumps(payload)))
