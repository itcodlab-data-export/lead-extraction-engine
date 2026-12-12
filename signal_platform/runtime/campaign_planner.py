"""Deterministic campaign planner (Slice W1): turns a campaign brief into a wave plan. Same brief in = same plan out (no randomness,
no network, no AI). For every wave it gives the query window, the Rs 0 provider order per connector, the geo-lock, the anti-seller /
broker / competitor blocklists and the contact gate for the mode. The runner follows the plan; the dashboard shows it before a run."""
import re
from signal_platform.adapters import b2b_geo as geo, b2b_osm as osm, b2b_queries
from signal_platform.connectors.b2c_public_intent import lexicon, profile, queries as b2c_queries
from signal_platform.runtime import waves

MODES = ("b2b", "b2c_public_intent", "hybrid")
B2B, B2C = "b2b_business_discovery", "b2c_public_intent"
CONNECTORS = {"b2b": (B2B,), "b2c_public_intent": (B2C,), "hybrid": (B2B, B2C)}
PROVIDERS = {                                    # Rs 0 order per wave; paid search is used only while it still has quota
    B2B: (("serper", "ddg"), ("serper", "ddg"), ("news_rss", "osm"), ("serper", "ddg", "news_rss", "osm")),
    B2C: (("serper", "ddg", "reddit"), ("serper", "ddg", "reddit"), ("reddit", "news_rss"), ("serper", "ddg", "reddit", "news_rss")),
}
BROKER_WORDS = ("broker", "dealer", "agent", "consultant", "realty", "properties", "builders", "developers", "for sale", "booking open")
GATE = {"b2b": {"needs_one_of": ["email_mx_verified", "phone", "website"], "public_reply_link": False},
        "b2c_public_intent": {"needs_one_of": ["public_reply_link"], "public_reply_link": True, "contact": "only_if_posted_by_buyer"},
        "hybrid": {"b2b": "email_mx_verified|phone|website", "b2c": "public_reply_link"}}

def mode_of(raw):
    m = str(raw or "b2b").strip().lower()
    return {"b2c": "b2c_public_intent", "b2b": "b2b", "hybrid": "hybrid", "b2c_public_intent": "b2c_public_intent"}.get(m, "b2b")

def _localities(icp):
    out = []
    for loc in icp.get("target_locations") or []:
        inner = re.findall(r"\(([^)]*)\)", str(loc))
        out += [p.strip() for grp in inner for p in re.split(r"[,/&;]", grp) if p.strip()]
    return list(dict.fromkeys(out))

def _wave_icp(icp, w):
    """ICP overrides for wave index w (0-based). Wave 2 adds nearby localities as their own search places; wave 4 widens keywords to
    the offering words. The geo-lock (target_locations / country) never changes."""
    extra = {}
    if w in (1, 3):
        locs = _localities(icp)
        if locs: extra["target_keywords"] = list(dict.fromkeys(list(icp.get("target_keywords") or []) + [f"{k}" for k in locs]))[:30]
    if w == 3 and icp.get("client_offering"):
        words = [x for x in re.findall(r"[A-Za-z]{4,}", str(icp["client_offering"])) if x.lower() not in profile.STOP]
        extra["target_keywords"] = list(dict.fromkeys(list(extra.get("target_keywords") or icp.get("target_keywords") or []) + words[:6]))[:30]
    return extra

def _queries(icp, name, w, cap):
    if name == B2C:
        prof = profile.build(icp)
        return [q for q, _scope in b2c_queries.build(prof, waves.rnd(w, 0), cap)]
    return [q for _k, q, _c, _s in b2b_queries.build(icp, cap, start=waves.rnd(w, 0) * cap)]

def plan(icp, mode=None, connectors=None, max_waves=None, target=None):
    """dict with mode, target, connectors, geo_lock, blocklists, contact_gate and one entry per wave."""
    from signal_platform.packs import registry
    icp = registry.apply(icp or {})
    m = mode_of(mode or icp.get("mode"))
    names = [c for c in (connectors or CONNECTORS[m]) if c in (B2B, B2C)] or list(CONNECTORS[m])
    n = waves.total(max_waves if max_waves is not None else icp.get("max_waves"))
    tgt = int(target or icp.get("target_lead_count") or 25)
    comp = [str(x).strip().lower() for x in icp.get("competitors") or [] if str(x).strip()]
    out = {"mode": m, "target": tgt, "connectors": names, "total_waves": n,
           "geo_lock": {"country": geo.country(icp), "locations": list(icp.get("target_locations") or []), "places": osm.cities(icp)},
           "blocklists": {"portals": list(dict.fromkeys(list(lexicon.PORTALS) + list((icp.get("_pack") or {}).get("portals") or ()))), "broker_words": list(BROKER_WORDS), "competitors": comp},
           "contact_gate": GATE[m], "waves": []}
    for w in range(n):
        wi = {**icp, **_wave_icp(icp, w)}
        out["waves"].append({"n": w + 1, "name": waves.NAMES[w], "icp": _wave_icp(icp, w),
                             "providers": {c: list(PROVIDERS[c][w]) for c in names},
                             "queries": {c: _queries(wi, c, w, 6) for c in names}})
    return out
