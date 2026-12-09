"""Isolated BYO mail vault (SIG-21). The SMTP secret is Fernet-encrypted with SIGNAL_VAULT_KEY and stored write-only:
the runtime role has no SELECT on the ciphertext column, so no API path can ever return it. Live SPF / DKIM / DMARC check via
DNS. This module never sends mail and never touches the frozen lead-sending-engine."""
import json, os
from cryptography.fernet import Fernet
from signal_platform.db import session, hmac_keys

class VaultKeyMissing(RuntimeError):
    """SIGNAL_VAULT_KEY not configured (fail closed)."""

def _fernet():
    k = os.environ.get("SIGNAL_VAULT_KEY", "")
    if not k: raise VaultKeyMissing("SIGNAL_VAULT_KEY not set")
    return Fernet(k.encode())

def dns_check(domain, txt, dkim_selectors=("default", "google", "selector1", "selector2", "k1", "mail")):
    """txt(name) -> list[str] of TXT records (dnspython in production, a fake in tests)."""
    def has(name, prefix):
        try: return any(r.lower().startswith(prefix) for r in txt(name))
        except Exception: return False
    dkim = next((s for s in dkim_selectors if has(f"{s}._domainkey.{domain}", "v=dkim1")), None)
    return {"spf": has(domain, "v=spf1"), "dmarc": has(f"_dmarc.{domain}", "v=dmarc1"), "dkim": bool(dkim), "dkim_selector": dkim}

def dns_txt(name):
    import dns.resolver
    return [b"".join(r.strings).decode() for r in dns.resolver.resolve(name, "TXT", lifetime=5)]

def store(conn, tid, host, port, username, secret, from_domain, txt=dns_txt):
    """Encrypt + save (upsert). Returns the public part only (never the secret)."""
    token = _fernet().encrypt(secret.encode())
    domain = hmac_keys.norm_domain(from_domain)
    check = dns_check(domain, txt)
    with session.tenant_tx(conn, tid, "TENANT_ADMIN") as c:
        vals = (host, port, username, token, domain, json.dumps(check), tid)
        n = c.execute("""UPDATE mail_vault SET smtp_host = %s, smtp_port = %s, username = %s, secret_ciphertext = %s, from_domain = %s,
                         dns_check = %s::jsonb, updated_at = now() WHERE tenant_id = %s""", vals).rowcount   # no upsert: EXCLUDED would need SELECT
        if not n:
            c.execute("""INSERT INTO mail_vault (smtp_host, smtp_port, username, secret_ciphertext, from_domain, dns_check, tenant_id)
                         VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)""", vals)
        return c.execute("""SELECT smtp_host, smtp_port, username, from_domain, dns_check, updated_at FROM mail_vault""").fetchone()
