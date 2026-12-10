"""Quality filters for discovered companies (pure functions, no I/O): marketplace/directory pages, sellers of the client's own offering
(competitors) and unusable role mailboxes. Everything is derived from page text and the ICP itself, never from site lists."""
import re

DIRECTORY = re.compile(r"list your (?:business|company|products?)|post (?:your )?(?:buy ?lead|requirement)|find (?:verified )?(?:suppliers|buyers)|"
                       r"buyers? (?:and|&) suppliers?|get (?:free )?quotes? from|b2b (?:marketplace|portal|platform)|trade portal|business directory|"
                       r"online marketplace|classifieds|yellow pages|join (?:as|now as) (?:a )?(?:seller|supplier)|sell on our|verified sellers", re.I)
DIR_NAME = re.compile(r"vyapar|bazaar|mandi|marketplace|directory|dial4|exportmarket|tradeindia|yellowpages|listing|classified", re.I)
ROLE_BAD = re.compile(r"^(?:compliance|grievance|careers?|jobs?|hr|recruit\w*|support|help|privacy|legal|abuse|press|media|billing|accounts?|"
                      r"complaints?|feedback|webmaster|admin|postmaster|unsubscribe)@", re.I)
GENERIC = frozenset({"bulk", "zone", "equipment", "supply", "supplier", "wholesale", "products", "services", "solutions"})

def is_directory(text, domain, name):
    return bool(DIRECTORY.search(text) or DIR_NAME.search(domain) or DIR_NAME.search(name))

def _seller_tokens(icp):
    segs = " ".join(map(str, icp.get("target_buyer_segments") or [])).lower()
    raw = " ".join(map(str, icp.get("target_keywords") or [])).lower()
    return {w for w in re.findall(r"[a-z]{4,}", raw) if w not in GENERIC and w[:5] not in segs}

BUYER_ID = re.compile(r"school|preschool|daycare|day care|creche|kindergarten|kids? ?zone|\bmall\b|wholesal|distribut|retail|\bmart\b|store|"
                      r"builders?|developers?|realt|infra|constructions?|properties|homes|\bhr\b|gifting", re.I)
MAKER = r"manufactur\w*|\bOEM\b|\bfabricat\w*|\bexporters? of\b"

def is_seller(icp, domain, name, text=""):
    """True only for a maker/OEM of the client's own offering, proven by the page text ('manufacturer ... play equipment').
    A name/domain with 'play' or 'toys' alone is never enough, and buyer-looking identities (preschool, wholesaler, retailer,
    builder, mall) are never sellers."""
    if BUYER_ID.search(name) or BUYER_ID.search(domain.split(".")[0]): return False
    toks = sorted(_seller_tokens(icp), key=len, reverse=True)
    if not toks or not text: return False
    t = "|".join(re.escape(w[:5]) + r"\w*" for w in toks)
    return bool(re.search(rf"(?:{MAKER})[^.|]{{0,70}}(?:{t})|(?:{t})[^.|]{{0,50}}(?:{MAKER})", text, re.I))

def mailbox_ok(email, domain):
    """Outreach-grade mailbox: not a role mailbox (compliance@, careers@ ...) and on the company's own domain."""
    return bool(email) and not ROLE_BAD.match(email) and email.split("@")[1].endswith(domain.removeprefix("www."))
