"""QA learning loop (Slice S3). A pattern is one thing that keeps producing junk leads for a tenant: a company `domain`, a public
`handle` that keeps posting seller ads, or a short `phrase` a person typed when marking a lead Scrap. The auditor adds candidates; a
pattern goes `auto_active` at 2 hits, or at once when a person marks a lead Scrap. Active patterns are skipped by discovery (domains go
into the runner's skip set) and rejected before settlement (`blocked`).

The Redis prefilter mirror holds only SHA-256 digests of domains and handles (never the values) plus the person-typed phrases, under
`sig:qa:{tenant}` for 7 days; the database stays the source of truth and the mirror is rebuilt from it on every sync."""
import hashlib, json, re
from signal_platform.db import hmac_keys
from signal_platform.connectors.b2c_public_intent import platforms

KINDS = ("domain", "handle", "phrase")
AUTO_AT = 2
TTL = 7 * 24 * 3600
REASONS = ("broker", "seller_ad", "portal", "off_geo", "not_a_buyer", "duplicate", "spam", "other")
SHARED_HOSTS = frozenset(h for h, _ in platforms.HOSTS) | {"facebook.com", "instagram.com", "linkedin.com", "google.com", "medium.com"}
ANON = {platforms.ANON.lower(), "public author", "public thread author"}

def _k(tid): return f"sig:qa:{tid}"
def digest(v): return hashlib.sha256(v.encode("utf-8")).hexdigest()

def norm(kind, value):
    """Normalised pattern or None. Domains: registrable host, never a shared platform (reddit, youtube, ...). Handles: lower-case,
    no leading @, not the anonymous placeholder. Phrases: 4-60 chars of letters / digits / spaces."""
    v = str(value or "").strip().lower()
    if kind == "domain":
        d = hmac_keys.norm_domain(v)
        return d if d and "." in d and 3 <= len(d) <= 80 and not any(d == s or d.endswith("." + s) for s in SHARED_HOSTS) else None
    if kind == "handle":
        h = re.sub(r"\s+", " ", v.lstrip("@"))
        return h if 3 <= len(h) <= 80 and h not in ANON else None
    if kind == "phrase":
        p = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ऀ-ॿ ]+", " ", v)).strip()
        return p if 4 <= len(p) <= 60 else None
    return None

def record(t, tid, kind, value, source="auditor"):
    """Upsert one pattern hit. Returns (pattern, status) or None when the value is not a usable pattern."""
    p = norm(kind, value)
    if not p: return None
    manual = source == "manual"
    r = t.execute("""INSERT INTO qa_learned_patterns (tenant_id, kind, pattern, source, status)
                     VALUES (%s, %s, %s, %s, %s)
                     ON CONFLICT (tenant_id, kind, pattern) DO UPDATE SET
                       hit_count = qa_learned_patterns.hit_count + 1,
                       source = CASE WHEN EXCLUDED.source = 'manual' THEN 'manual' ELSE qa_learned_patterns.source END,
                       status = CASE WHEN qa_learned_patterns.status = 'disabled' THEN 'disabled'
                                     WHEN EXCLUDED.source = 'manual' OR qa_learned_patterns.hit_count + 1 >= %s THEN 'auto_active'
                                     ELSE qa_learned_patterns.status END,
                       updated_at = now()
                     RETURNING pattern, status""",
                  (tid, kind, p, "manual" if manual else "auditor", "auto_active" if manual else "candidate", AUTO_AT)).fetchone()
    return r["pattern"], r["status"]

def active(t):
    """{'domain': set, 'handle': set, 'phrase': list} of the tenant's auto_active patterns (RLS-scoped transaction)."""
    out = {"domain": set(), "handle": set(), "phrase": []}
    for r in t.execute("SELECT kind, pattern FROM qa_learned_patterns WHERE status = 'auto_active' ORDER BY id").fetchall():
        (out[r["kind"]].add if r["kind"] != "phrase" else out[r["kind"]].append)(r["pattern"])
    return out

def prefilter(pats):
    """The matcher form: digests for domains and handles, phrases as typed."""
    return {"domain": {digest(d) for d in pats["domain"]}, "handle": {digest(h) for h in pats["handle"]}, "phrase": list(pats["phrase"])}

def sync_redis(r, tid, pats):
    """Write the prefilter mirror. Redis down / absent never breaks anything."""
    if r is None: return False
    pf = prefilter(pats)
    try:
        r.set(_k(tid), json.dumps({"domain": sorted(pf["domain"]), "handle": sorted(pf["handle"]), "phrase": pf["phrase"]}), ex=TTL)
        return True
    except Exception:
        return False

def read_redis(r, tid):
    if r is None: return None
    try:
        raw = r.get(_k(tid))
    except Exception:
        return None
    if not raw: return None
    d = json.loads(raw)
    return {"domain": set(d.get("domain") or ()), "handle": set(d.get("handle") or ()), "phrase": list(d.get("phrase") or ())}

def load(t, tid, r=None):
    """(patterns, prefilter): from the database (truth), and refresh the Redis mirror."""
    pats = active(t)
    sync_redis(r, tid, pats)
    return pats, prefilter(pats)

def _domains(*vals):
    out = set()
    for v in vals:
        d = hmac_keys.norm_domain(str(v or "").split("@")[-1]) if v else None
        if d and "." in d:
            parts = d.split(".")
            out |= {".".join(parts[i:]) for i in range(len(parts) - 1)}
    return out

def blocked(pf, domain=None, handle=None, text=""):
    """'domain' | 'handle' | 'phrase' when a learned pattern matches, else None. `pf` is a prefilter (digests + phrases)."""
    if not pf: return None
    if any(digest(d) in pf["domain"] for d in _domains(domain)): return "domain"
    h = norm("handle", handle) if handle else None
    if h and digest(h) in pf["handle"]: return "handle"
    low = f" {norm('phrase', text) or ''} "
    if any(f" {p} " in low for p in pf["phrase"]): return "phrase"
    return None

def signal_parts(sig):
    """(domain, handle, text) of a connector signal dict, for `blocked` before settlement."""
    c, o = sig.get("contact") or {}, sig.get("outreach") or {}
    dom = c.get("website") or c.get("email") or sig.get("domain_hint")
    dom = None if o.get("platform") else dom                                  # public-thread leads live on shared platforms
    text = " ".join(str(x or "") for x in (o.get("buyer_quote"), o.get("evidence_snippet"), sig.get("signal"), sig.get("evidence")))
    return dom, o.get("public_handle"), text
