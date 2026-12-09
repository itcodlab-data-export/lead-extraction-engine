"""Nightly outlier-resistant 3-tier learning (SIG-40). Tier 1 = each workspace, tier 2 = its industry, tier 3 = platform.
Anti-poisoning: (1) a benchmark exists only when K >= 5 distinct workspaces contribute; (2) no workspace may carry more than
15% of the weight - the leftover weight goes to the robust median of all workspace rates; (3) rates are winsorised around
the median (median +/- 3*MAD). Contacted outcomes are the primary metric (contact_rate), then win_rate. Counters only, zero PII."""
import statistics
from signal_platform.db import session

K_MIN, MAX_INFLUENCE = 5, 0.15
METRICS = (("contact_rate", "contacted"), ("win_rate", "won"))

def capped_weights(volumes, cap=MAX_INFLUENCE):
    """Proportional to volume, each <= cap. Returns (weights, prior_weight); weights + prior == 1."""
    total = float(sum(volumes)) or 1.0
    w = [min(v / total, cap) for v in volumes]
    for _ in range(len(w)):                                   # redistribute the clipped mass while it still fits under the cap
        spare = 1.0 - sum(w)
        free = [i for i, x in enumerate(w) if x < cap - 1e-12]
        if spare <= 1e-12 or not free: break
        base = sum(volumes[i] for i in free) or len(free)
        for i in free: w[i] = min(cap, w[i] + spare * ((volumes[i] or 1) / base))
    return w, max(0.0, 1.0 - sum(w))

def robust_rate(rates, volumes):
    med = statistics.median(rates)
    mad = statistics.median(abs(r - med) for r in rates) or 0.0
    lo, hi = med - 3 * mad, med + 3 * mad
    clipped = [min(max(r, lo), hi) for r in rates]
    w, prior = capped_weights(volumes)
    return max(0.0, min(1.0, sum(wi * ri for wi, ri in zip(w, clipped, strict=False)) + prior * med)), max(w) if w else 0.0

def compute(stats):
    """stats: [{tenant_id, industry_id, delivered, contacted, won}] -> benchmark rows (industries with K >= 5 only)."""
    by_ind = {}
    for s in stats:
        if s["delivered"] > 0: by_ind.setdefault(s["industry_id"], []).append(s)
    rows = []
    for ind, group in by_ind.items():
        k = len({s["tenant_id"] for s in group})
        if k < K_MIN: continue                                # K-anonymity: suppressed
        vols = [s["delivered"] for s in group]
        for metric, key in METRICS:
            value, infl = robust_rate([s[key] / s["delivered"] for s in group], vols)
            rows.append({"industry_id": ind, "metric": metric, "value": round(value, 5), "k_tenants": k, "max_tenant_influence": round(infl, 3)})
    return rows

def nightly(conn, days=90):
    with session.platform_tx(conn) as c:
        stats = c.execute("SELECT * FROM learning_tenant_stats(%s)", (days,)).fetchall()
        rows = compute(stats)
        c.execute("DELETE FROM learning_benchmarks")
        for r in rows:
            c.execute("""INSERT INTO learning_benchmarks (industry_id, metric, value, k_tenants, max_tenant_influence)
                         VALUES (%(industry_id)s, %(metric)s, %(value)s, %(k_tenants)s, %(max_tenant_influence)s)""", r)
    return rows
