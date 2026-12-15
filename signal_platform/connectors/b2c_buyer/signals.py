"""Buyer-intent and reject signals in ONE public text (pure). Input is already glossed (hindi.gloss) and lower-cased. Each detector returns
the matched words (for plain qualification reasons) or None. Patterns describe how buyers, sellers and spammers write, never accounts or sites."""
import re
from signal_platform.connectors.b2c_public_intent import lexicon as lx
from signal_platform.connectors.b2c_public_intent import profile as pf

READY = re.compile(r"\b(?:want(?:s)? to (?:buy|purchase|book)|wanna buy|ready to (?:buy|book|pay)|planning to (?:buy|purchase|book)|"
                   r"plan(?:s)? to (?:buy|purchase)|about to (?:buy|book)|looking (?:for|to buy)(?! (?:buyers|customers|clients))|need (?:a|an|to buy)|"
                   r"(?:mujhe|hume|humko|hamein)\s+(?:bhi\s+)?(?:\w+\s+){0,3}chahiye|lena hai|kharidna (?:hai|chahta|chahte|chahti)|book karna|"
                   r"token (?:dena|amount kitna)|final karna|interested|intrested)\b", re.I)
PRICE = re.compile(r"\b(?:rates?|price|prices|cost|kitne|kitna|kitni|kya rate|rate per sq\.?\s?f(?:ee)?t|per sqft|how much)\b", re.I)
VISIT = re.compile(r"\b(?:site visit|visit (?:karna|krna|chahiye|possible|kab|the site|this weekend|tomorrow)|can (?:i|we) visit|dekhne (?:aana|aa sakte)|"
                   r"show (?:me )?the (?:plot|flat|site|property))\b", re.I)
LOAN = re.compile(r"\b(?:loan|emi|bank (?:loan|finance)|home loan|down ?payment)\b", re.I)
CONTACT = re.compile(r"\b(?:send (?:me )?(?:the )?details|details (?:please|pls|plz|bhejo|share|send)|share (?:the )?(?:brochure|details|location|map|layout|number)|"
                     r"contact (?:number|no\.?|details)|(?:call|ring) me|whats\s?app (?:me|karo|kijiye|kro)|number (?:do|dijiye|please|pls|bhejo)|"
                     r"dm (?:me )?(?:details|price|rate)|brochure)\b", re.I)
LOCATION_ASK = re.compile(r"\blocation\s*(?:kya|kaha|kahan|please|pls)\b|\blocation\s*\?|\bkahan? (?:hai|par)\b|\bexact location\b|\bwhere (?:is|exactly)\b|\baddress\b", re.I)
QUESTION = re.compile(r"\?|\b(?:kya|kitna|kitne|kab|kaise|kahan|which|what|where|how|should i|can i|is it)\b", re.I)
LINK = re.compile(r"https?://|www\.|\.(?:com|in|net|org|co|xyz|link)/|\bt\.me/", re.I)
SPAM = re.compile(r"\b(?:subscribe|check (?:out )?my (?:channel|page|profile|video)|join (?:my|our) (?:group|channel)|"
                  r"earn (?:money|rs|₹)|work from home|crypto|bitcoin|forex|investment plan|guaranteed returns?|click (?:the )?link|link in bio|"
                  r"giveaway|free gift|loan (?:approval )?in \d+ (?:min|hours?)|instant loan)\b", re.I)
EMOJI_ONLY = re.compile(r"^[\W_]+$")
REPEAT = re.compile(r"([^\W\d_])\1{7,}")                 # "heyyyyyyyyy" style bait; punctuation runs are fine
AGENT = re.compile(r"\b(?:we have|i have|also have|we deal|i deal|we sell|i sell|we provide|our (?:project|layout|company|firm|agency|site)|"
                   r"call (?:us|now|for (?:best )?(?:price|deal))|contact us|property consultant|channel partner|agent here)\b", re.I)   # a seller speaking
OFFER = re.compile(r"\b(?:available (?:plots?|flats?)|(?:plots?|flats?) available|bookings? open|best deal|for sale|resale (?:plots?|flats?) available)\b", re.I)

def budget(t, prof=None):
    """(lakh value, words) for the first amount in the text; ('', 'budget') when only the word budget appears; None otherwise."""
    vals = pf.money_values(t)
    if vals:
        m = pf.MONEY.search(t) or pf.INDIAN_DIGITS.search(t)
        return vals[0], (m.group(0) if m else f"{vals[0]:g} lakh")
    return (None, "budget") if re.search(r"\b(?:my|our|mera|hamara)?\s*budget\b", t) else None

def places(t, prof):
    """Campaign places named in the text, localities first and the longest name first; [] without a campaign profile."""
    if not prof: return []
    hit = lambda w: re.search(r"\b" + re.escape(w) + r"\b", t)
    skip = set(prof.get("legal") or ())                                 # an approval body (NMRDA, RERA) is not a place
    found = [w for w in list(prof.get("corridors") or ()) + list(prof.get("cities") or ()) if w not in skip and hit(w)]
    city = set(prof.get("cities") or ())
    return sorted(found, key=lambda w: (w in city, -len(w)))          # localities before the city, "wardha road" before "wardha"

def found(rx, t):
    m = rx.search(t)
    return m.group(0).strip() if m else None

def buyer_signals(t, prof=None):
    """{signal: matched words} for: budget, location, location_ask, price, visit, comparison, ready_to_buy, loan, contact_request, question, first_person."""
    out = {"ready_to_buy": found(READY, t) or found(lx.ACTIVE, t), "price": found(PRICE, t), "visit": found(VISIT, t), "loan": found(LOAN, t),
           "comparison": found(lx.COMPARE, t), "contact_request": found(CONTACT, t) or found(lx.CONTACT_ASK, t),
           "question": found(QUESTION, t), "first_person": found(lx.FIRST_PERSON, t), "advice": found(lx.SEEKING, t)}
    b = budget(t, prof)
    if b: out["budget"] = b[1]
    loc = places(t, prof)
    if loc: out["location"] = loc[0]
    if LOCATION_ASK.search(t): out["location_ask"] = found(LOCATION_ASK, t)
    return {k: v for k, v in out.items() if v}

def reject(t, host="", prof=None, *, uploader=False, pinned=False, comment=True):
    """The hard reject reason for this text, or None: uploader | portal | spam | broker | seller | passive (empty / praise only).
    A link counts as spam only in a comment (a post may link the project its writer is asking about)."""
    if uploader or pinned: return "uploader"
    portals = lx.PORTALS + tuple((prof or {}).get("portals") or ())
    if host and any(host == d or host.endswith("." + d) for d in portals): return "portal"
    if not t.strip() or EMOJI_ONLY.match(t) or lx.GENERIC_COMMENT.search(t): return "passive"
    if SPAM.search(t) or REPEAT.search(t) or (comment and LINK.search(t)): return "spam"
    asks = READY.search(t) or lx.BUYER_ASK.search(t) or lx.BUYER_COMMENT.search(t) or "?" in t
    if lx.BROKER_COMMENT.search(t) or (AGENT.search(t) and not (READY.search(t) or lx.BUYER_ASK.search(t))) or (OFFER.search(t) and not asks): return "broker"
    if sum(1 for p in lx.SELLER if p.search(t)) >= 2: return "seller"
    return None
