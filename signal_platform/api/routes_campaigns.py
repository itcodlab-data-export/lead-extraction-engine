"""Campaigns: create (pre-flight + reserve + queue), list, get, pause/resume/cancel, run-next-wave (SIG-05, SIG-22, Slice 2 goal loop)."""
import json
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from signal_platform.api import deps, schemas, preflight
from signal_platform.db import session, credits, state_machine as sm, idempotency, journal
from signal_platform.runtime import campaign_planner, goal_loop
from signal_platform.packs import registry as packs
from signal_platform.connectors.b2c_public_intent import containers
from signal_platform.adapters import b2b_seeds

router = APIRouter(prefix="/v1/campaigns")
COLS = """id, name, state, fencing_token, campaign_mode, country_code, state_slug, city_slug, max_signal_age_days, exclusivity_days,
          recipe, client_id, icp, created_at, updated_at, client_company_id, target_leads, lifecycle_state, next_resume_at,
          waves_completed, company_duplicates_blocked, goal_loop, idle_waves"""

def _resolve_client(t, tenant_id, body):
    """Existing client_id wins; otherwise an inline client_name creates-or-reuses one by (tenant, name). Returns id or None."""
    if body.client_id:
        row = t.execute("SELECT id FROM clients WHERE id = %s", (body.client_id,)).fetchone()
        if not row: raise HTTPException(422, {"preflight": ["unknown client_id"]})
        return row["id"]
    if body.client_name:
        row = t.execute("SELECT id FROM clients WHERE name = %s", (body.client_name,)).fetchone()
        if row: return row["id"]
        return t.execute("INSERT INTO clients (tenant_id, name, offering) VALUES (%s, %s, %s) RETURNING id",
                         (tenant_id, body.client_name, body.client_offering)).fetchone()["id"]
    return None

def _resolve_company(t, body):
    """012: an explicit client_company_id must be an active company of this tenant; otherwise the DB trigger files the campaign
    under its 007 client's company or the tenant's "General" company."""
    if not body.client_company_id: return None
    row = t.execute("SELECT id FROM client_companies WHERE id::text = %s AND status = 'active'", (body.client_company_id.lower(),)).fetchone()
    if not row: raise HTTPException(422, {"preflight": ["unknown or archived client_company_id"]})
    return row["id"]

def _target(body):
    """Net-new verified leads goal: explicit target_leads, else the ICP count clamped to 10..1000, else 100."""
    if body.target_leads: return body.target_leads
    if body.target_lead_count: return max(10, min(1000, body.target_lead_count))
    return 100

def _goal(r, counts):
    """Goal view for the dashboard: net-new verified leads (accepted, company-deduplicated) against target_leads."""
    got, tgt = int(counts.get("accepted") or 0), int(r.get("target_leads") or 0)
    return {"net_new_verified_leads": got, "target_leads": tgt, "remaining": max(0, tgt - got), "lifecycle_state": r.get("lifecycle_state"),
            "next_resume_at": r.get("next_resume_at"), "waves_completed": r.get("waves_completed"), "idle_waves": r.get("idle_waves"),
            "company_duplicates_blocked": r.get("company_duplicates_blocked"), "goal_loop": r.get("goal_loop")}

def _counts(t, cid):
    r = t.execute("""SELECT count(*) FILTER (WHERE status = 'ACCEPTED') AS accepted, count(*) FILTER (WHERE status = 'REJECTED') AS rejected,
                            count(*) FILTER (WHERE status = 'DLQ') AS dlq FROM source_items WHERE campaign_id = %s""", (cid,)).fetchone()
    return dict(r)

MODE = {"B2B": "b2b", "B2C": "b2c_public_intent", "HYBRID": "hybrid"}   # HYBRID is stored as B2B; each B2C lead settles as B2C

@router.get("/packs")
def pack_options(p=Depends(deps.ANY_ROLE)):
    """Industry packs + sub-niches for the campaign builder (static vocabulary, no tenant data)."""
    return {"packs": packs.options()}

@router.post("/plan")
def plan(body: schemas.PlanRequest, p=Depends(deps.ANY_ROLE)):
    """Preview the wave plan for a brief (deterministic, no network, no credits)."""
    out = campaign_planner.plan(body.model_dump(), MODE[body.campaign_mode], None, body.max_waves, body.target_lead_count)
    return {**out, "blocklists": {**out["blocklists"], "portals": len(out["blocklists"]["portals"])}}

@router.post("", status_code=201)
def create(body: schemas.CampaignCreate, p=Depends(deps.ADMINS), c=Depends(deps.conn),
           idem_key: str | None = Header(default=None, alias="Idempotency-Key")):
    def work(t):
        problems = preflight.check(t, p.tenant_id, body)
        if problems: raise HTTPException(422, {"preflight": problems})
        ind = t.execute("SELECT primary_industry_id AS i FROM tenants WHERE id = %s", (p.tenant_id,)).fetchone()["i"]  # admin-locked
        client_id = _resolve_client(t, p.tenant_id, body)
        company_id = _resolve_company(t, body)
        icp = {"target_buyer_segments": body.target_buyer_segments, "target_keywords": body.target_keywords,
               "target_locations": body.target_locations, "target_lead_count": body.target_lead_count,
               "required_contact_fields": body.required_contact_fields, "client_offering": body.client_offering,
               "mode": MODE[body.campaign_mode], "max_waves": body.max_waves, "competitors": body.competitors,
               **({"industry_pack": body.industry_pack, "sub_niche": body.sub_niche} if body.industry_pack else {}),
               **({"container_urls": containers.clean_urls(body.container_urls)} if body.container_urls else {}),
               **({"container_rows": containers.clean_rows([r.model_dump() for r in body.container_rows])} if body.container_rows else {}),
               **({"seed_sites": b2b_seeds.clean([r.model_dump() for r in body.seed_sites])} if body.seed_sites else {}),
               **({"worker_pool": "github"} if body.worker_pool == "github" else {})}
        cid = t.execute("""INSERT INTO campaigns (tenant_id, name, industry_id, campaign_mode, country_code, state_slug, city_slug,
                           max_signal_age_days, exclusivity_days, allow_resignal, recipe, client_id, icp, client_company_id, target_leads, goal_loop)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb,%s,%s,%s) RETURNING id""",
                        (p.tenant_id, body.name, ind, "B2C" if body.campaign_mode == "B2C" else "B2B", body.country_code, body.state_slug, body.city_slug,
                         body.max_signal_age_days, body.exclusivity_days, body.allow_resignal,
                         json.dumps({"connectors": body.connectors}), client_id, json.dumps(icp), company_id, _target(body),
                         body.goal_loop if body.goal_loop is not None else body.target_leads is not None)).fetchone()["id"]
        tok = sm.transition(t, cid, 0, "CREATED", "VALIDATING")
        credits.reserve_credits(t, p.tenant_id, cid, body.credits)
        tok = sm.transition(t, cid, tok, "VALIDATING", "RESERVED")
        sm.transition(t, cid, tok, "RESERVED", "QUEUED")
        journal.emit_event(t, p.tenant_id, "campaign.queued", {"credits_reserved": body.credits, "connectors": len(body.connectors)}, cid)
        return {"id": str(cid), "state": "QUEUED"}
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        if idem_key:
            resp, _ = idempotency.run_once(t, p.tenant_id, "campaign.create", idem_key, lambda: work(t))
            return resp
        return work(t)

@router.get("")
def list_(client: str | None = None, company: str | None = Query(default=None, pattern="^[0-9a-fA-F-]{36}$"),
          p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        where, args = "", []
        if client: where, args = " WHERE client_id = %s", [client]
        if company: where, args = where + (" AND" if where else " WHERE") + " client_company_id::text = %s", args + [company.lower()]
        rows = t.execute(f"SELECT {COLS} FROM campaigns{where} ORDER BY created_at DESC LIMIT 200", args).fetchall()
        out = []
        for r in rows:
            n = _counts(t, r["id"]); out.append({**r, **n, "goal": _goal(r, n)})
        return out

def _get(t, cid):
    r = t.execute(f"SELECT {COLS} FROM campaigns WHERE id = %s", (cid,)).fetchone()
    if not r: raise HTTPException(404, "campaign not found")
    return r

@router.get("/{cid}")
def get(cid: str, p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        r = _get(t, cid)
        hold = t.execute("""SELECT reserved_amount, consumed_amount, status FROM credit_holds WHERE campaign_id = %s
                            ORDER BY hold_version DESC LIMIT 1""", (cid,)).fetchone()
        n = _counts(t, cid)
        return {**r, **n, "goal": _goal(r, n), "hold": hold}

PLANS = {"pause": {"RUNNING": ["PAUSE_REQUESTED"], "QUEUED": ["PAUSED"]},
         "resume": {"PAUSED": ["VALIDATING", "RESERVED", "QUEUED"]},
         "cancel": {s: ["CANCELLED"] for s in ("CREATED", "VALIDATING", "RESERVED", "QUEUED", "PAUSED", "NEEDS_REVIEW")}}

INGEST_STATES = ("QUEUED", "PAUSED")

@router.post("/{cid}/ingest-containers")
def ingest_containers(cid: str, body: schemas.ContainerIngest, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    """Add public container URLs (YouTube video / Reddit thread / Telegram t.me) and pasted public comment rows to a QUEUED or PAUSED campaign.
    The next run burst reads them first and passes every item through the same buyer filter; nothing is saved as a lead here."""
    urls = containers.clean_urls(body.urls)
    rows = containers.clean_rows([r.model_dump() for r in body.rows])
    if len(urls) != len(body.urls): raise HTTPException(422, {"preflight": ["only public https YouTube video, Reddit thread or Telegram t.me links"]})
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        r = _get(t, cid)
        if r["state"] not in INGEST_STATES: raise HTTPException(409, f"containers can be added to a queued or paused campaign, not {r['state']}")
        icp = dict(r["icp"] or {})
        icp["container_urls"] = containers.clean_urls(list(icp.get("container_urls") or []) + urls)
        icp["container_rows"] = containers.clean_rows(list(icp.get("container_rows") or []) + rows)
        t.execute("UPDATE campaigns SET icp = %s::jsonb, updated_at = now() WHERE id = %s", (json.dumps(icp), cid))
        journal.emit_event(t, p.tenant_id, "campaign.containers", {"urls": len(urls), "rows": len(rows)}, cid)
        return {"id": cid, "state": r["state"], "container_urls": len(icp["container_urls"]), "container_rows": len(icp["container_rows"]),
                "dropped_rows": len(body.rows) - len(rows)}

@router.post("/{cid}/run-next-wave")
def run_next_wave(cid: str, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    """Slice 2: start the next wave cycle now. Works on a campaign resting between cycles (waiting for its next wave or for quota),
    one marked EXHAUSTED_NEEDS_BROADER_SCOPE (its idle count starts over) and one a person paused. A queued campaign is left as it is."""
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        r = _get(t, cid)
        if r["state"] == "QUEUED": return {"id": cid, "state": "QUEUED", "lifecycle_state": r["lifecycle_state"]}
        if r["state"] != "PAUSED": raise HTTPException(409, f"cannot run the next wave of a campaign in state {r['state']}")
        goal_loop.requeue(t, cid, reset_idle=True, event="campaign.next_wave")
        return {"id": cid, "state": "QUEUED", "lifecycle_state": "RUNNING"}

@router.post("/{cid}/{action}")
def act(cid: str, action: str, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    if action not in PLANS: raise HTTPException(404, "unknown action")
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        r = _get(t, cid)
        if action == "pause" and r["state"] == "PAUSED":          # resting between goal cycles: a person's pause stops the auto-resume
            t.execute("UPDATE campaigns SET lifecycle_state = 'PAUSED', next_resume_at = NULL WHERE id = %s", (cid,))
            journal.emit_event(t, p.tenant_id, "campaign.pause", {"state": "PAUSED"}, cid)
            return {"id": cid, "state": "PAUSED", "lifecycle_state": "PAUSED"}
        if action == "resume" and r["state"] == "PAUSED":
            goal_loop.requeue(t, cid, reset_idle=r["lifecycle_state"] == "EXHAUSTED_NEEDS_BROADER_SCOPE", event="campaign.resume")
            return {"id": cid, "state": "QUEUED", "lifecycle_state": "RUNNING"}
        steps = PLANS[action].get(r["state"])
        if not steps: raise HTTPException(409, f"cannot {action} a campaign in state {r['state']}")
        tok, src = r["fencing_token"], r["state"]
        for dst in steps:
            tok = sm.transition(t, cid, tok, src, dst); src = dst
        if action == "cancel":
            for h in t.execute("SELECT id FROM credit_holds WHERE campaign_id = %s AND status = 'ACTIVE'", (cid,)).fetchall():
                credits.release_unused_hold(t, p.tenant_id, h["id"], settled=False)
        if action == "pause":
            t.execute("UPDATE campaigns SET lifecycle_state = 'PAUSED', next_resume_at = NULL WHERE id = %s", (cid,))
        journal.emit_event(t, p.tenant_id, f"campaign.{action}", {"state": src}, cid)
        return {"id": cid, "state": src, **({"lifecycle_state": "PAUSED"} if action == "pause" else {})}
