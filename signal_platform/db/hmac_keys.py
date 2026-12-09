"""Keyed HMAC-SHA256 for identifiers. Keys come only from env; a missing key fails closed (never a default).
CONTACT_LOCK_HMAC_KEY -> anti-saturation locks, suppression, blocklist. ERASURE_HMAC_KEY -> erasure tombstones."""
import hashlib, hmac, os, re
from urllib.parse import urlsplit

class MissingKeyError(RuntimeError):
    """A required HMAC key is not configured."""

def _key(name):
    v = os.environ.get(name, "")
    if len(v) < 32: raise MissingKeyError(f"{name} is not set (min 32 chars)")
    return v.encode()

def norm_email(e):
    if not e: return None
    e = e.strip().lower()
    local, _, dom = e.partition("@")
    if not local or "." not in dom: return None
    if dom in ("gmail.com", "googlemail.com"): local = local.split("+")[0].replace(".", ""); dom = "gmail.com"
    return f"{local}@{dom}"

def norm_phone(p):
    if not p: return None
    d = re.sub(r"[^\d+]", "", p)
    if not d.startswith("+"): return None          # E.164 only; callers add country code first
    return d if re.fullmatch(r"\+[1-9]\d{7,14}", d) else None

def norm_profile(u):
    if not u: return None
    s = urlsplit(u.strip().lower())
    host = s.netloc.removeprefix("www.").removeprefix("in.")
    path = s.path.rstrip("/")
    return f"{host}{path}" if host and path else None

def norm_domain(d):
    if not d: return None
    d = d.strip().lower()
    d = urlsplit(d).netloc or d
    return d.removeprefix("www.").split("/")[0] or None

def _mac(key_name, kind, value):
    return hmac.new(_key(key_name), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()

def lock_hmac(kind, value):
    return _mac("CONTACT_LOCK_HMAC_KEY", kind, value)

def erasure_hmac(kind, value):
    return _mac("ERASURE_HMAC_KEY", kind, value)

def erasure_key_version():
    return int(os.environ.get("ERASURE_HMAC_KEY_VERSION", "1"))

def identity(email=None, phone=None, profile_url=None):
    """Normalised identifiers as [(kind, value)] (EMAIL/PHONE/PROFILE), skipping empty ones."""
    out = [("EMAIL", norm_email(email)), ("PHONE", norm_phone(phone)), ("PROFILE", norm_profile(profile_url))]
    return [(k, v) for k, v in out if v]

def lock_hmacs(ids):
    return sorted(lock_hmac(k, v) for k, v in ids)

def erasure_hmacs(ids):
    return sorted(erasure_hmac(k, v) for k, v in ids)
