"""QA auditor (Slice S3): re-checks saved leads that have not been audited yet (qa_checked_at IS NULL) and marks each one
passed / review / scrap with a short fixed reason. Scrap by the broker / portal rules feeds the learning loop (the lead's public handle
for B2C, its company domain for B2B), so the same source is skipped by discovery once it has been seen twice.

Runs after every campaign (runner), from POST /v1/qa/audit, or headless: `python -m signal_platform.runtime.qa_auditor_worker`
(SIGNAL_DSN + SIGNAL_QA_TENANT_ID). It reads and writes only the tenant's own rows (RLS) and logs counts only."""
import logging, os, sys
from urllib.parse import urlsplit
from signal_platform.db import session
from signal_platform.runtime import qa_learning as ql
from signal_platform.adapters import b2b_niche as niche
from signal_platform.connectors.b2c_public_intent import lexicon as lx, platforms
from signal_platform.packs import registry

log = logging.getLogger("signal.qa")
BATCH = 200
SCORE_FLOOR = 60

def _host(url):
    try:
        return (urlsplit(url or "").hostname or "").removeprefix("www.")
    except ValueError:
        return ""

def off_industry(row, icp):
    """B2B only: the lead is not in the campaign's niche. Checked on the company's own name + domain + saved evidence, plus the core terms the
    scorer matched on its homepage (`niche_terms`, newer leads). A lead whose evidence only matched a generic modifier (wholesale, distributor)
    or whose name / domain names another industry (chemical, food, spice ...) is off_industry."""
    if not icp: return False
    o = row.get("outreach") or {}
    ident = " ".join(str(x or "") for x in (row.get("company"), (row.get("domain") or "").replace(".", " ").replace("-", " ")))
    brief = registry.apply(dict(icp))
    terms = niche.core_terms(brief)
    if not terms: return False
    if niche.foreign(brief, ident, row.get("domain") or "") and not (niche.hits(terms, ident) or niche.vhit(brief, ident)): return True
    if not ("niche_terms" in o or o.get("matched_terms")): return False      # older lead with no matched terms saved: only the rule above applies
    seen = " ".join(str(x or "") for x in (ident, o.get("evidence_snippet"), o.get("pain_or_achievement"),
                                          " ".join(o.get("niche_terms") or []), " ".join(o.get("matched_terms") or [])))
    return not niche.matches(brief, seen)

def verdict(row, pf, portals=(), icp=None):
    """(status, reason, learn) for one lead row: status passed / review / scrap; learn = (kind, value) to record, or None. `icp` (the
    campaign brief) switches on the B2B off_industry check."""
    o = row.get("outreach") or {}
    public = bool(o.get("platform"))
    dom, handle = (None if public else row.get("domain")), o.get("public_handle")
    text = " ".join(str(o.get(k) or "") for k in ("buyer_quote", "evidence_snippet", "pain_or_achievement"))
    hit = ql.blocked(pf, dom, handle, text)
    if hit: return "scrap", f"learned_{hit}", None
    host = _host(o.get("source_url"))
    if host and any(host == d or host.endswith("." + d) for d in tuple(lx.PORTALS) + tuple(portals)):
        return "scrap", "portal", ("domain", dom) if dom else None
    if public:
        quote = str(o.get("buyer_quote") or o.get("evidence_snippet") or "")
        url = str(o.get("source_url") or "")
        if platforms.video_page(url): return "scrap", "video_page", None
        buyer = lx.BUYER_COMMENT.search(quote) or lx.BUYER_ASK.search(quote)
        if lx.BROKER_COMMENT.search(quote) or (not buyer and any(p.search(quote) for p in lx.SELLER)):
            return "scrap", "broker", ("handle", handle) if handle else None
        if not url: return "review", "no_source", None
    elif off_industry(row, icp):
        return "scrap", "off_industry", None
    elif not (row.get("email") or row.get("phone")):
        return "review", "no_contact", None
    if row.get("lead_score") is not None and row["lead_score"] < SCORE_FLOOR: return "review", "low_score", None
    return "passed", "ok", None

def audit(conn, tid, limit=BATCH, redis=None, campaign=None, recheck=False):
    """Audit up to `limit` unchecked leads of one tenant (optionally only one campaign's). `recheck` re-audits B2B leads already marked
    passed (rules got stricter, e.g. off_industry); it never un-scraps a lead. Returns counts only."""
    out = {"checked": 0, "passed": 0, "review": 0, "scrap": 0, "learned": 0, "activated": 0}
    with session.tenant_tx(conn, tid, "SYSTEM") as t:
        pats, pf = ql.load(t, tid)
        q = """SELECT ct.id, ct.email_norm AS email, ct.phone_e164 AS phone, ct.outreach, ct.lead_score, co.root_domain AS domain, co.name AS company,
                      (SELECT cm.icp FROM campaign_deliveries cd JOIN campaigns cm ON cm.id = cd.campaign_id
                       WHERE cd.contact_id = ct.id ORDER BY cd.delivered_at DESC LIMIT 1) AS icp
               FROM contacts ct LEFT JOIN companies co ON co.id = ct.company_id
               WHERE NOT ct.is_erased AND """ + ("""ct.qa_status = 'passed' AND ct.company_id IS NOT NULL AND NOT (COALESCE(ct.outreach, '{}'::jsonb) ? 'platform')"""
                                                 if recheck else "ct.qa_checked_at IS NULL")
        args = []
        if campaign:
            q += " AND EXISTS (SELECT 1 FROM campaign_deliveries cd WHERE cd.contact_id = ct.id AND cd.campaign_id = %s)"; args.append(campaign)
        rows = t.execute(q + " ORDER BY ct.created_at LIMIT %s FOR UPDATE OF ct SKIP LOCKED", [*args, limit]).fetchall()
        for r in rows:
            st, why, learn = verdict(r, pf, icp=r.get("icp"))
            t.execute("UPDATE contacts SET qa_status = %s, qa_reason = %s, qa_checked_at = now() WHERE id = %s", (st, why, r["id"]))
            out["checked"] += 1; out[st] += 1
            if learn:
                got = ql.record(t, tid, *learn, source="auditor")
                if got:
                    out["learned"] += 1; out["activated"] += got[1] == "auto_active"
                    if got[1] == "auto_active": pats, pf = ql.load(t, tid)
        if out["activated"]: ql.sync_redis(redis, tid, pats)
    log.warning("qa audit: checked=%d passed=%d review=%d scrap=%d learned=%d activated=%d", out["checked"], out["passed"], out["review"],
                out["scrap"], out["learned"], out["activated"])
    return out

def main(argv=None):
    import psycopg
    from psycopg.rows import dict_row
    dsn, tid = os.environ.get("SIGNAL_DSN"), os.environ.get("SIGNAL_QA_TENANT_ID")
    if not dsn or not tid:
        print("set SIGNAL_DSN and SIGNAL_QA_TENANT_ID", file=sys.stderr); return 2
    total = 0
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        while True:
            n = audit(conn, tid)["checked"]; total += n
            if n < BATCH: break
    print(f"audited {total}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
