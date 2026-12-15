"""Rich B2C lead payload (pure). fields(post, lead, verdict) -> the extra keys stored in a buyer lead's outreach JSON:
buyer_handle, platform, source_permalink (the post / comment's own public URL, &lc= for YouTube), verbatim_quote (the buyer's words, any
phone / email hidden), detected_intent_summary, detected_budget, detected_locality, intent_score (this classifier's 0-100), qualification_reasons,
language, voluntary_contact and qa_status ("unchecked" at discovery; the contacts.qa_status column stays the real QA result). voluntary_contact is the writer's OWN phone / email only when
the SAME comment asks to be contacted ("call me", "whatsapp me", "my number"); feed / search posts never keep one (as before). It is never
looked up, never guessed and never logged."""
from signal_platform.connectors.b2c_public_intent import lexicon as lx, outreach as ou, platforms

KEYS = ("buyer_handle", "source_permalink", "verbatim_quote", "detected_intent_summary", "detected_budget", "detected_locality",
        "qualification_reasons", "language", "voluntary_contact", "qa_status", "buyer_intent_score")
QUOTE = 300

def voluntary_contact(raw):
    """The writer's own phone / email when the same text asks to be contacted, else None."""
    raw = str(raw or "")
    if not lx.CONTACT_ASK.search(raw): return None
    m = ou._PHONE.search(raw) or ou._MAIL.search(raw)
    return m.group(0).strip() if m else None

def quote(raw):
    body = ou.redact(ou.clean(raw))
    return body[:QUOTE].rsplit(" ", 1)[0] if len(body) > QUOTE else body

def fields(post, lead, verdict):
    """The payload keys for one kept lead. `lead` is the connector's lead dict (handle / platform / URL already set); `verdict` an intent.Verdict
    (intent.qualify for a kept lead)."""
    raw = post.get("snippet") or post.get("title") or ""
    url = post.get("url") or lead.get("source_url") or ""
    return {"buyer_handle": lead.get("public_handle") or post.get("handle") or platforms.ANON, "platform": lead.get("platform") or platforms.name(url),
            "source_permalink": url, "verbatim_quote": quote(raw), "detected_intent_summary": verdict.summary or lead.get("pain_or_achievement") or "",
            "detected_budget": verdict.detected_budget, "detected_locality": verdict.detected_locality,
            "qualification_reasons": list(verdict.qualification_reasons), "language": verdict.language,
            "voluntary_contact": voluntary_contact(raw) if post.get("kind") == "comment" else None, "qa_status": "unchecked", "buyer_intent_score": verdict.intent_score}
