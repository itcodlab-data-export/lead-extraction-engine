"""A kept buyer post -> the Signal item the runner saves. The only identifier is the public thread URL (profile_url); there is no email, no phone and
no private data. The public handle (if the post shows one) lives only inside the lead's outreach JSON in the tenant's database, and so does
public_contact_in_post: a phone / email the buyer published in the SAME comment that asks to be contacted (never looked up, never logged)."""
from signal_platform.connectors.b2c_buyer import payload
from signal_platform.connectors.b2c_public_intent import platforms
from signal_platform.connectors.b2c_public_intent.profile import NAME

COUNTRY = {"IN": "INDIA", "US": "US"}
KEYS = ("platform", "public_handle", "post_date", "freshness_badge", "date_confidence", "score", "tier", "signal_reason_type", "pain_or_achievement",
        "matched_terms", "evidence_snippet", "source_url", "outreach_hook", "buyer_quote", "parent_context", "post_kind", "public_contact_in_post",
        "discovery", "sub_niche") + payload.KEYS                     # b2c_buyer rich payload (handle, permalink, quote, detected_*, reasons)

def _icp_phrase(icp):
    """One of the campaign's own keyword/segment phrases, verbatim, so the runner's generic ICP-relevance filter recognises this
    campaign's own signal (classify.judge already did the real buyer-intent filtering; this never changes what gets kept)."""
    icp = icp or {}
    phrase = next(iter(icp.get("target_keywords") or []), None) or next(iter(icp.get("target_buyer_segments") or []), None)
    return str(phrase or "")

def build(prof, lead, icp=None):
    return {"source_platform": NAME, "source_url": lead["source_url"], "company": f"{lead['platform']} public thread", "country": COUNTRY.get(prof["country"], ""),
            "people": [], "signal": f"{lead['tier']} {lead['signal_reason_type']} | {lead['title']} | {_icp_phrase(icp)}", "evidence": lead["source_url"],
            "domain_hint": platforms.host(lead["source_url"]), "contact": {"profile_url": lead["canon"]}, "occurred_at": lead["occurred_at"],
            "intent_signal_type": lead["signal_reason_type"], "intent_score": lead["score"], "outreach": {k: lead.get(k) for k in KEYS},
            "quality": lead.get("quality")}
