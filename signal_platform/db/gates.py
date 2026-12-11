"""Pre-lock gates 1-5 of the accepted-item settlement (SIG-39). Each returns a rejection code or None.
Order: Origin -> Global suppression / erasure tombstone -> Tenant blocklist -> Suppressed domain (M18) -> Geo & freshness -> Cross-industry velocity."""
import datetime as dt
from signal_platform.db import hmac_keys

PUBLIC = "PUBLIC_SIGNAL"

def origin(cand, ids):
    if cand.get("origin_class") != PUBLIC: return "ORIGIN"
    if not ids: return "NO_IDENTIFIER"
    return None

def suppression(c, tid, ids):
    locks = hmac_keys.lock_hmacs(ids)
    if c.execute("SELECT 1 FROM global_suppression WHERE id_hmac = ANY(%s) LIMIT 1", (locks,)).fetchone(): return "SUPPRESSED"
    era = hmac_keys.erasure_hmacs(ids)
    if c.execute("SELECT 1 FROM erasure_tombstones WHERE tenant_id = %s AND hmac_digest = ANY(%s) LIMIT 1", (tid, era)).fetchone():
        return "ERASED"
    return None

def blocklist(c, tid, cand, ids):
    doms = {hmac_keys.norm_domain(cand.get("company_domain"))}
    vals = dict(ids)
    if vals.get("EMAIL"): doms.add(vals["EMAIL"].split("@")[1])
    doms.discard(None)
    hm = [hmac_keys.lock_hmac(k, v) for k, v in ids if k in ("EMAIL", "PHONE")]
    hit = c.execute("""SELECT 1 FROM tenant_blocklist WHERE tenant_id = %s AND
                       ((match_type = 'DOMAIN' AND value = ANY(%s)) OR (match_type IN ('EMAIL_HMAC','PHONE_HMAC') AND value = ANY(%s)))
                       LIMIT 1""", (tid, sorted(doms), hm)).fetchone()
    if hit: return "BLOCKLISTED"
    nmb = c.execute("""SELECT 1 FROM contacts WHERE tenant_id = %s AND not_my_buyer AND NOT is_erased AND
                       (email_norm = %s OR phone_e164 = %s OR profile_url = %s) LIMIT 1""",
                    (tid, vals.get("EMAIL"), vals.get("PHONE"), vals.get("PROFILE"))).fetchone()
    return "NOT_MY_BUYER" if nmb else None

def suffixes(domain):
    """a.b.example.in -> [a.b.example.in, b.example.in, example.in]: a suppressed parent domain also covers its subdomains."""
    d = hmac_keys.norm_domain(domain)
    if not d or "." not in d: return []
    parts = d.split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]

def suppressed_domain(c, tid, cand, ids):
    """Tenant-marked junk domains (POST /v1/suppressions). Checks the company domain and the email's domain."""
    email = dict(ids).get("EMAIL")
    doms = sorted({s for d in (cand.get("company_domain"), email.split("@")[1] if email else None) for s in suffixes(d)})
    if not doms: return None
    hit = c.execute("SELECT 1 FROM suppressed_domains WHERE tenant_id = %s AND domain = ANY(%s) LIMIT 1", (tid, doms)).fetchone()
    return "SUPPRESSED_DOMAIN" if hit else None

def geo_freshness(camp, cand, now=None):
    for k in ("country_code", "state_slug", "city_slug"):
        if camp.get(k) and (cand.get(k) or "").strip() != camp[k]: return "GEO"
    occurred = cand.get("signal_occurred_at")
    if occurred is None: return "STALE_SIGNAL"
    now = now or dt.datetime.now(dt.timezone.utc)
    if occurred < now - dt.timedelta(days=camp["max_signal_age_days"]): return "STALE_SIGNAL"
    if occurred > now + dt.timedelta(days=1): return "FUTURE_SIGNAL"
    return None

def velocity(c, tid, camp, ids):
    r = c.execute("SELECT check_cross_industry_velocity(%s, %s::smallint, %s) AS r",
                  (tid, camp["industry_id"], hmac_keys.lock_hmacs(ids))).fetchone()["r"]
    return None if r == "OK" else r

def pre_lock(c, tid, camp, cand, ids):
    return (origin(cand, ids) or suppression(c, tid, ids) or blocklist(c, tid, cand, ids) or suppressed_domain(c, tid, cand, ids)
            or geo_freshness(camp, cand) or velocity(c, tid, camp, ids))
