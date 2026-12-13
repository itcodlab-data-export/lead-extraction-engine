"""Pack registry: `get(pack, sub)` -> the sub-niche dict (or None), `options()` -> the picker list for the campaign builder."""
from signal_platform.packs import in_home_construction

PACKS = {in_home_construction.NAME: in_home_construction}

def get(pack, sub=None):
    mod = PACKS.get(str(pack or ""))
    if not mod: return None
    sub = str(sub or "") or mod.DEFAULT
    return {**mod.SUB[sub], "sub_niche": sub, "pack": mod.NAME, "country": mod.COUNTRY} if sub in mod.SUB else None

def options():
    """[{pack, label, country, sub_niches: [{key, label, mode}]}] for the UI."""
    return [{"pack": m.NAME, "label": m.LABEL, "country": m.COUNTRY,
             "sub_niches": [{"key": k, "label": v["label"], "mode": v["mode"]} for k, v in m.SUB.items()]} for m in PACKS.values()]

def valid(pack, sub):
    return pack is None or get(pack, sub) is not None

COUNTRY_WORD = {"IN": "India"}

def apply(icp):
    """The campaign ICP with the pack's defaults filled in (only where the brief left them empty) and `_pack` = phrases / scopes / portals / dev.
    A brief without a pack (or an unknown one) is returned unchanged."""
    icp = dict(icp or {})
    pk = get(icp.get("industry_pack"), icp.get("sub_niche"))
    if not pk: return icp
    mod = PACKS[pk["pack"]]
    if not icp.get("target_keywords"): icp["target_keywords"] = list(pk["keywords"])
    if not icp.get("target_buyer_segments") and pk.get("segments"): icp["target_buyer_segments"] = list(pk["segments"])
    locs = [str(x) for x in icp.get("target_locations") or []]
    word = COUNTRY_WORD.get(mod.COUNTRY)
    if word and locs and not any(word.lower() in x.lower() for x in locs): icp["target_locations"] = locs[:-1] + [f"{locs[-1]}, {word}"]
    icp["_pack"] = {"pack": mod.NAME, "sub_niche": pk["sub_niche"], "phrases": list(pk["phrases"]), "scopes": list(mod.COMMUNITY),
                    "portals": list(mod.PORTALS), "dev": list(pk.get("dev") or ()),
                    "topic": list(pk.get("topic") or ()), "tours": list(pk.get("tours") or ())}
    return icp
