"""Buyer-vs-seller scoring for discovered companies (pure functions, no I/O). A lead is kept only when ALL four pillars hold:
buyer-segment fit (the BUYER's own words, never the seller's product word), concrete buying-trigger evidence, hard target-country proof
and an actionable first-party contact; total score must reach THRESHOLD. Trigger patterns are generic buying signals, not site lists."""
import re
from signal_platform.adapters import b2b_filter as filt, b2b_geo as geo, b2b_identity as ident, b2b_niche as niche, b2b_web as web

THRESHOLD = 65
TRIGGERS = (
    ("new_launch", r"new launch|now launching|launched|upcoming project|ongoing project|new project|pre[- ]?launch|now open|grand opening|opening soon|inaugurat\w+|new (?:branch|centre|center|campus|outlet)"),
    ("bulk_procurement", r"bulk (?:orders?|enquir\w+|supply|purchase)|corporate gifting|gift hampers?|wholesale|distributors?|b2b|vendor registration|procurement|\brfq\b|tenders?"),
    ("expansion_hiring", r"franchise|expansion|expanding|multiple branches|(?:we(?:'|’)?re|we are) hiring|now hiring|current openings|join our team"))
TYPES = tuple(t for t, _ in TRIGGERS)
STOP = frozenset({"buyers", "buyer", "companies", "company", "business", "india", "private", "limited", "other", "services", "clients"})

def _parts(icp):
    segs = icp.get("target_buyer_segments") or icp.get("target_keywords") or []
    return [p.strip() for s in segs for p in re.split(r"[/&,;]", str(s)) if len(p.strip()) > 2]

def segment_fit(icp, text):
    """(points 0-30, matched segment label). Only the segment's CORE words count ("Toy Wholesalers" -> toy; generic modifiers like wholesalers,
    distributors, suppliers never match on their own); short words match whole words. 2+ core-word segments need most of their words;
    one-core-word segments earn at most 15."""
    t, best = text.lower(), (0, "")
    for part in _parts(icp):
        ws = [w for w in niche.words(part) if w not in STOP]
        if not ws: continue
        hit = niche.hits(ws, t) / len(ws)
        pts = 0 if hit < 0.5 else 30 if (hit >= 0.99 and len(ws) > 1) else 20 if len(ws) > 1 else 15
        if pts > best[0]: best = (pts, part)
    return best

def trigger(text):
    """(points 0-30, first trigger type, evidence snippet around the match, number of trigger types hit)."""
    hits = [(t, m) for t, p in TRIGGERS if (m := re.search(p, text, re.I))]
    if not hits: return 0, "", "", 0
    t, m = hits[0]
    snip = " ".join(text[max(0, m.start() - 70): m.end() + 90].split())
    return (20, 25, 30)[len(hits) - 1], t, snip, len(hits)

def judge(icp, cc, cand, got, why=None, rules=None):
    """Returns {type, snippet, score, segment, phone, email, seg_pts, tr_pts} for an outreach-ready buyer, else None. When `why` (a list)
    is given, a rejection appends its drop reason (runtime/progress.DROPS key); `rules` (a list) gets the exact rule inside that gate (F14 audit)."""
    rules = getattr(why, "rules", rules)            # a Why list from b2b_discovery carries its own rule list
    def no(reason, rule=""):
        if why is not None: why.append(reason)
        if rules is not None: rules.append(rule or reason)
    d = web.domain(got.get("website") or cand["root"])
    phone = got.get("phone") or web.e164(cand.get("phone") or "")
    text = " ".join((got.get("title", ""), got.get("text", ""), got.get("body", ""), cand.get("snippet", ""), cand.get("addr", ""), d))
    name = got.get("name") or re.split(r"\s[|\-–:]\s", got.get("title", ""))[0]
    email = got["email"] if filt.mailbox_ok(got.get("email", ""), d) else ""
    if not (email or phone):
        e = got.get("email") or ""
        return no("no_contact", ("role_mailbox" if filt.ROLE_BAD.match(e) else "email_not_own_domain") + "_no_phone" if e else "no_email_no_phone")
    if filt.is_directory(text, d, name): return no("directory_domain", "directory_words")
    if filt.is_seller(icp, d, name, text): return no("competitor", "seller_of_the_offering")
    own = (got.get("title", ""), name, d, got.get("text", ""), got.get("body", ""))
    if (kind := ident.intermediary(*own)): return no("broker_spam", kind)
    if niche.off_industry(icp, f"{got.get('title', '')} {name}", ident.zones(*own)[1], d):   # not the campaign's niche
        alien = niche.foreign(icp, f"{got.get('title', '')} {name}", d)
        return no("off_industry", "no_niche_words" if not niche.matches(icp, ident.zones(*own)[1]) else f"foreign_{alien.split()[0]}")
    if not ident.fit(icp, *own): return no("low_score", "segment_not_in_identity")   # the segment must describe the company itself
    if not geo.proof(cc, d, text, phone): return no("off_geo", "no_country_proof")
    seg_pts, seg = segment_fit(icp, text)
    tr_pts, typ, snip, _ = trigger(text)
    if not (seg_pts and tr_pts): return no("low_score", "no_segment" if not seg_pts else "no_buying_trigger")
    score = seg_pts + tr_pts + 20 + (20 if email else 12)
    return {"type": typ, "snippet": snip, "score": score, "segment": seg, "phone": phone, "email": email, "icp": icp, "text": text,
            "seg_pts": seg_pts, "tr_pts": tr_pts, "niche": [w for w in niche.core_terms(icp) if niche.hits([w], ident.zones(*own)[1])][:6]} if score >= THRESHOLD else no("low_score", f"score_below_{THRESHOLD}")
