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

def is_seller(icp, domain, name):
    """True when the company's own name/domain carries the client's keyword words (a competitor/maker, not a buyer)."""
    ident = re.sub(r"[^a-z]", "", (domain.split(".")[0] + name).lower())
    return any(w[:5] in ident for w in _seller_tokens(icp))

def mailbox_ok(email, domain):
    """Outreach-grade mailbox: not a role mailbox (compliance@, careers@ ...) and on the company's own domain."""
    return bool(email) and not ROLE_BAD.match(email) and email.split("@")[1].endswith(domain.removeprefix("www."))
