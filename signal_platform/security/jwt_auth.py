"""Signed JWT (HS256) issue/verify (SIG-01). tenant_id and role come ONLY from a verified token.
JWT_SECRET from env (min 32 chars) - missing/short secret fails closed."""
import dataclasses, datetime as dt, hashlib, hmac, os, secrets, uuid
import jwt

ISSUER, AUDIENCE = "the-signal", "the-signal-api"
ROLES = ("SUPER_ADMIN", "TENANT_ADMIN", "MEMBER")

class AuthError(Exception):
    """Token missing, invalid, expired or with bad claims."""

@dataclasses.dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    role: str

def _secret():
    s = os.environ.get("JWT_SECRET", "")
    if len(s) < 32: raise AuthError("server auth not configured")
    return s

MAX_SESSION_MIN = 43200                  # 30 days: owner asked for a dashboard that does not log out every hour

def session_minutes():
    """Dashboard sign-in lifetime in minutes: SIGNAL_SESSION_TTL_MIN (default 30 days), clamped to 5 min .. 30 days."""
    try:
        v = int(os.environ.get("SIGNAL_SESSION_TTL_MIN", "") or MAX_SESSION_MIN)
    except ValueError:
        v = MAX_SESSION_MIN
    return max(5, min(v, MAX_SESSION_MIN))

def issue(user_id, tenant_id, role, ttl_minutes=None):
    if role not in ROLES: raise ValueError("bad role")
    if ttl_minutes is None: ttl_minutes = session_minutes()
    now = dt.datetime.now(dt.timezone.utc)
    claims = {"sub": str(user_id), "tid": str(uuid.UUID(str(tenant_id))), "role": role, "iss": ISSUER, "aud": AUDIENCE,
              "iat": now, "exp": now + dt.timedelta(minutes=ttl_minutes), "jti": secrets.token_hex(8)}
    return jwt.encode(claims, _secret(), algorithm="HS256")

def verify(token):
    try:
        c = jwt.decode(token, _secret(), algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER,
                       options={"require": ["exp", "iat", "sub", "tid", "role", "iss", "aud"]})
    except jwt.PyJWTError as e:
        raise AuthError("invalid token") from e
    if c["role"] not in ROLES: raise AuthError("invalid role")
    try:
        tid = str(uuid.UUID(c["tid"]))
    except ValueError as e:
        raise AuthError("invalid tenant") from e
    return Principal(c["sub"], tid, c["role"])

def hash_password(pw):
    salt = secrets.token_bytes(16)
    d = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${d.hex()}"

def check_password(pw, stored):
    try:
        _, salt, digest = stored.split("$")
    except (ValueError, AttributeError):
        return False
    d = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(d.hex(), digest)
