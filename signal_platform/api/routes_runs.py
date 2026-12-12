"""Live run progress (Upstash Redis). Read-only; the web polls ONLY while a run is queued/running (idle = zero requests)."""
from fastapi import APIRouter, Depends, HTTPException
from signal_platform.api import deps
from signal_platform.db import session
from signal_platform.runtime import progress, waves

router = APIRouter(prefix="/v1/runs")
LIVE = ("QUEUED", "VALIDATING", "RESERVED", "RUNNING", "FINALIZING", "PAUSE_REQUESTED")
QUEUED = {"status": "QUEUED", "progress_pct": 0, "current_stage": "Queued", "current_step_detail": "Waiting for a worker", "elapsed_seconds": 0,
          "funnel": dict.fromkeys(progress.FUNNEL, 0), "drop_reasons": dict.fromkeys(progress.DROPS, 0), "events": []}
def _doc(t, redis, tid, cid):
    row = t.execute("SELECT state, (icp->>'target_lead_count') AS target FROM campaigns WHERE id = %s", (cid,)).fetchone()
    if not row: raise HTTPException(404, "run not found")
    doc = progress.read(redis, tid, cid)
    if doc is None:
        f = dict.fromkeys(progress.FUNNEL, 0)
        c = t.execute("""SELECT count(*) FILTER (WHERE status = 'ACCEPTED') AS a, count(*) FILTER (WHERE status = 'REJECTED') AS r
                         FROM source_items WHERE campaign_id = %s""", (cid,)).fetchone()
        f["leads_accepted"], f["leads_rejected"] = c["a"], c["r"]
        drops = dict.fromkeys(progress.DROPS, 0)
        for x in t.execute("SELECT reason_code, count(*) AS n FROM source_items WHERE campaign_id = %s AND status = 'REJECTED' GROUP BY 1", (cid,)).fetchall():
            if x["reason_code"] in progress.REASON: drops[progress.REASON[x["reason_code"]]] += x["n"]
        done = row["state"] in ("SUCCEEDED", "PARTIAL_SUCCESS")
        doc = {**QUEUED, "funnel": f, "drop_reasons": drops, "status": row["state"], "run_id": str(cid), "current_stage": "Completed" if done else "Failed" if row["state"] == "FAILED" else "Queued",
               "progress_pct": 100 if done else 0}
    cp = t.execute("SELECT current_wave, total_waves, accepted_count, stop_reason, provider_state FROM campaign_wave_checkpoints WHERE campaign_id = %s",
                   (cid,)).fetchone()
    if cp:                                       # wave x of y + why it stopped + provider badges (counters only)
        doc = {**doc, "wave": doc.get("wave") or {"current": cp["current_wave"], "total": cp["total_waves"]},
               "stop_reason": doc.get("stop_reason") or cp["stop_reason"],
               "providers": doc.get("providers") or waves.provider_badges({"provider_state": cp["provider_state"] or {}})}
    if not doc.get("target") and str(row["target"] or "").isdigit(): doc = {**doc, "target": int(row["target"])}
    live = row["state"] in LIVE
    beat = progress.alive(redis, tid, cid) if row["state"] == "RUNNING" else None
    return {"drop_reasons": dict.fromkeys(progress.DROPS, 0), **doc, "state": row["state"], "live": live, "stalled": beat is False}

@router.get("/active")
def active(p=Depends(deps.ANY_ROLE), c=Depends(deps.conn), r=Depends(deps.redis_client)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        row = t.execute("SELECT id FROM campaigns WHERE state = ANY(%s) ORDER BY created_at DESC LIMIT 1", (list(LIVE),)).fetchone()
        return {"run_id": str(row["id"]), **_doc(t, r, p.tenant_id, row["id"])} if row else {"run_id": None, "live": False}

@router.get("/{run_id}/progress")
def get(run_id: str, p=Depends(deps.ANY_ROLE), c=Depends(deps.conn), r=Depends(deps.redis_client)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        return _doc(t, r, p.tenant_id, run_id)
