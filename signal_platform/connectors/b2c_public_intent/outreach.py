"""Actionable outreach intelligence for one public buyer post (pure, no I/O): why this lead, the buyer's need in 1-2 lines, matched terms,
a cleaned evidence excerpt and a helpful, non-spammy reply/DM opener. Everything is derived from the post and the campaign; nothing invented."""
import html, re
from signal_platform.connectors.b2c_public_intent import lexicon as lx, score as sc

def clean(text):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(str(text or ""))).split())

_MAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?!\d)")

def redact(text):
    """Public posts sometimes contain the writer's own phone / email: never stored or shown (public URL + handle only)."""
    return _PHONE.sub("[phone hidden]", _MAIL.sub("[email hidden]", text or ""))

def reason(prof, t, budget):
    if prof["legal"] and any(re.search(r"\b" + k + r"\b", t) for k in prof["legal"]) and lx.DOUBT.search(t):
        return f"{prof['legal'][0].upper()} / Legal Verification Doubt"
    if lx.COMPARE.search(t): return "Area Comparison"
    if budget and prof["budget"]: return f"Budget Match ({round(prof['budget'][2] * 0.8):g}–{round(prof['budget'][2] * 1.2):g}L)"
    if lx.INVEST.search(t): return "Investment Intent"
    return f"Active {(prof['assets'] or ['buyer'])[0].title()} Search"

def _stage(t):
    m = lx.ACTIVE.search(t)
    s = m.group(0).lower() if m else ""
    return "comparing" if lx.COMPARE.search(t) else "planning to buy" if s.startswith(("plan", "ready", "about")) else "wants to buy" if s.startswith(("want", "wanna")) else "looking for" if s else "asking about"

OPENER = {"legal": "Hi, saw your question on verifying a {a}{near}. Checking the layout approval, title and registry history usually settles it - happy to share a simple checklist, no pressure.",
          "compare": "Hi, saw you're comparing areas for a {a}{near}{amt}. Happy to share what buyers in this range usually weigh (access, approvals, resale) - no pressure.",
          "invest": "Hi, saw your question on investing in a {a}{near}. Happy to share how buyers judge growth corridors and approvals - no pressure.",
          "active": "Hi, saw you're searching for a {a}{near}{amt}. Happy to share a few sanctioned options and what to verify before booking - no pressure."}
CONCERN = {"legal": "wants to verify approvals, title and registry", "compare": "comparing areas before deciding", "invest": "weighing growth before investing", "active": "actively searching"}

def build(prof, t, why, budget, places, asset):
    a = (asset or ["property"])[0]
    near = f" near {', '.join(p.title() for p in places[:2])}" if places else ""
    amt = f" around ₹{budget:g}L" if budget else ""
    k = "legal" if "Legal" in why else "compare" if why == "Area Comparison" else "invest" if why == "Investment Intent" else "active"
    return {"pain_or_achievement": f"Buyer {_stage(t)} {a}{near}{amt}; {CONCERN[k]}."[:200], "outreach_hook": OPENER[k].format(a=a, near=near, amt=amt)[:320]}

def terms(prof, t, places, budget, asset):
    found = list(asset[:1]) + sc.words(t, prof["cities"]) + sc.words(t, prof["corridors"]) + sc.words(t, prof["legal"])
    if budget: found.append(f"{budget:g} lakh")
    m = lx.ACTIVE.search(t) or lx.SEEKING.search(t)
    if m: found.append(m.group(0).lower())
    return list(dict.fromkeys(found))[:10]
