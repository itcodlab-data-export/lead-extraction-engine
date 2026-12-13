"""QA auditor + learning loop (Slice S3): metrics (counts only), run the auditor now, list / switch learned patterns."""
from fastapi import APIRouter, Depends, HTTPException, Query
from signal_platform.api import deps, schemas
from signal_platform.db import session, journal
from signal_platform.runtime import qa_auditor_worker, qa_learning as ql

router = APIRouter(prefix="/v1/qa")

@router.get("/metrics")
def metrics(p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    """Lead QA counts (passed / review / scrap / unchecked), scrap and review reasons, and learned-pattern counts by kind and status."""
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        st = {r["s"]: r["n"] for r in t.execute("""SELECT COALESCE(qa_status, 'unchecked') AS s, count(*) AS n FROM contacts
                                                  WHERE NOT is_erased GROUP BY 1""").fetchall()}
        why = t.execute("""SELECT qa_status AS s, qa_reason AS r, count(*) AS n FROM contacts WHERE NOT is_erased AND qa_status IN ('scrap', 'review')
                           GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 20""").fetchall()
        pats = t.execute("SELECT kind, status, count(*) AS n, COALESCE(sum(hit_count), 0) AS hits FROM qa_learned_patterns GROUP BY 1, 2").fetchall()
    total = sum(st.values())
    checked = total - st.get("unchecked", 0)
    return {"leads": {k: st.get(k, 0) for k in ("passed", "review", "scrap", "unchecked")}, "total": total,
            "scrap_rate": round(st.get("scrap", 0) / checked, 3) if checked else 0.0,
            "reasons": [{"status": r["s"], "reason": r["r"], "n": r["n"]} for r in why],
            "patterns": {k: {s: next((int(r["n"]) for r in pats if r["kind"] == k and r["status"] == s), 0) for s in ("candidate", "auto_active", "disabled")}
                         for k in ql.KINDS},
            "pattern_hits": int(sum(int(r["hits"]) for r in pats))}

@router.post("/audit")
def audit(limit: int = Query(default=200, ge=1, le=1000), recheck: bool = False, p=Depends(deps.ADMINS), c=Depends(deps.conn),
          r=Depends(deps.redis_client)):
    """Audit unchecked leads now (also runs after every campaign). recheck=true re-audits passed B2B leads against stricter rules."""
    return qa_auditor_worker.audit(c, p.tenant_id, limit=limit, redis=r, recheck=recheck)

@router.get("/patterns")
def patterns(p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        return t.execute("""SELECT id, kind, pattern, hit_count, status, source, updated_at FROM qa_learned_patterns
                            ORDER BY updated_at DESC, id DESC LIMIT 500""").fetchall()

@router.patch("/patterns/{pid}")
def set_pattern(pid: int, body: schemas.PatternUpdate, p=Depends(deps.ADMINS), c=Depends(deps.conn), r=Depends(deps.redis_client)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        row = t.execute("UPDATE qa_learned_patterns SET status = %s, updated_at = now() WHERE id = %s RETURNING id, kind, status",
                        (body.status, pid)).fetchone()
        if not row: raise HTTPException(404, "pattern not found")
        pats = ql.active(t)
        journal.emit_event(t, p.tenant_id, "qa.pattern", {"kind": row["kind"], "status": row["status"]})
    ql.sync_redis(r, p.tenant_id, pats)
    return row
