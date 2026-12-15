"""High-intent B2C buyer classifier and intent scorer (pure, no I/O). classify(text, ...) -> Verdict for ONE public post or comment in English,
Hinglish or Hindi (Devanagari is glossed first). A buyer is someone who asks to buy: budget, location, price, site visit, comparison,
ready-to-buy, loan or a contact request. Passive viewers (praise, emoji, thanks), spam, brokers, portals, sellers and the uploader are hard
rejected whatever else the text says. intent_score 0-100 adds fixed weights per signal; qualification_reasons say which signals counted."""
import re
from dataclasses import dataclass, field
from signal_platform.connectors.b2c_buyer import hindi, signals as sg

WEIGHTS = {"location_ask": 10, "ready_to_buy": 30, "budget": 20, "price": 15, "visit": 15, "contact_request": 10, "comparison": 10, "location": 10, "loan": 8,
           "advice": 6, "first_person": 5, "question": 5}
CORE = ("ready_to_buy", "budget", "price", "visit", "comparison", "contact_request", "loan", "location_ask")   # at least one is needed to count as a buyer
MIN_SCORE = 35
HINGLISH = re.compile(r"\b(?:kya|hai|hain|chahiye|kitna|kitne|kitni|mujhe|hume|karna|krna|milega|milegi|batao|bataiye|bhai|ji|kahan|kaha|"
                      r"lena|kharidna|wala|wali|nahi|bhi|sakte|kab|kaise)\b", re.I)
LABEL = {"ready_to_buy": "wants to buy", "budget": "budget", "price": "asks price", "visit": "asks for a site visit", "comparison": "comparing options",
         "contact_request": "asks to be contacted", "location": "location", "location_ask": "asks the location", "loan": "asks about loan / EMI", "advice": "asks for advice",
         "first_person": "writes about own purchase", "question": "asks a question"}

@dataclass
class Verdict:
    buyer: bool
    reject_reason: str | None
    language: str
    intent_score: int
    signals: dict = field(default_factory=dict)
    qualification_reasons: list = field(default_factory=list)
    detected_budget: float | None = None
    detected_locality: str | None = None
    summary: str = ""

def language(text):
    """'hi' (mostly Devanagari), 'hinglish' (Latin Hindi words) or 'en'."""
    t = str(text or "")
    letters = [c for c in t if c.isalpha()]
    if letters and sum(1 for c in letters if hindi.DEVANAGARI.match(c)) * 2 >= len(letters): return "hi"
    return "hinglish" if len(HINGLISH.findall(t)) >= 1 else "en"

def _reasons(sig):
    out = []
    for k in sorted(sig, key=lambda k: -WEIGHTS.get(k, 0)):
        out.append(f"{LABEL[k]}: {sig[k]}" if k in ("budget", "location") else f"{LABEL[k]} ({sig[k]})")
    return out[:6]

def summarize(sig, asset=None, budget=None, place=None):
    """'Buyer wants to buy and asks price for a plot near besa, budget 25 lakh' from the matched signals only (nothing invented)."""
    acts = [LABEL[k] for k in ("ready_to_buy", "price", "visit", "comparison", "loan", "contact_request", "location_ask") if k in sig][:3]
    what = f" for a {asset}" if asset else ""
    near = f" near {place.title()}" if place else ""
    amt = f", budget {budget:g} lakh" if budget else ""
    return (f"Buyer {' and '.join(acts) if acts else 'asks about buying'}{what}{near}{amt}")[:200]

def qualify(text, context="", *, prof=None):
    """Signals, score, reasons and summary for one text WITHOUT any reject (used for the payload of a lead the connector already kept)."""
    t, ctx = hindi.gloss(text).lower(), hindi.gloss(context).lower()
    sig = sg.buyer_signals(t, prof)
    if "location" not in sig and prof:
        near = sg.places(ctx, prof)
        if near: sig["location"] = near[0]
    b = sg.budget(t, prof)
    place = next(iter(sg.places(t, prof) or sg.places(ctx, prof)), None) if prof else None
    core = [w for x in (t, ctx) for w in (prof or {}).get("core") or () if re.search(r"\b" + re.escape(w) + r"\b", x)]
    core = [w[:-1] if w.endswith("s") and w[:-1] in core else w for w in core]           # "plots" -> "plot" when both are campaign words
    v = Verdict(buyer=True, reject_reason=None, language=language(text), intent_score=min(100, sum(WEIGHTS[k] for k in sig)), signals=sig,
                qualification_reasons=_reasons(sig), detected_budget=b[0] if b else None, detected_locality=place)
    v.summary = summarize(sig, core[0] if core else None, v.detected_budget, place)
    return v

def classify(text, context="", *, host="", prof=None, uploader=False, pinned=False, comment=True):
    """Verdict for one text. `context` (the parent video / thread title) only supplies place and asset when the text names none; it never makes a
    passive comment a buyer. `prof` is the campaign profile (places, assets, portals); without it location / asset come from the text alone."""
    why = sg.reject(hindi.gloss(text).lower(), host, prof, uploader=uploader, pinned=pinned, comment=comment)
    v = qualify(text, context, prof=prof)
    if not why and (not any(k in v.signals for k in CORE) or v.intent_score < MIN_SCORE): why = "passive"
    if why: v.buyer, v.reject_reason, v.intent_score, v.qualification_reasons, v.summary = False, why, 0, [], ""
    return v

VETO = {"spam": "generic", "broker": "seller", "seller": "seller", "portal": "portal", "uploader": "uploader"}

def veto(text, *, host="", prof=None, comment=True):
    """The connector's reason code ('generic' | 'seller' | 'portal' | 'uploader') when the text is spam, a broker / seller or a portal, else
    None. Passive / no-intent is left to the connector's own gates (it already requires a buyer ask), so a kept lead is never dropped for it.
    For a post (comment=False) only spam and portal count: a buyer's own post may name brokers ("is it safe to buy via a broker?")."""
    t = hindi.gloss(text).lower()
    why = sg.reject(t, host, prof, comment=comment)
    if not comment and why not in ("spam", "portal"): return None
    return VETO.get(why) if why != "passive" else None
