"""FastAPI gateway. Run: SIGNAL_APP_DSN=... JWT_SECRET=... uvicorn signal_platform.api.app:create_app --factory"""
import contextlib, os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from signal_platform import __version__
from signal_platform.api import deps, routes_core, routes_campaigns, routes_stream, routes_leads, routes_data, routes_admin, routes_dev, routes_insights, routes_integrations, routes_crm, routes_clients
from signal_platform.runtime import embed

@contextlib.asynccontextmanager
async def _lifespan(app):
    embed.start(app)                      # embedded campaign worker (off under SIGNAL_TESTS=1 or SIGNAL_WORKER=0)
    yield
    if getattr(app.state, "worker_stop", None): app.state.worker_stop.set()

def create_app(settings=None, redis=None):
    app = FastAPI(title="The Signal API", version=__version__, lifespan=_lifespan)
    app.state.settings = settings or deps.Settings.from_env()
    if redis is None and app.state.settings.redis_url:
        import redis as redislib
        redis = redislib.Redis.from_url(app.state.settings.redis_url, decode_responses=True, socket_timeout=20)
    app.state.redis = redis
    origins = [o for o in os.environ.get("SIGNAL_WEB_ORIGINS", "http://localhost:3000").split(",") if o]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Last-Event-ID"])
    for r in (routes_core, routes_campaigns, routes_stream, routes_leads, routes_data, routes_admin, routes_dev, routes_insights, routes_integrations, routes_crm, routes_clients):
        app.include_router(r.router)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "version": __version__}
    return app
