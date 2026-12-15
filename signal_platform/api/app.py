"""FastAPI gateway. Run: SIGNAL_APP_DSN=... JWT_SECRET=... uvicorn signal_platform.api.app:create_app --factory"""
import contextlib, logging, os
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from signal_platform import __version__
from signal_platform.api import deps, routes_core, routes_campaigns, routes_stream, routes_leads, routes_data, routes_admin, routes_dev, routes_insights, routes_integrations, routes_crm, routes_clients, routes_runs, routes_qa, routes_companies
from signal_platform.runtime import embed

log = logging.getLogger("signal.api")

@contextlib.asynccontextmanager
async def _lifespan(app):
    embed.start(app)                      # embedded campaign worker (off under SIGNAL_TESTS=1 or SIGNAL_WORKER=0)
    yield
    if getattr(app.state, "worker_stop", None): app.state.worker_stop.set()

def _log_redis(redis):
    """One WARNING line (visible on Render) saying whether the outbox publishes to Redis or silently has none."""
    try:
        log.warning("redis: %s", "connected" if redis is not None and redis.ping() else "NOT configured (SIGNAL_REDIS_URL/REDIS_URL unset)")
    except Exception as e:
        log.warning("redis: ping failed (%s)", type(e).__name__)

def create_app(settings=None, redis=None):
    app = FastAPI(title="The Signal API", version=__version__, lifespan=_lifespan)
    app.state.settings = settings or deps.Settings.from_env()
    if redis is None and app.state.settings.redis_url:
        import redis as redislib
        redis = redislib.Redis.from_url(app.state.settings.redis_url, decode_responses=True, socket_timeout=20)
    app.state.redis = redis
    _log_redis(redis)
    origins = [o for o in os.environ.get("SIGNAL_WEB_ORIGINS", "http://localhost:3000").split(",") if o]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Last-Event-ID"])
    for r in (routes_core, routes_campaigns, routes_stream, routes_leads, routes_data, routes_admin, routes_dev, routes_insights, routes_integrations, routes_crm, routes_clients, routes_runs, routes_qa, routes_companies):
        app.include_router(r.router)

    @app.exception_handler(Exception)
    async def _internal(request: Request, exc: Exception):
        """Unexpected errors: fixed body, no message / stack / DSN / host ever leaves the API; only the type is logged."""
        log.error("unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path)
        return JSONResponse({"detail": "Internal error"}, status_code=500)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "version": __version__}
    return app
