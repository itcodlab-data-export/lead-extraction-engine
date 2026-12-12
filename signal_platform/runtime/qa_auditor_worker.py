"""QA auditor (Slice S3): re-checks saved leads that have not been audited yet (qa_checked_at IS NULL) and marks each one
passed / review / scrap with a short fixed reason. Scrap by the broker / portal rules feeds the learning loop (the lead's public handle
for B2C, its company domain for B2B), so the same source is skipped by discovery once it has been seen twice.

Runs after every campaign (runner), from POST /v1/qa/audit, or headless: `python -m signal_platform.runtime.qa_auditor_worker`
(SIGNAL_DSN + SIGNAL_QA_TENANT_ID). It reads and writes only the tenant's own rows (RLS) and logs counts only."""
import logging, os, sys
from urllib.parse import urlsplit
from signal_platform.db import session
from signal_platform.runtime import qa_learning as ql
from signal_platform.connectors.b2c_public_intent import lexicon as lx, platforms

log = logging.getLogger("signal.qa")
BATCH = 200
SCORE_FLOOR = 60

def _host(url):
    try:
        return (urlsplit(url or "").hostname or "").removeprefix("www.")
    except ValueError:
        return ""

def verdict(row, pf, portals=()):
    """(status, reason, learn) for one lead row: status passed / review / scrap; learn = (kind, value) to record, or None."""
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
    elif not (row.get("email") or row.get("phone")):
        return "review", "no_contact", None
    if row.get("lead_score") is not None and row["lead_score"] < SCORE_FLOOR: return "review", "low_score", None
    return "passed", "ok", None

def audit(conn, tid, limit=BATCH, redis=None, campaign=None):
    """Audit up to `limit` unchecked leads of one tenant (optionally only one campaign's). Returns counts only."""
    out = {"checked": 0, "passed": 0, "review": 0, "scrap": 0, "learned": 0, "activated": 0}
    with session.tenant_tx(conn, tid, "SYSTEM") as t:
        pats, pf = ql.load(t, tid)
        q = """SELECT ct.id, ct.email_norm AS email, ct.phone_e164 AS phone, ct.outreach, ct.lead_score, co.root_domain AS domain
               FROM contacts ct LEFT JOIN companies co ON co.id = ct.company_id
               WHERE ct.qa_checked_at IS NULL AND NOT ct.is_erased"""
        args = []
        if campaign:
            q += " AND EXISTS (SELECT 1 FROM campaign_deliveries cd WHERE cd.contact_id = ct.id AND cd.campaign_id = %s)"; args.append(campaign)
        rows = t.execute(q + " ORDER BY ct.created_at LIMIT %s FOR UPDATE OF ct SKIP LOCKED", [*args, limit]).fetchall()
        for r in rows:
            st, why, learn = verdict(r, pf)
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
