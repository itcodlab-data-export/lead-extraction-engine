"""Meta Lead Ads webhook endpoints (SIG-07). Unauthenticated by design (Meta calls them) - every POST must carry a valid
X-Hub-Signature-256. Lead details are fetched from the Graph API with META_PAGE_TOKEN through the SSRF-pinned transport."""
import json, os
import requests
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from signal_platform.api import deps, schemas
from signal_platform.crm import meta_webhook
from signal_platform.db import session
from signal_platform.security import pinned_http

router = APIRouter(prefix="/v1")

def graph_fetch_lead(leadgen_id):
    token = os.environ.get("META_PAGE_TOKEN")
    if not token: raise RuntimeError("META_PAGE_TOKEN not configured")
    s = requests.Session(); pinned_http.install(s)
    r = s.get(f"https://graph.facebook.com/{os.environ.get('META_GRAPH_VERSION', 'v21.0')}/{leadgen_id}",
              params={"access_token": token, "fields": "field_data"}, timeout=10)
    r.raise_for_status()
    return r.json().get("field_data", [])

@router.get("/webhooks/meta", response_class=PlainTextResponse)
def challenge(mode: str = Query(alias="hub.mode"), token: str = Query(alias="hub.verify_token"), ch: str = Query(alias="hub.challenge")):
    try:
        return meta_webhook.verify_challenge(mode, token, ch)
    except meta_webhook.BadSignature:
        raise HTTPException(403, "verification failed") from None

@router.post("/webhooks/meta")
async def receive(request: Request, c=Depends(deps.conn)):
    raw = await request.body()
    try:
        meta_webhook.verify_signature(raw, request.headers.get("X-Hub-Signature-256"))
    except meta_webhook.BadSignature:
        raise HTTPException(401, "bad signature") from None
    fetch = getattr(request.app.state, "meta_fetch_lead", graph_fetch_lead)
    res = meta_webhook.ingest(c, json.loads(raw or b"{}"), fetch)
    return {"processed": [{"leadgen_id": lid, "status": st} for _, lid, st in res]}

@router.post("/admin/tenants/{tid}/meta-pages", status_code=201)
def map_page(tid: str, body: schemas.MetaPage, p=Depends(deps.SUPER), c=Depends(deps.conn)):
    with session.tenant_tx(c, tid, "SUPER_ADMIN") as t:
        t.execute("INSERT INTO meta_pages (page_id, tenant_id) VALUES (%s, %s) ON CONFLICT (page_id) DO NOTHING", (body.page_id, tid))
    return {"page_id": body.page_id, "tenant_id": tid}
