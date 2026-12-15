"""15-state campaign machine with fencing (SIG-22). Mirrors the DB transition table + trigger (defense in depth).
Every write uses WHERE id = .. AND fencing_token = ..; a stale token updates 0 rows and raises StaleFencing."""

STATES = ("CREATED", "VALIDATING", "RESERVED", "QUEUED", "RUNNING", "PAUSE_REQUESTED", "PAUSED", "FINALIZING", "SUCCEEDED",
          "PARTIAL_SUCCESS", "FAILED", "STALE_WORKER", "BLOCKED_SOURCE", "CANCELLED", "NEEDS_REVIEW")
TERMINAL = frozenset({"SUCCEEDED", "PARTIAL_SUCCESS", "FAILED", "CANCELLED"})
ALLOWED = {
    "CREATED": {"VALIDATING", "CANCELLED"},
    "VALIDATING": {"RESERVED", "FAILED", "NEEDS_REVIEW", "CANCELLED"},
    "RESERVED": {"QUEUED", "CANCELLED", "FAILED"},
    "QUEUED": {"RUNNING", "PAUSED", "CANCELLED", "FAILED"},
    "RUNNING": {"PAUSE_REQUESTED", "FINALIZING", "STALE_WORKER", "BLOCKED_SOURCE", "FAILED"},
    "PAUSE_REQUESTED": {"PAUSED", "FINALIZING", "STALE_WORKER", "FAILED"},
    "PAUSED": {"VALIDATING", "CANCELLED"},
    "STALE_WORKER": {"QUEUED", "FAILED", "NEEDS_REVIEW"},
    "BLOCKED_SOURCE": {"RUNNING", "FINALIZING", "PARTIAL_SUCCESS", "FAILED"},
    "FINALIZING": {"SUCCEEDED", "PARTIAL_SUCCESS", "FAILED", "NEEDS_REVIEW"},
    "NEEDS_REVIEW": {"VALIDATING", "QUEUED", "CANCELLED", "FAILED"},
    "SUCCEEDED": set(), "PARTIAL_SUCCESS": set(), "FAILED": set(), "CANCELLED": set(),
}

class IllegalTransition(ValueError): """Transition not in the allowed matrix."""
class StaleFencing(RuntimeError): """The caller's fencing token (or expected state) is no longer current."""

def can(src, dst):
    return dst in ALLOWED.get(src, set())

def transition(c, campaign_id, fencing_token, src, dst):
    """Move src -> dst. STALE_WORKER -> QUEUED bumps the fencing token (old worker can never write again).
    Returns the new fencing token. Must run inside a tenant transaction."""
    if not can(src, dst): raise IllegalTransition(f"{src} -> {dst}")
    bump = 1 if (src, dst) == ("STALE_WORKER", "QUEUED") else 0
    row = c.execute("""UPDATE campaigns SET state = %s, fencing_token = fencing_token + %s, updated_at = now()
                       WHERE id = %s AND fencing_token = %s AND state = %s RETURNING fencing_token""",
                    (dst, bump, campaign_id, fencing_token, src)).fetchone()
    if row is None: raise StaleFencing("campaign moved on (stale fencing token or state)")
    return row["fencing_token"]

def touch(c, campaign_id, fencing_token, states=("RUNNING", "PAUSE_REQUESTED", "FINALIZING")):
    """Fencing check for item writes: proves this worker still owns the campaign. Returns the campaign row."""
    row = c.execute("""UPDATE campaigns SET updated_at = now() WHERE id = %s AND fencing_token = %s AND state = ANY(%s)
                       RETURNING id, tenant_id, industry_id, campaign_mode, exclusivity_days, b2b_company_lock_days, allow_resignal,
                                 max_signal_age_days, country_code, state_slug, city_slug, client_company_id""",
                    (campaign_id, fencing_token, list(states))).fetchone()
    if row is None: raise StaleFencing("stale fencing token")
    return row
