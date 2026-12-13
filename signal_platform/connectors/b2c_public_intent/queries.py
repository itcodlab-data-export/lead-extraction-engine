"""First-person buyer-intent queries built ONLY from the campaign profile (asset, budget, city, corridors, legal terms) and a generic list of public
communities. Works for any B2C niche and city; no result URLs are hard-coded. `rnd` rotates the window so every discovery round asks new questions."""

from signal_platform.connectors.b2c_public_intent import profile

PHRASES = ("looking for", "want to buy", "planning to buy", "suggest", "recommend", "best area", "which area", "anyone bought", "review", "is it worth buying", "budget")
INDIA_SUBS = ("IndianRealEstate", "IndiaInvestments", "personalfinanceindia", "india")

def scopes(prof):
    s = ["site:reddit.com"] + [f"site:reddit.com/r/{c.replace(' ', '')}" for c in prof["cities"][:1]]
    if prof["country"] == "IN": s += [f"site:reddit.com/r/{r}" for r in INDIA_SUBS] + ["site:indianrealestateforum.com"]
    s += ["site:quora.com", "site:x.com", "site:youtube.com"]
    return list(dict.fromkeys(s + list(prof.get("scopes") or ()))) + [""]

def budgets(prof):
    if not prof["budget"]: return [""]
    c = prof["budget"][2]
    return [f"{x:g} lakh" for x in (c, max(1, c - 5), c + 5)]

def build(prof, rnd=0, cap=60):
    """[(query, scope)] - unique, deterministic, window `rnd` of the combination space."""
    S = scopes(prof)
    P = list(PHRASES) + list(prof.get("phrases") or ()) + [t.upper() for t in prof["legal"]] + (["sanctioned"] if prof["legal"] else [])
    PL = list(dict.fromkeys(profile.query_places(prof, rnd) + list(prof["corridors"]))) or [""]   # + one rotated state city per burst
    B, asset = budgets(prof), (prof["assets"] or [""])[0]
    out, seen, i = [], set(), rnd * cap
    while len(out) < cap and i < rnd * cap + cap * 6:
        sc, ph, pl, b = S[i % len(S)], P[(i * 3 + i // len(S)) % len(P)], PL[(i * 5 + i // len(P)) % len(PL)], B[(i + i // 3) % len(B)]
        q = " ".join(f"{sc} {ph} {asset} {pl} {b}".split())
        if q not in seen: seen.add(q); out.append((q, sc))
        i += 1
    return out
