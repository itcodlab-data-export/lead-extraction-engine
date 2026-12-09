"""Seed a fresh PostgreSQL 16 QA database for the Milestone 3 Playwright run (fake people only: example.com, +1555...).
Writes connection details + test logins to a 0600 file OUTSIDE the repo; nothing is printed.
Usage: SIGNAL_TESTS=1 python tests/signal/qa_seed.py /tmp/signal_qa.json"""
import datetime as dt, json, os, secrets, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.abspath(os.path.join(HERE, "..", ".."))]
for k in ("CONTACT_LOCK_HMAC_KEY", "ERASURE_HMAC_KEY"): os.environ.setdefault(k, secrets.token_hex(32))
import harness, sigkit as K, apikit  # noqa: E402
from signal_platform.db import session, settle, state_machine as sm  # noqa: E402

PEOPLE = [("Avery Stone", "Head of Growth"), ("Maya Patel", "CMO"), ("Jordan Lee", "VP Sales"), ("Priya Nair", "Founder"),
          ("Sam Rivera", "Performance Marketing Lead"), ("Elena Park", "CTO"), ("Noah Kim", "Brand Manager"), ("Lucas Brown", "COO")]

def main(out):
    h = harness.Harness(); h.setup()
    plat, _ = h.new_tenant("other")
    tid, ind = h.new_tenant("saas_b2b", credits_amount=1200)
    with h.app() as c, session.tenant_tx(c, tid, "SUPER_ADMIN") as t:
        t.execute("UPDATE tenants SET name = 'Northwind Growth' WHERE id = %s", (tid,))
    pw = {r: secrets.token_urlsafe(16) for r in ("admin", "member", "super")}
    users = {"admin": (tid, "TENANT_ADMIN"), "member": (tid, "MEMBER"), "super": (plat, "SUPER_ADMIN")}
    from signal_platform.security import jwt_auth
    for name, (ten, role) in users.items():
        with h.app() as c, session.tenant_tx(c, ten, "SUPER_ADMIN") as t:
            t.execute("INSERT INTO users (tenant_id, login, role, password_hash) VALUES (%s, %s, %s, %s)",
                      (ten, f"qa-{name}", role, jwt_auth.hash_password(pw[name])))
    apikit.enable(h, tid, "hiring", "ats", "shopify_reviews", "launches")
    for name, n in (("Performance marketers US", 6), ("Shopify brands with broken pixel", 4)):
        cid, tok, hold = K.campaign(h, tid, ind, reserve=40, name=name, recipe='{"connectors": ["hiring", "ats"]}')
        with h.app() as c:
            for i in range(n):
                full, role = PEOPLE[(i + n) % len(PEOPLE)]
                dom = f"{full.split()[1].lower()}{i}-{n}.example.com"
                settle.settle_accepted_item_atomic(c, tid, cid, tok, hold, "hiring", f"{name}-{i}", f"c{i}", K.cand(
                    full_name=full, role_title=role, company_name=f"{full.split()[1]} Labs", company_domain=dom,
                    email=f"{full.split()[0].lower()}@{dom}", signal_occurred_at=K.NOW() - dt.timedelta(days=i % 5)))
            settle.settle_rejected_item_atomic(c, tid, cid, tok, "ats", f"{name}-r", "r1", "INDUSTRY_LOCKED")
            settle.settle_dlq_item_atomic(c, tid, cid, tok, "ats", f"{name}-d", "d1", "PARSE_ERROR", {"note": "bad html"})
    with h.app() as c, session.tenant_tx(c, tid) as t:
        sm.transition(t, cid, tok, "RUNNING", "PAUSE_REQUESTED")
        t.execute("INSERT INTO tenant_blocklist (tenant_id, category, match_type, value) VALUES (%s,'COMPETITOR','DOMAIN','rival.example.com')", (tid,))
        t.execute("INSERT INTO dev_incidents (severity, code, message, sig_ids) VALUES ('WARN','QA_SEED','Seeded QA incident for console view', '{SIG-30}')")
    info = {"keys": {k: os.environ[k] for k in ("CONTACT_LOCK_HMAC_KEY", "ERASURE_HMAC_KEY")}, "app_dsn": h.app_dsn, "db": h.dbname, "tenant": tid, "platform": plat,
            "logins": {k: {"tenant_id": users[k][0], "login": f"qa-{k}", "password": pw[k]} for k in users}}
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh: json.dump(info, fh)

if __name__ == "__main__":
    main(sys.argv[1])
