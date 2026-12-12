"""3-Tier Insights (tenant tier): 30-day daily accepted/rejected series, rejection reasons, lead-quality counts and the
drop-reason totals of finished runs, all from the tenant's own rows (zero PII, counts only).
Cross-tenant benchmarks come only from ai/learning.py snapshots and are shown only when K >= 5 workspaces contributed."""
from fastapi import APIRouter, Depends
from signal_platform.api import deps
from signal_platform.db import session
from signal_platform.runtime import progress

router = APIRouter(prefix="/v1/insights")

@router.get("")
def insights(p=Depends(deps.ANY_ROLE), c=Depends(deps.conn)):
    with session.tenant_tx(c, p.tenant_id, p.role) as t:
        series = t.execute("""SELECT to_char(d, 'YYYY-MM-DD') AS day,
                                     count(e.id) FILTER (WHERE e.event_type = 'item.accepted') AS accepted,
                                     count(e.id) FILTER (WHERE e.event_type = 'item.rejected') AS rejected
                              FROM generate_series(date_trunc('day', now(), 'UTC') - interval '29 days', date_trunc('day', now(), 'UTC'),
                                                   interval '1 day') d
                              LEFT JOIN campaign_events e ON date_trunc('day', e.created_at, 'UTC') = d
                              GROUP BY d ORDER BY d""").fetchall()
        reasons = t.execute("""SELECT metadata_json->>'reason' AS reason, count(*) AS n FROM campaign_events
                               WHERE event_type = 'item.rejected' AND created_at > now() - interval '30 days'
                               GROUP BY 1 ORDER BY 2 DESC LIMIT 12""").fetchall()
        stages = t.execute("SELECT crm_stage AS stage, count(*) AS n FROM contacts WHERE NOT is_erased GROUP BY 1").fetchall()
        bench = None
        if t.execute("SELECT to_regclass('public.learning_benchmarks') AS r").fetchone()["r"]:
            bench = t.execute("""SELECT b.metric, b.value, b.k_tenants, b.computed_at FROM learning_benchmarks b
                                 JOIN tenants tn ON tn.primary_industry_id = b.industry_id WHERE tn.id = %s AND b.k_tenants >= 5
                                 ORDER BY b.computed_at DESC LIMIT 10""", (p.tenant_id,)).fetchall()
        quality = t.execute("""SELECT count(*) AS total, count(*) FILTER (WHERE ct.lead_tier = 'HOT') AS hot,
                                      count(*) FILTER (WHERE ct.lead_tier = 'WARM') AS warm,
                                      count(*) FILTER (WHERE ct.email_verification_status = 'mx_verified') AS mx_verified,
                                      count(*) FILTER (WHERE ct.email_verification_status = 'phone_only') AS phone_only,
                                      count(*) FILTER (WHERE ct.email_verification_status = 'public_thread') AS public_thread,
                                      count(*) FILTER (WHERE cd.campaign_mode = 'B2B') AS b2b, count(*) FILTER (WHERE cd.campaign_mode = 'B2C') AS b2c,
                                      round(avg(ct.lead_score))::int AS avg_score
                               FROM contacts ct LEFT JOIN LATERAL (SELECT cam.campaign_mode FROM campaign_deliveries d
                                   JOIN campaigns cam ON cam.id = d.campaign_id WHERE d.contact_id = ct.id
                                   ORDER BY d.delivered_at DESC LIMIT 1) cd ON true
                               WHERE NOT ct.is_erased""").fetchone()
        drops = t.execute("""SELECT k AS reason, sum(v::int) AS n FROM campaign_events e,
                                    jsonb_each_text(COALESCE(e.metadata_json->'drop_reasons', '{}'::jsonb)) AS x(k, v)
                             WHERE e.event_type = 'campaign.finished' AND e.created_at > now() - interval '30 days'
                               AND k = ANY(%s) AND v ~ '^[0-9]+$' GROUP BY k HAVING sum(v::int) > 0 ORDER BY 2 DESC""",
                          (list(progress.DROPS),)).fetchall()
    return {"series": series, "reasons": reasons, "stages": stages, "quality": quality, "drop_reasons": drops, "benchmarks": bench or [],
            "benchmark_note": None if bench else "Industry benchmarks appear once at least 5 workspaces contribute (K-anonymity)."}
