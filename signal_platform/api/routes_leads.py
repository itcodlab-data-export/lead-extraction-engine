"""Leads CRM (SIG-24): paginated filter/sort, stage/reaction/rating (engaged_at + Won shield), Not My Buyer, DPDP erasure."""
from fastapi import APIRouter, Depends, HTTPException, Query
from signal_platform.api import deps, schemas
from signal_platform.db import session, hmac_keys, journal, retention
from signal_platform.runtime import qa_learning as ql

router = APIRouter(prefix="/v1/leads")
SORTS = {"created_at": "ct.created_at", "score": "ct.lead_score", "name": "ct.full_name", "company": "co.name", "stage": "ct.crm_stage", "rating": "ct.rating_stars"}
SELECT = """SELECT ct.id, ct.full_name, ct.role_title, ct.email_norm AS email, ct.phone_e164 AS phone, ct.profile_url, ct.crm_stage,
                   ct.reaction_tag, ct.rating_stars, ct.not_my_buyer, ct.origin_class, ct.country_code, ct.contacted_at, ct.engaged_at,
                   ct.created_at, ct.industry_id, ct.outreach, co.name AS company, co.root_domain AS domain, cl.name AS client,
                   ct.email_verification_status, ct.icp_fit_score, ct.intent_freshness_score, ct.contactability_score, ct.lead_score,
                   ct.lead_tier, ct.last_seen_at, ct.qa_status, ct.qa_reason, ct.qa_checked_at, cd.campaign_mode AS mode,
                   cd.client_company_id
            FROM contacts ct LEFT JOIN companies co ON co.id = ct.company_id
            LEFT JOIN LATERAL (SELECT cam.client_id, cam.id AS campaign_id, cam.campaign_mode, cd.client_company_id FROM campaign_deliveries cd
                                JOIN campaigns cam ON cam.id = cd.campaign_id
                                WHERE cd.contact_id = ct.id ORDER BY cd.delivered_at DESC LIMIT 1) cd ON true
            LEFT JOIN clients cl ON cl.id = cd.client_id WHERE NOT ct.is_erased"""

class Filters:
    """The leads table filter bar. Shared by GET /v1/leads and the CSV / Excel export, so an export holds exactly the rows on screen.
    The SQL expects the aliases ct (contacts), co (companies) and cd (latest delivery lateral with client_id / campaign_mode)."""
    def __init__(self, stage: str | None = None, client: str | None = None, q: str | None = Query(default=None, max_length=100),
                 mode: str | None = Query(default=None, pattern="^(B2B|B2C)$"), tier: str | None = Query(default=None, pattern="^(HOT|WARM)$"),
                 mx_verified: bool = False, campaign: str | None = Query(default=None, pattern="^[0-9a-fA-F-]{36}$"),
                 qa: str | None = Query(default=None, pattern="^(passed|review|scrap|unchecked|not_scrap)$"),
                 company: str | None = Query(default=None, pattern="^[0-9a-fA-F-]{36}$")):
        self.stage, self.client, self.q, self.mode, self.tier, self.mx_verified = stage, client, q, mode, tier, mx_verified
        self.campaign, self.qa, self.company = campaign, qa, company

    def sql(self):
        where, args = "", []
        if self.stage: where += " AND ct.crm_stage = %s"; args.append(self.stage)
        if self.client: where += " AND cd.client_id::text = %s"; args.append(self.client)
        if self.campaign: where += " AND cd.campaign_id::text = %s"; args.append(self.campaign.lower())
        if self.company:                                   # 012: every lead this client company received, in any campaign
            where += " AND EXISTS (SELECT 1 FROM campaign_deliveries d2 WHERE d2.contact_id = ct.id AND d2.client_company_id::text = %s)"
            args.append(self.company.lower())
        if self.mode: where += " AND cd.campaign_mode = %s"; args.append(self.mode)
        if self.tier: where += " AND ct.lead_tier = %s"; args.append(self.tier)
        if self.mx_verified: where += " AND ct.email_verification_status = 'mx_verified'"
        if self.qa == "unchecked": where += " AND ct.qa_checked_at IS NULL"
        elif self.qa == "not_scrap": where += " AND ct.qa_status IS DISTINCT FROM 'scrap'"
        elif self.qa: where += " AND ct.qa_status = %s"; args.append(self.qa)
        if self.q:
            where += " AND (ct.full_name ILIKE %s OR co.name ILIKE %s OR co.root_domain ILIKE %s OR ct.role_title ILIKE %s)"
            args += [f"%{self.q}%"] * 4
        return where, args

@router.get("")
def list_(f: Filters = Depends(), sort: str = "created_at", order: str = "desc", page: int = Query(default=1, ge=1),
          size: int = Query(default=25, ge=1, le=200), p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    if sort not in SORTS or order not in ("asc", "desc"): raise HTTPException(422, "bad sort")
    where, args = f.sql()
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        total = t.execute(f"SELECT count(*) AS n FROM ({SELECT}{where}) x", args).fetchone()["n"]
        rows = t.execute(f"{SELECT}{where} ORDER BY {SORTS[sort]} {order} NULLS LAST, ct.id LIMIT %s OFFSET %s",
                         [*args, size, (page - 1) * size]).fetchall()
    return {"total": total, "page": page, "size": size, "items": [_flat(r) for r in rows]}

OUT_KEYS = ("signal_reason_type", "pain_or_achievement", "matched_terms", "evidence_snippet", "source_url", "outreach_hook",
            "platform", "public_handle", "post_date", "freshness_badge", "buyer_quote", "parent_context", "public_contact_in_post",
            "discovery", "sub_niche")

def _flat(r):
    """Lead row + the six Outreach Intelligence fields as top-level keys (None / [] when a lead has none)."""
    o = r.get("outreach") or {}
    return {**{k: v for k, v in r.items() if k != "outreach"}, **{k: o.get(k, [] if k == "matched_terms" else None) for k in OUT_KEYS}}

def _one(t, lid):
    r = t.execute(SELECT + " AND ct.id = %s", (lid,)).fetchone()
    if not r: raise HTTPException(404, "lead not found")
    return r

def _hmacs(r):
    return hmac_keys.lock_hmacs(hmac_keys.identity(r["email"], r["phone"], r["profile_url"]))

@router.get("/{lid}")
def get(lid: str, p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        r = _one(t, lid)
        lock = t.execute("SELECT * FROM my_lock_status(%s, %s::smallint, %s)", (p.tenant_id, r["industry_id"], _hmacs(r))).fetchone()
    return {**_flat(r), "lock": lock}

@router.patch("/{lid}")
def patch(lid: str, body: schemas.LeadPatch, p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        r, shield = _one(t, lid), None
        sets, args = ["updated_at = now()"], []
        for k in ("crm_stage", "reaction_tag", "rating_stars"):
            v = getattr(body, k)
            if v is not None: sets.append(f"{k} = %s"); args.append(v)
        if body.crm_stage in ("Contacted", "Qualified", "Won"):
            sets.append("engaged_at = COALESCE(engaged_at, now())")
            if body.crm_stage == "Contacted": sets.append("contacted_at = COALESCE(contacted_at, now())")
            t.execute("SELECT mark_leads_engaged(%s, %s::smallint, %s)", (p.tenant_id, r["industry_id"], _hmacs(r)))
        if body.crm_stage == "Won":
            shield = t.execute("SELECT apply_won_shield(%s, %s::smallint, %s, %s) AS r",
                               (p.tenant_id, r["industry_id"], _hmacs(r), body.won_shield_days)).fetchone()["r"]
        t.execute(f"UPDATE contacts SET {', '.join(sets)} WHERE id = %s", (*args, lid))
        journal.emit_event(t, p.tenant_id, "lead.updated", {"stage": body.crm_stage, "shield": shield})
        return {**_one(t, lid), "won_shield": shield}

@router.post("/{lid}/not-my-buyer")
def not_my_buyer(lid: str, p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        _one(t, lid)
        t.execute("UPDATE contacts SET not_my_buyer = true, updated_at = now() WHERE id = %s", (lid,))
        journal.emit_event(t, p.tenant_id, "lead.not_my_buyer", {})
    return {"id": lid, "not_my_buyer": True}

@router.post("/{lid}/mark-scrap")
def mark_scrap(lid: str, body: schemas.MarkScrap, p=Depends(deps.ANY_ROLE), c=Depends(deps.conn), r=Depends(deps.redis_client)):
    """Mark Scrap & Learn: the lead is scrapped, and what made it junk (its company domain for a business lead, the public handle for a
    public-thread lead, plus an optional short phrase the person typed) becomes an active pattern at once, skipped by discovery from the
    next run on. The answer holds counts and kinds only."""
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        row = _one(t, lid)
        o = row.get("outreach") or {}
        t.execute("UPDATE contacts SET qa_status = 'scrap', qa_reason = %s, qa_checked_at = now(), updated_at = now() WHERE id = %s",
                  (f"manual:{body.reason}", lid))
        learned = []
        for kind, value in (("handle", o.get("public_handle")) if o.get("platform") else ("domain", row.get("domain")), ("phrase", body.phrase)):
            if value and ql.record(t, p.tenant_id, kind, value, source="manual"): learned.append(kind)
        pats = ql.active(t)
        journal.emit_event(t, p.tenant_id, "lead.scrapped", {"reason": body.reason, "learned": learned})
    ql.sync_redis(r, p.tenant_id, pats)
    return {"id": lid, "qa_status": "scrap", "qa_reason": f"manual:{body.reason}", "learned": learned,
            "active_patterns": sum(len(v) for v in pats.values())}

@router.post("/{lid}/erase")
def erase(lid: str, p=Depends(deps.ADMINS), c=Depends(deps.conn)):
    try:
        return {"id": lid, "erased": retention.erase_contact_pii(c, p.tenant_id, lid, p.role)}
    except LookupError:
        raise HTTPException(404, "lead not found") from None
