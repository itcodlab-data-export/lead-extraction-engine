"""Request dependencies: settings, DB connection, Redis, and the authenticated Principal.
Identity comes ONLY from the verified Bearer JWT (SIG-01). No other request header is consulted for tenant or role."""
import dataclasses, os
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from signal_platform.db import session
from signal_platform.security import jwt_auth

@dataclasses.dataclass
class Settings:
    app_dsn: str
    redis_url: str | None = None
    docs_dir: str = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "signal")

    @classmethod
    def from_env(cls):
        dsn = os.environ.get("SIGNAL_APP_DSN")
        if not dsn: raise RuntimeError("SIGNAL_APP_DSN not set")
        return cls(app_dsn=dsn, redis_url=os.environ.get("SIGNAL_REDIS_URL") or os.environ.get("REDIS_URL"))

_bearer = HTTPBearer(auto_error=False)

def settings(request: Request) -> Settings:
    return request.app.state.settings

def conn(s: Settings = Depends(settings)):
    c = session.connect(s.app_dsn)
    try:
        yield c
    finally:
        c.close()

def redis_client(request: Request):
    return getattr(request.app.state, "redis", None)

def principal(cred: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> jwt_auth.Principal:
    if cred is None or cred.scheme.lower() != "bearer": raise HTTPException(401, "missing bearer token")
    try:
        return jwt_auth.verify(cred.credentials)
    except jwt_auth.AuthError:
        raise HTTPException(401, "invalid token") from None

def require(*roles):
    def dep(p: jwt_auth.Principal = Depends(principal)):
        if p.role not in roles: raise HTTPException(403, "forbidden for this role")
        return p
    return dep

ANY_ROLE = require("SUPER_ADMIN", "TENANT_ADMIN", "MEMBER")
ADMINS = require("SUPER_ADMIN", "TENANT_ADMIN")
SUPER = require("SUPER_ADMIN")
