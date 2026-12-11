"""Tenant-scoped CSV / Excel export (SIG-20). Runs inside a tenant transaction, so RLS guarantees only this tenant's rows.
Cells starting with = + - @ are prefixed with ' to block spreadsheet formula injection."""
import csv, io
from openpyxl import Workbook

OUT = ["signal_reason_type", "pain_or_achievement", "matched_terms", "evidence_snippet", "source_url", "outreach_hook", "platform",
       "public_handle", "post_date", "freshness_badge"]
QUALITY = ["email_verification_status", "icp_fit_score", "intent_freshness_score", "contactability_score", "lead_score", "lead_tier", "last_seen_at"]
COLUMNS = ["contact_id", "full_name", "role_title", "company", "domain", "email", "phone", "profile_url", "crm_stage",
           "rating_stars", "origin_class", "country_code", "created_at", *OUT, *QUALITY]

def rows(c, stage=None, limit=50000):
    return c.execute("""SELECT ct.id AS contact_id, ct.full_name, ct.role_title, co.name AS company, co.root_domain AS domain,
                               ct.email_norm AS email, ct.phone_e164 AS phone, ct.profile_url, ct.crm_stage, ct.rating_stars,
                               ct.origin_class, ct.country_code, ct.created_at, ct.outreach, ct.email_verification_status, ct.icp_fit_score,
                               ct.intent_freshness_score, ct.contactability_score, ct.lead_score, ct.lead_tier, ct.last_seen_at
                        FROM contacts ct LEFT JOIN companies co ON co.id = ct.company_id
                        WHERE NOT ct.is_erased AND (%s::text IS NULL OR ct.crm_stage = %s) ORDER BY ct.created_at LIMIT %s""",
                     (stage, stage, limit)).fetchall()

def _flat(r):
    o = r.get("outreach") or {}
    return {**r, **{k: ", ".join(o.get(k) or []) if k == "matched_terms" else o.get(k) for k in OUT}}

def _safe(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s

def to_csv(data):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    for r in map(_flat, data): w.writerow([_safe(r[k]) for k in COLUMNS])
    return buf.getvalue()

def to_xlsx(data):
    wb = Workbook(); ws = wb.active; ws.title = "Leads"
    ws.append(COLUMNS)
    for r in map(_flat, data): ws.append([_safe(r[k]) for k in COLUMNS])
    out = io.BytesIO(); wb.save(out)
    return out.getvalue()
