"""SSE campaign stream (SIG-14). Replays from Postgres after Last-Event-ID (or ?last_event_id=), then follows live:
it blocks on Redis Streams for a nudge and re-reads Postgres (the source of truth); if Redis is down it falls back to a
slow Postgres read. Event ids are campaign_events ids, so a reconnect resumes exactly where it stopped."""
import asyncio, json
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from signal_platform.api import deps
from signal_platform.db import session, journal
from signal_platform.runtime.outbox import STREAM

router = APIRouter(prefix="/v1/campaigns")
TERMINAL = {"SUCCEEDED", "PARTIAL_SUCCESS", "FAILED", "CANCELLED"}

def _fmt(e):
    data = {"type": e["event_type"], "meta": e["metadata_json"], "at": e["created_at"].isoformat()}
    return f"id: {e['id']}\nevent: {e['event_type']}\ndata: {json.dumps(data)}\n\n"

def _read(dsn, tid, role, cid, last):
    with session.connect(dsn) as c, session.tenant_tx(c, tid, role) as t:
        ev = journal.events_after(t, tid, cid, last)
        st = t.execute("SELECT state FROM campaigns WHERE id = %s", (cid,)).fetchone()
    return ev, (st["state"] if st else None)

@router.get("/{cid}/events")
async def events(cid: str, request: Request, follow: int = 1, last_event_id: int | None = None,
                 last_event_header: str | None = Header(default=None, alias="Last-Event-ID"), p=Depends(deps.ANY_ROLE)):
    s, r = request.app.state.settings, getattr(request.app.state, "redis", None)
    start = int(last_event_header) if (last_event_header or "").isdigit() else (last_event_id or 0)
    ev, state = await asyncio.to_thread(_read, s.app_dsn, p.tenant_id, p.role, cid, start)
    if state is None: raise HTTPException(404, "campaign not found")

    async def gen():
        last, batch, st = start, ev, state
        stream_pos = "$"
        while True:
            for e in batch:
                last = e["id"]; yield _fmt(e)
            if not follow or st in TERMINAL or await request.is_disconnected(): return
            yield ": keep-alive\n\n"
            try:
                if r is None: raise ConnectionError("no redis")
                res = await asyncio.to_thread(r.xread, {STREAM: stream_pos}, 50, 15000)
                if res: stream_pos = res[0][1][-1][0]
            except Exception:
                await asyncio.sleep(2)                     # Postgres fallback cadence while Redis is unavailable
            batch, st = await asyncio.to_thread(_read, s.app_dsn, p.tenant_id, p.role, cid, last)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})
