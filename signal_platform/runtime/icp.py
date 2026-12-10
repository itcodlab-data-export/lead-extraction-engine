"""ICP relevance filter for the campaign runner. Keeps only items whose text names a campaign keyword or buyer segment.
Segment phrases need 2+ words, or one specific word (6+ letters, not in GENERIC: "developers" would match unrelated
hiring signals); explicit keywords may be any length. Pure functions, no I/O. An empty ICP means "no filter" (every item is relevant)."""
import re

GENERIC = frozenset({"developers", "builders", "buyers", "companies", "business", "agencies", "retailers", "managers", "founders", "owners"})

def _norm(s):
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", str(s or "").lower().replace("-", " ")).split())

def _stem(w):
    return w[:-1] if len(w) > 3 and w.endswith("s") else w

def phrases(icp):
    """Searchable phrases from target_keywords (any length) and target_buyer_segments (2+ words, split on ; / , & and " and ")."""
    out = set()
    for k in (icp or {}).get("target_keywords") or []:
        if _norm(k): out.add(_norm(k))
    for seg in (icp or {}).get("target_buyer_segments") or []:
        for part in re.split(r"[;/,&]|\band\b", str(seg)):
            n = _norm(part)
            if len(n.split()) >= 2 or (len(n) >= 6 and n not in GENERIC): out.add(n)
    return sorted(out)

def build(icp):
    """Compiled matcher: callable(text) -> True/False. No phrases => always True."""
    pats = [re.compile(r"\b" + r"\s+".join(re.escape(_stem(w)) + "s?" for w in p.split()) + r"\b") for p in phrases(icp)]
    if not pats: return lambda text: True
    return lambda text: any(p.search(_norm(text)) for p in pats)

def item_text(item):
    return " ".join(str(item.get(k) or "") for k in ("company_name", "signal", "domain_hint"))
