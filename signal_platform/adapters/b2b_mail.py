"""Email hygiene for the B2B discovery connector: Cloudflare email-protection decode, syntax, disposable / no-reply block and an
MX check (DNS only, no SMTP, so safe on shared hosting). Never raises; an unverifiable address is simply dropped."""
import re
from functools import lru_cache
import dns.exception, dns.resolver

SYNTAX = re.compile(r"^[a-z0-9._%+\-]{1,64}@[a-z0-9\-]{1,63}(?:\.[a-z0-9\-]{1,63})*\.[a-z]{2,10}$")
NOREPLY = re.compile(r"^(no[-_.]?reply|donotreply|do[-_.]not[-_.]reply|mailer[-_.]daemon|postmaster|abuse|privacy|dpo|webmaster|unsubscribe)@")
DISPOSABLE = ("mailinator.", "guerrillamail.", "10minutemail.", "tempmail.", "yopmail.", "trashmail.", "sharklasers.", "getnada.", "dispostable.")

def cf_decode(hexstr):
    """Cloudflare data-cfemail / email-protection#<hex>: first byte is the XOR key."""
    try:
        b = bytes.fromhex(hexstr.strip())
        return "".join(chr(c ^ b[0]) for c in b[1:])
    except (ValueError, IndexError):
        return ""

def cf_emails(soup):
    out = [cf_decode(t.get("data-cfemail", "")) for t in soup.select("[data-cfemail]")]
    out += [cf_decode(a["href"].split("#", 1)[1]) for a in soup.select("a[href*='email-protection#']")]
    return [e for e in out if "@" in e]

@lru_cache(maxsize=2048)
def mx_ok(domain):
    try:
        return bool(dns.resolver.resolve(domain, "MX", lifetime=3))
    except (dns.exception.DNSException, ValueError):
        return False

def valid(email):
    e = (email or "").strip().lower()
    if not SYNTAX.match(e) or NOREPLY.match(e) or any(d in e.split("@")[1] for d in DISPOSABLE): return False
    return mx_ok(e.split("@")[1])
